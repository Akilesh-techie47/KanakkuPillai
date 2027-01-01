"""Opt-in connected terminal routes using the desktop bill transaction."""
from typing import Literal
import hashlib

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from fastapi.security import HTTPAuthorizationCredentials

import inventory_tracking


class CartLine(BaseModel):
    product_id: int = Field(gt=0, strict=True)
    quantity: int = Field(gt=0, le=100000, strict=True)
    item_type: Literal["product", "tempered_glass"] = "product"
    expected_paise: int | None = Field(default=None, ge=0, strict=True)
    expected_tax_rate: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    lot_id: int | None = Field(default=None, gt=0, strict=True)


class LotRequest(BaseModel):
    product_id: int = Field(gt=0, strict=True)


class Cart(BaseModel):
    items: list[CartLine] = Field(min_length=1, max_length=200)
    discount_amount: float = Field(default=0, ge=0, le=1000000, allow_inf_nan=False)
    discount_type: Literal["Fixed", "Percentage"] = "Fixed"
    payment_mode: Literal["Cash", "UPI"] = "Cash"


class Commit(Cart):
    request_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    expected_total_paise: int = Field(ge=0, strict=True)


class RequestId(BaseModel):
    request_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")


def terminal_routes(db, presence, user, bearer):
    router = APIRouter(prefix="/terminal/v1")

    def counter(credentials):
        key = presence.counter_id(credentials.credentials) if credentials else None
        value = presence.counters.get(key)
        if value is None:
            raise HTTPException(403, "Counter unavailable.")
        return key, value

    def quote(cart, registration):
        conn = db.get_connection()
        lines, gross, reserved, lot_reserved = [], [], {}, {}
        try:
            conn.execute("BEGIN")
            for line in cart.items:
                table = "products" if line.item_type == "product" else "tempered_glass"
                row = conn.execute(
                    f"SELECT * FROM {table} WHERE id=?", (line.product_id,)).fetchone()
                if not row:
                    raise HTTPException(409, "Item unavailable.")
                tracking = (inventory_tracking.mode(conn, line.product_id)
                            if line.item_type == "product" else None)
                if tracking:
                    if line.lot_id is None or (tracking == "serial" and line.quantity != 1):
                        raise HTTPException(409, "Select a valid lot or serial.")
                    lot = conn.execute(
                        "SELECT quantity FROM stock_lots WHERE id=? AND product_id=?",
                        (line.lot_id, line.product_id)).fetchone()
                    lot_reserved[line.lot_id] = lot_reserved.get(line.lot_id, 0) + line.quantity
                    if not lot or lot_reserved[line.lot_id] > lot["quantity"]:
                        raise HTTPException(409, "Selected lot has insufficient stock.")
                elif line.lot_id is not None:
                    raise HTTPException(409, "This item has no selectable lot.")
                key = (line.item_type, line.product_id)
                reserved[key] = reserved.get(key, 0) + line.quantity
                if reserved[key] > row["quantity"]:
                    raise HTTPException(409, "Insufficient stock.")
                price = db._paise(row["selling_price"])
                rate = float(row["tax_rate"] or 0)
                if price < 0 or not 0 <= rate <= 100:
                    raise HTTPException(409, "Invalid catalog pricing.")
                gross.append((price * line.quantity) / 100)
                lines.append({
                    "product_id": line.product_id, "item_type": line.item_type,
                    "quantity": line.quantity, "name": row["name"] if table == "products"
                    else row["glass_name"], "expected_paise": price, "expected_tax_rate": rate,
                })
                if line.lot_id is not None:
                    lines[-1]["lot_id"] = line.lot_id
            total = sum(db._paise(value) for value in gross)
            try:
                discount = db._paise(db._bill_discount(
                    total / 100, cart.discount_amount, cart.discount_type))
            except ValueError as error:
                raise HTTPException(422, str(error))
            if discount * 100 > total * registration.max_discount_percent:
                raise HTTPException(403, "Discount exceeds counter authorization.")
            shares = db._allocate_discount_shares(gross, cart.discount_amount, cart.discount_type)
            gst = sum(db._paise(db._included_gst(
                (db._paise(amount) - share) / 100, line["expected_tax_rate"]))
                for amount, share, line in zip(gross, shares, lines))
            return {"items": lines, "gross_paise": total, "discount_paise": discount,
                    "gst_paise": gst, "total_paise": total - discount}
        finally:
            conn.rollback()
            conn.close()

    @router.get("/catalog")
    def catalog(account=Depends(user)):
        rows = []
        conn = db.get_connection()
        try:
            modes = dict(conn.execute("SELECT product_id,mode FROM tracking_modes").fetchall())
        finally:
            conn.close()
        for product in db.get_all_products():
            rows.append({"product_id": product["id"], "item_type": "product",
                         "name": product["name"], "code": product.get("product_code") or "",
                         "quantity": product["quantity"], "tracking": modes.get(product["id"])})
        for glass in db.get_all_glass():
            rows.append({"product_id": glass["id"], "item_type": "tempered_glass",
                         "name": glass["glass_name"], "code": glass.get("glass_number") or "",
                         "quantity": glass["quantity"]})
        return {"items": rows}

    @router.post("/lots")
    def lots(body: LotRequest, account=Depends(user)):
        conn = db.get_connection()
        try:
            return {"mode": inventory_tracking.mode(conn, body.product_id),
                    "lots": inventory_tracking.available(conn, body.product_id)}
        finally:
            conn.close()

    @router.post("/quote")
    def quote_cart(cart: Cart, account=Depends(user),
                   credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        _, registration = counter(credentials)
        return quote(cart, registration)

    def receipt(bill_id):
        conn = db.get_connection()
        try:
            bill = conn.execute(
                "SELECT bill_no,bill_date,total_amount,total_savings,payment_mode "
                "FROM bills WHERE bill_id=?", (bill_id,)).fetchone()
            if not bill:
                raise HTTPException(409, "Receipt requires reconciliation.")
            items = [dict(row) for row in conn.execute(
                "SELECT product_name,quantity,net_subtotal,gst_amount FROM bill_items "
                "WHERE bill_id=? ORDER BY id", (bill_id,))]
            return dict(bill, bill_id=bill_id, items=items)
        finally:
            conn.close()

    def request_key(account, counter_id, request_id):
        tag = hashlib.sha256(counter_id.encode()).hexdigest()[:16]
        return f"terminal:{account['id']}:{tag}:{request_id}"

    @router.post("/settle")
    def settle(body: RequestId, account=Depends(user),
               credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        counter_id, _ = counter(credentials)
        result = db.settle_bill_request(request_key(account, counter_id, body.request_id))
        if result["status"] == "accepted":
            return {"status": "accepted", "receipt": receipt(result["bill_id"])}
        return {"status": "cancelled"}

    @router.post("/commit")
    def commit(cart: Commit, account=Depends(user),
               credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        counter_id, registration = counter(credentials)
        request_id = request_key(account, counter_id, cart.request_id)
        context = dict(cart.model_dump(), counter_id=counter_id)

        def replay():
            prior, error = db.bill_request_receipt(request_id, account["username"], context)
            if error:
                raise HTTPException(409, error)
            return receipt(prior) if prior is not None else None

        previous = replay()
        if previous is not None:
            return previous
        if any(line.expected_paise is None or line.expected_tax_rate is None
               for line in cart.items):
            raise HTTPException(422, "Confirm a server quote first.")
        try:
            current = quote(cart, registration)
        except HTTPException as error:
            # Another identical request may have consumed the last unit after
            # our first receipt lookup. Recover its committed result on retry.
            if error.status_code == 409:
                previous = replay()
                if previous is not None:
                    return previous
            raise
        if current["total_paise"] != cart.expected_total_paise or any(
            a.expected_paise != b["expected_paise"] or
            a.expected_tax_rate != b["expected_tax_rate"]
            for a, b in zip(cart.items, current["items"])
        ):
            previous = replay()
            if previous is not None:
                return previous
            raise HTTPException(409, "Quote changed. Review the updated cart.")
        items = []
        for line, calculated in zip(cart.items, current["items"]):
            product = (db.get_product_by_id(line.product_id) if line.item_type == "product"
                       else db.get_glass_by_id(line.product_id))
            if not product:
                raise HTTPException(409, "Item unavailable.")
            items.append({
                "product_id": line.product_id, "item_type": line.item_type,
                "product_name": calculated["name"], "quantity": line.quantity,
                "selling_price": calculated["expected_paise"] / 100,
                "expected_paise": calculated["expected_paise"],
                "expected_tax_rate": calculated["expected_tax_rate"],
                "purchase_price": float(product.get("purchase_price") or 0),
                "mrp": float(product.get("mrp") or calculated["expected_paise"] / 100),
                "product_code": product.get("product_code") or "",
                "category": product.get("category") or "",
            })
            if line.lot_id is not None:
                items[-1]["lot_id"] = line.lot_id
        amount = current["total_paise"] / 100
        bill_id, error = db.create_bill(
            "Walk-in", items, cart.payment_mode,
            cash_amount=amount if cart.payment_mode == "Cash" else 0,
            upi_amount=amount if cart.payment_mode == "UPI" else 0,
            discount_amount=cart.discount_amount, discount_type=cart.discount_type,
            created_by=account["username"], request_id=request_id, request_context=context)
        if error:
            raise HTTPException(409, error)
        return receipt(bill_id)

    return router
