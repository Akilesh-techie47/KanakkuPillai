"""Local shop service foundation for shared inventory and serialized billing."""
import math
import hashlib
import secrets
import threading
import time
import unicodedata
from typing import Literal
from constants import APP_NAME

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field


async def private_validation_error(request, error):
    # FastAPI's default validation response can include the submitted input,
    # including passwords and device credentials.
    return JSONResponse(status_code=422, content={"detail": "Invalid request."},
                        headers={"Cache-Control": "no-store"})


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024, repr=False)
    counter_id: str | None = Field(default=None, max_length=80)
    terminal_token: str | None = Field(default=None, max_length=128, repr=False)


class SaleLine(BaseModel):
    product_id: int = Field(gt=0, strict=True)
    expected_paise: int | None = Field(default=None, ge=0, strict=True)
    quantity: int = Field(gt=0, strict=True)
    item_type: Literal["product", "tempered_glass"] = "product"


class SaleRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=80)


class Sale(SaleRequest):
    customer_name: str = Field(default="Walk-in", max_length=200)
    items: list[SaleLine] = Field(min_length=1, max_length=200)
    payment_mode: Literal["Cash", "UPI"] = "Cash"


def _glass_code(glass):
    return glass.get("glass_number") or glass.get("product_code") or f"TG-{glass['id']}"



class _LoginThrottle:
    """Bounded in-memory fixed-window budgets for local login attempts.

    Source and normalized account budgets are independent. Reserve before
    password verification, under one lock, so concurrent requests cannot
    bypass the limits. A full table never evicts a live budget.
    """
    def __init__(self, clock=time.monotonic, max_entries=4096):
        self.clock = clock
        self.max_entries = max_entries
        self.sources = {}
        self.accounts = {}
        self.lock = threading.Lock()

    @staticmethod
    def _cleanup(table, now):
        for key in [k for k, (_, expiry) in table.items() if expiry <= now]:
            del table[key]

    def _blocked_until(self, table, key, limit, now):
        value = table.get(key)
        if value is not None:
            return value[1] if value[0] >= limit else now
        if len(table) >= self.max_entries:
            return min(expiry for _, expiry in table.values())
        return now

    @staticmethod
    def _reserve_one(table, key, now):
        used, expiry = table.get(key, (0, now + 60))
        table[key] = (used + 1, expiry)
        return expiry

    def reserve(self, source, account):
        with self.lock:
            now = self.clock()
            self._cleanup(self.sources, now)
            self._cleanup(self.accounts, now)
            until = max(self._blocked_until(self.sources, source, 25, now),
                        self._blocked_until(self.accounts, account, 5, now))
            if until > now:
                return max(1, math.ceil(until - now)), None
            self._reserve_one(self.sources, source, now)
            return 0, self._reserve_one(self.accounts, account, now)

    def success(self, account, expiry):
        # Clear only the reservation's window; a delayed response must not
        # clear a fresh budget created after the original window expired.
        with self.lock:
            current = self.accounts.get(account)
            if current is not None and current[1] == expiry:
                del self.accounts[account]


def _normalize_account(username):
    return unicodedata.normalize("NFKC", username).strip().casefold()


def _credential_stamp(password_hash, auth_version=0):
    """Bind a session to the stored credential without retaining the hash."""
    if not isinstance(password_hash, str) or not password_hash:
        return None
    if not isinstance(auth_version, int) or auth_version < 0:
        return None
    value = password_hash if auth_version == 0 else f"{password_hash}:epoch:{auth_version}"
    return hashlib.sha256(value.encode("utf-8")).digest()


def create_shop_app(db, *, login_clock=None, presence=None):
    app = FastAPI(title=f"{APP_NAME} shop service", docs_url=None, redoc_url=None)
    app.add_exception_handler(RequestValidationError, private_validation_error)
    clock = login_clock or time.monotonic
    sessions = {}
    lock = threading.Lock()
    bearer = HTTPBearer(auto_error=False)
    login_throttle = _LoginThrottle(clock=clock)

    if presence is not None:
        @app.middleware("http")
        async def require_terminal_tls(request, call_next):
            from fastapi.responses import Response
            if request.url.scheme != "https":
                return Response(status_code=403)
            response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
            return response

    def user(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        token = credentials.credentials if credentials else ""
        with lock:
            session = sessions.get(token)
        if not session or session["expires"] <= clock():
            raise HTTPException(401, "Session expired. Sign in again.")
        conn = db.get_connection()
        try:
            row = conn.execute("SELECT id,username,role,password_hash,auth_version FROM users WHERE id=?",
                               (session["id"],)).fetchone()
        finally:
            conn.close()
        stamp = _credential_stamp(row["password_hash"], row["auth_version"]) if row else None
        account_unavailable = (not row or row["role"] not in ("admin", "user")
                               or row["username"] != session["username"]
                               or row["role"] != session["role"])
        credential_changed = not stamp or not secrets.compare_digest(stamp, session["credential_stamp"])
        if account_unavailable or credential_changed:
            with lock:
                sessions.pop(token, None)
            if presence is not None:
                presence.close(token)
            if account_unavailable:
                raise HTTPException(403, "Account is unavailable.")
            raise HTTPException(401, "Account changed. Sign in again.")
        if presence is not None and not presence.touch(token, row["username"]):
            # Once a registration is rejected, restoring it must not revive
            # this bearer session. A fresh sign-in is required.
            with lock:
                sessions.pop(token, None)
            presence.close(token)
            raise HTTPException(403, "Counter registration is unavailable.")
        return dict(row)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/session")
    def login(body: Login, request: Request):
        # Use the ASGI peer address, not untrusted forwarding headers.
        source = request.client.host if request.client else "unknown-peer"
        normalized = _normalize_account(body.username)
        retry, expiry = login_throttle.reserve(source, normalized)
        if retry:
            raise HTTPException(429, "Too many sign-in attempts. Try again later.",
                                headers={"Retry-After": str(retry)})
        account = db.validate_user(body.username, body.password)
        stamp = _credential_stamp(account.get("password_hash"), account.get("auth_version", 0)) if account else None
        if not account or not stamp or account.get("role") not in ("admin", "user"):
            raise HTTPException(401, "Invalid username or password.")
        if presence is not None and not presence.allowed(
                body.counter_id, account["username"], body.terminal_token, account["id"]):
            raise HTTPException(403, "Counter is not registered for this account.")
        login_throttle.success(normalized, expiry)
        token = secrets.token_urlsafe(32)
        with lock:
            now = clock()
            for expired in [key for key, value in sessions.items() if value["expires"] <= now]:
                del sessions[expired]
            if presence is not None:
                presence.open(token, account, body.counter_id, body.terminal_token)
            sessions[token] = {"id": account["id"], "username": account["username"],
                               "role": account["role"], "credential_stamp": stamp,
                               "expires": now + 3600}
        return {"access_token": token, "token_type": "bearer", "expires_in": 3600}

    @app.delete("/session")
    def logout(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        with lock:
            if credentials:
                sessions.pop(credentials.credentials, None)
                if presence is not None:
                    presence.close(credentials.credentials)
        return {"signed_out": True}

    if presence is not None:
        @app.post("/heartbeat")
        def heartbeat(account=Depends(user)):
            return {"status": "observed"}

    @app.get("/products")
    def products(account=Depends(user)):
        # Purchase costs are deliberately omitted from the cashier catalog.
        catalog = []
        for product in db.get_all_products():
            entry = {key: product.get(key) for key in
                     ("id", "name", "product_code", "quantity", "selling_price", "mrp", "tax_rate")}
            entry["item_type"] = "product"
            catalog.append(entry)
        seen_glass = set()
        for glass in db.get_all_glass():
            if glass["id"] in seen_glass:
                continue
            seen_glass.add(glass["id"])
            catalog.append({
                "id": glass["id"], "item_type": "tempered_glass",
                "name": glass["glass_name"], "product_code": _glass_code(glass),
                "quantity": glass["quantity"], "selling_price": glass["selling_price"],
                "mrp": glass["selling_price"], "tax_rate": glass.get("tax_rate", 0),
            })
        return catalog

    @app.post("/bills/settle")
    def settle(body: SaleRequest, account=Depends(user)):
        if presence is not None:
            raise HTTPException(403, "Use the registered terminal workflow.")
        result = db.settle_bill_request(f"shop:{account['id']}:{body.request_id}")
        return dict(result, request_id=body.request_id)

    @app.post("/bills")
    def create_bill(body: Sale, account=Depends(user)):
        if presence is not None:
            raise HTTPException(403, "Use the registered terminal workflow.")
        request_id = f"shop:{account['id']}:{body.request_id}"
        request_context = body.model_dump(exclude_none=True)
        prior_bill_id, prior_error = db.bill_request_receipt(
            request_id, account["username"], request_context)
        if prior_error:
            raise HTTPException(409, prior_error)
        if prior_bill_id is not None:
            return {"bill_id": prior_bill_id, "request_id": body.request_id}
        items = []
        total = 0
        for line in body.items:
            if line.item_type == "product":
                product = db.get_product_by_id(line.product_id)
                if not product:
                    raise HTTPException(404, "Item not found.")
                name = product["name"]
                product_code = product.get("product_code", "")
                category = product.get("category", "")
                mrp = float(product.get("mrp") or product["selling_price"])
            else:
                product = db.get_glass_by_id(line.product_id)
                if not product:
                    raise HTTPException(404, "Item not found.")
                name = product["glass_name"]
                product_code = _glass_code(product)
                category = ""
                mrp = float(product["selling_price"])
            price = float(product["selling_price"])
            total += db._paise(price) * line.quantity
            items.append({
                "product_id": line.product_id, "item_type": line.item_type,
                "product_name": name, "quantity": line.quantity,
                "purchase_price": float(product.get("purchase_price", 0)),
                "selling_price": price, "mrp": mrp,
                "expected_paise": line.expected_paise,
                "product_code": product_code,
                "category": category,
            })
        amount = total / 100
        bill_id, error = db.create_bill(
            body.customer_name, items, body.payment_mode,
            cash_amount=amount if body.payment_mode == "Cash" else 0,
            upi_amount=amount if body.payment_mode == "UPI" else 0,
            created_by=account["username"],
            request_id=request_id,
            request_context=request_context)
        if error:
            raise HTTPException(409, error)
        return {"bill_id": bill_id, "request_id": body.request_id}

    if presence is not None:
        from terminal_service import terminal_routes
        app.include_router(terminal_routes(db, presence, user, bearer))
    return app


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    import uvicorn
    import database
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--certfile")
    parser.add_argument("--keyfile")
    args = parser.parse_args()
    if args.host not in ("127.0.0.1", "::1", "localhost") and not (args.certfile and args.keyfile):
        parser.error("A TLS certificate and private key are required for shop network access.")
    data = Path(args.data_dir).resolve()
    data.mkdir(parents=True, exist_ok=True)
    database.DB_PATH = str(data / "inventory.db")
    database.BACKUP_DIR = str(data / "backups")
    database.initialize_database()
    uvicorn.run(create_shop_app(database), host=args.host, port=args.port,
                ssl_certfile=args.certfile, ssl_keyfile=args.keyfile)
