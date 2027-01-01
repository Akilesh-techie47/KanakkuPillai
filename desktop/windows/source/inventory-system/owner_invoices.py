"""Owner-only, read-only invoice snapshots. No renderer or business writes."""
import hashlib
import json
import sqlite3
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query


HEADER = """bill_id,bill_no,bill_date,bill_status,original_bill_id,deleted,
total_amount,total_savings,discount_amount,discount_type,payment_mode,
cash_amount,upi_amount,change_given"""
LINES = """id,product_name,quantity,selling_price,subtotal,item_type,
hsn_snapshot,tax_rate,gst_amount,discount_share,net_subtotal,original_item_id"""


def _receipt(data):
    h = data["invoice"]
    def value(v):
        return "Unknown" if v is None else str(v).replace("\n", " ").replace("\r", " ")

    rows = ["INVOICE " + value(h["bill_no"] or h["bill_id"]),
            "Date: " + value(h["bill_date"]),
            "Status: " + value(h["bill_status"])]
    if h["original_bill_id"]:
        rows.append("Original invoice ID: " + value(h["original_bill_id"]))
    for line in data["items"]:
        rows.append(f'{value(line["product_name"])} | Qty {value(line["quantity"])}'
                    f' | Rate {value(line["selling_price"])} | Gross {value(line["subtotal"])}'
                    f' | Discount {value(line["discount_share"])}'
                    f' | Net {value(line["net_subtotal"])}'
                    f' | GST {value(line["tax_rate"])}% / {value(line["gst_amount"])}'
                    f' | HSN {value(line["hsn_snapshot"])}')
    for label, key in (("Discount", "discount_amount"), ("Discount type", "discount_type"),
                       ("Total", "total_amount"), ("Payment", "payment_mode"),
                       ("Cash", "cash_amount"), ("UPI", "upi_amount"),
                       ("Change", "change_given")):
        rows.append(label + ": " + value(h[key]))
    for r in data["related"]:
        rows.append(f'Related invoice {value(r["bill_no"] or r["bill_id"])}'
                    f' | {value(r["bill_status"])} | {value(r["total_amount"])}')
    if not data["items"]:
        rows.append("Original line details unavailable.")
    return "\n".join(rows)


def _snapshot(db, bill_id):
    conn = db.get_connection()
    try:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("BEGIN")
        header = conn.execute(f"SELECT {HEADER} FROM bills WHERE bill_id=?",
                              (bill_id,)).fetchone()
        if not header:
            raise HTTPException(404, "Invoice not found.")
        items = conn.execute(f"SELECT {LINES} FROM bill_items WHERE bill_id=? ORDER BY id",
                             (bill_id,)).fetchall()
        related = conn.execute(
            "SELECT bill_id,bill_no,bill_status,total_amount FROM bills "
            "WHERE original_bill_id=? ORDER BY bill_id", (bill_id,)).fetchall()
        data = {"invoice": dict(header), "items": [dict(i) for i in items],
                "related": [dict(r) for r in related]}
        # A snapshot identifier for display and later comparison, never an authority token.
        encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
        data["version"] = hashlib.sha256(encoded.encode()).hexdigest()
        data["captured_at"] = datetime.now(timezone.utc).isoformat()
        return data
    finally:
        conn.rollback()
        conn.close()


def invoice_routes(db, authorize):
    router = APIRouter()

    @router.get("/invoices")
    def history(q: str = Query("", max_length=100),
                before: int | None = Query(None, gt=0),
                limit: int = Query(25, ge=1, le=100), session=Depends(authorize)):
        # Search invoice number only. Wildcards from the caller are literal.
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conn = db.get_connection()
        try:
            conn.execute("PRAGMA query_only=ON")
            rows = conn.execute(
                f"SELECT {HEADER} FROM bills WHERE (? IS NULL OR bill_id < ?) "
                "AND (? = '' OR bill_no LIKE ? ESCAPE '\\' OR CAST(bill_id AS TEXT)=?) "
                "ORDER BY bill_id DESC LIMIT ?",
                (before, before, escaped, "%" + escaped + "%", q.strip(), limit + 1)
            ).fetchall()
            page = [dict(r) for r in rows[:limit]]
            return {"invoices": page, "next_before": page[-1]["bill_id"] if len(rows) > limit else None}
        except sqlite3.Error:
            raise HTTPException(503, "Invoice history unavailable.")
        finally:
            conn.close()

    @router.get("/invoices/{bill_id}")
    def detail(bill_id: int, session=Depends(authorize)):
        if bill_id < 1:
            raise HTTPException(404)
        try:
            return _snapshot(db, bill_id)
        except (sqlite3.Error, ValueError):
            raise HTTPException(503, "Invoice detail unavailable.")

    @router.get("/invoices/{bill_id}/receipt")
    def receipt(bill_id: int, session=Depends(authorize)):
        if bill_id < 1:
            raise HTTPException(404)
        try:
            data = _snapshot(db, bill_id)
            return {"text": _receipt(data), "version": data["version"],
                    "captured_at": data["captured_at"], "format": "text"}
        except (sqlite3.Error, ValueError):
            raise HTTPException(503, "Invoice export unavailable.")

    return router
