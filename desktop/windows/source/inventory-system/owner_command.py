"""Opt-in RC11 owner and terminal service. No listener is started here."""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import math
import secrets
import sqlite3
import threading
import time
import uuid

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from shop_api import (_LoginThrottle, _credential_stamp, _normalize_account,
                      create_shop_app, private_validation_error)


@dataclass(frozen=True)
class Counter:
    label: str
    section: str
    usernames: frozenset[str]
    token_hash: bytes
    max_discount_percent: float = 0
    revision: object = 0
    account_id: int | None = None

    def __post_init__(self):
        if not math.isfinite(self.max_discount_percent) or not 0 <= self.max_discount_percent <= 100:
            raise ValueError("Invalid counter discount limit")


@dataclass(frozen=True)
class OwnerDevice:
    username: str
    token_hash: bytes
    revision: int = 0
    account_id: int | None = None


def _key(token):
    return hashlib.sha256(token.encode("utf-8")).digest()


class CounterPresence:
    """Process-local observations of authenticated shop-service sessions."""
    def __init__(self, counters, clock=time.monotonic, *, dynamic=False):
        self.counters = counters if dynamic else dict(counters)
        self.clock = clock
        self.lock = threading.Lock()
        self.sessions = {}

    def allowed(self, counter_id, username, token, account_id=None):
        counter = self.counters.get(counter_id)
        return (counter is not None and username in counter.usernames and
                (counter.account_id is None or counter.account_id == account_id) and
                valid_device_token(token, counter.token_hash))

    def open(self, token, account, counter_id, terminal_token=None):
        counter = self.counters.get(counter_id)
        if (counter is None or account["username"] not in counter.usernames or
                (counter.account_id is not None and counter.account_id != account.get("id")) or
                (terminal_token is not None and not valid_device_token(terminal_token, counter.token_hash))):
            raise HTTPException(403, "Counter registration changed.")
        with self.lock:
            self.sessions[_key(token)] = {
                "session_id": uuid.uuid4().hex,
                "counter_id": counter_id,
                "registration_hash": counter.token_hash,
                "revision": counter.revision,
                "employee": account["username"],
                "account_id": account.get("id"),
                "role": account.get("role"),
                "credential_stamp": _credential_stamp(account.get("password_hash"), account.get("auth_version", 0)),
                "seen": self.clock(),
                "expires": self.clock() + 3600,
                "seen_at": datetime.now(timezone.utc).isoformat(),
            }

    def touch(self, token, username=None):
        with self.lock:
            row = self.sessions.get(_key(token))
            counter = self.counters.get(row["counter_id"]) if row else None
            if (not row or (username is not None and row["employee"] != username)
                    or row["expires"] <= self.clock() or not self._matches_counter(counter, row)):
                return False
            row["seen"] = self.clock()
            row["seen_at"] = datetime.now(timezone.utc).isoformat()
            return True

    def close(self, token):
        with self.lock:
            self.sessions.pop(_key(token), None)

    def counter_id(self, token):
        with self.lock:
            row = self.sessions.get(_key(token))
            return row["counter_id"] if row else None

    @staticmethod
    def _matches_counter(counter, row):
        return (counter is not None and counter.token_hash == row["registration_hash"]
                and counter.revision == row["revision"] and row["employee"] in counter.usernames
                and (counter.account_id is None or counter.account_id == row["account_id"]))

    @staticmethod
    def _current_account(conn, row):
        user = conn.execute("SELECT username,role,password_hash,auth_version FROM users WHERE id=?",
                            (row["account_id"],)).fetchone()
        stamp = _credential_stamp(user["password_hash"], user["auth_version"]) if user else None
        return (user is not None and user["username"] == row["employee"]
                and user["role"] == row["role"] and stamp is not None
                and secrets.compare_digest(stamp, row["credential_stamp"] or b""))

    def overview(self, db=None):
        with self.lock:
            now = self.clock()
            for key in [k for k, v in self.sessions.items() if now >= v["expires"]]:
                del self.sessions[key]
            rows = []
            conn = db.get_connection() if db is not None else None
            try:
                for key, row in list(self.sessions.items()):
                    if conn is not None and not self._current_account(conn, row):
                        del self.sessions[key]
                        continue
                    counter = self.counters.get(row["counter_id"])
                    if not self._matches_counter(counter, row):
                        continue
                    rows.append({
                        "session_id": row["session_id"], "counter_id": row["counter_id"],
                        "counter": counter.label, "section": counter.section,
                        "employee": row["employee"], "last_seen": row["seen_at"],
                        "source": "shop-service",
                        "status": "active" if now - row["seen"] <= 90 else "idle",
                    })
            finally:
                if conn is not None:
                    conn.close()
            return rows


class OwnerLogin(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)
    device_id: str = Field(min_length=1, max_length=80)
    device_token: str = Field(min_length=1, max_length=128, repr=False)


def valid_device_token(token, expected):
    # Provision only independently generated high-entropy tokens. Store hashes
    # in operator configuration, and never log or return the token.
    return (isinstance(token, str) and len(token) >= 32 and
            isinstance(expected, bytes) and len(expected) == 32 and
            secrets.compare_digest(_key(token), expected))


def reconciliation(db):
    """Fixed, read-only checks. Counts are leads for review, not corrections."""
    conn = db.get_connection()
    try:
        conn.execute("BEGIN")
        negative = conn.execute(
            "SELECT COUNT(*) FROM products WHERE quantity < 0").fetchone()[0]
        orphan = conn.execute(
            "SELECT COUNT(*) FROM bill_items i LEFT JOIN bills b "
            "ON b.bill_id=i.bill_id WHERE b.bill_id IS NULL").fetchone()[0]
        return [
            {"code": "negative_product_stock", "count": negative,
             "reason": "Products with quantity below zero."},
            {"code": "orphan_bill_items", "count": orphan,
             "reason": "Bill items without a matching bill."},
        ]
    finally:
        conn.rollback()
        conn.close()


def create_command_shop_app(db, *, counters=None, owner_devices=None, registry=None, clock=time.monotonic):
    """Explicit opt-in composition. Device IDs are operator allowlisted.

    owner_devices maps a device ID to an OwnerDevice. Provisioning
    and TLS termination are operator responsibilities. No production launcher
    is provided in this stage.
    """
    if registry is not None:
        counters, owner_devices = registry.counters, registry.owners
    elif counters is None or owner_devices is None:
        raise ValueError("Explicit registrations or an initialized registry are required")
    presence = CounterPresence(counters, clock, dynamic=registry is not None)
    app = create_shop_app(db, presence=presence, login_clock=clock)
    owner = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    owner.add_exception_handler(RequestValidationError, private_validation_error)
    devices = owner_devices if registry is not None else dict(owner_devices)
    sessions = {}
    lock = threading.Lock()
    throttle = _LoginThrottle(clock=clock)
    bearer = HTTPBearer(auto_error=False)

    @owner.middleware("http")
    async def require_tls(request, call_next):
        if request.url.scheme != "https":
            return Response(status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    def authorize(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        if credentials is None:
            raise HTTPException(401)
        key = _key(credentials.credentials)
        with lock:
            session = sessions.get(key)
            if not session or session["expires"] <= clock():
                sessions.pop(key, None)
                raise HTTPException(401)
            device = devices.get(session["device"])
            if (device is None or device.username != session["username"] or
                    (device.account_id is not None and device.account_id != session["id"]) or
                    device.token_hash != session["device_hash"] or
                    device.revision != session["device_revision"]):
                sessions.pop(key, None)
                raise HTTPException(403)
        conn = db.get_connection()
        try:
            row = conn.execute("SELECT username, role, password_hash, auth_version FROM users WHERE id=?",
                               (session["id"],)).fetchone()
        finally:
            conn.close()
        if not row or row["username"] != session["username"] or row["role"] != "admin":
            with lock:
                sessions.pop(key, None)
            raise HTTPException(403)
        stamp = _credential_stamp(row["password_hash"], row["auth_version"])
        if not stamp or not secrets.compare_digest(stamp, session["credential_stamp"]):
            with lock:
                sessions.pop(key, None)
            raise HTTPException(401, "Account changed. Sign in again.")
        return session

    @owner.post("/session")
    def login(body: OwnerLogin, request: Request):
        source = request.client.host if request.client else "unknown"
        account_key = _normalize_account(body.username)
        retry, expiry = throttle.reserve(source, account_key)
        if retry:
            raise HTTPException(429, headers={"Retry-After": str(retry)})
        account = db.validate_user(body.username, body.password)
        stamp = _credential_stamp(account.get("password_hash"), account.get("auth_version", 0)) if account else None
        if not account or account.get("role") != "admin" or not stamp:
            raise HTTPException(401)
        device = devices.get(body.device_id)
        if (device is None or device.username != account["username"] or
                (device.account_id is not None and device.account_id != account["id"]) or
                not valid_device_token(body.device_token, device.token_hash)):
            raise HTTPException(403)
        throttle.success(account_key, expiry)
        token = secrets.token_urlsafe(32)
        with lock:
            now = clock()
            for key in [k for k, v in sessions.items() if v["expires"] <= now]:
                del sessions[key]
            sessions[_key(token)] = {
                "id": account["id"], "username": account["username"],
                "credential_stamp": stamp,
                "device": body.device_id, "expires": now + 900,
                "device_hash": device.token_hash,
                "device_revision": device.revision,
            }
        return {"access_token": token, "expires_in": 900}

    @owner.delete("/session")
    def logout(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        if credentials:
            with lock:
                sessions.pop(_key(credentials.credentials), None)
        return {"signed_out": True}

    @owner.get("/overview")
    def overview(session=Depends(authorize)):
        try:
            checks = reconciliation(db)
            sessions_now = presence.overview(db) + (registry.desktop_observations() if registry else [])
        except sqlite3.Error:
            raise HTTPException(503, "Reconciliation evidence unavailable.")
        return {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "scope": "shop-service-and-instrumented-desktop" if registry else "shop-service-process",
            "management_available": registry is not None,
            "sessions": sessions_now,
            "registered_counters": registry.active_counters() if registry else [
                {"id": key, "label": value.label, "section": value.section}
                for key, value in counters.items()
            ],
            "checks": checks,
        }

    from owner_invoices import invoice_routes
    from owner_business import business_routes
    owner.include_router(invoice_routes(db, authorize))
    owner.include_router(business_routes(db, authorize))
    if registry is not None:
        from device_management import management_routes
        from owner_reversal_preview import preview_routes
        owner.include_router(management_routes(db, registry, authorize, clock))
        owner.include_router(preview_routes(db, authorize, clock))
    app.mount("/owner-command/v1", owner)
    # Operator-only handle for in-process revocation. Never exposed by HTTP.
    app.state.owner_devices = devices
    app.state.counter_registrations = presence.counters
    return app
