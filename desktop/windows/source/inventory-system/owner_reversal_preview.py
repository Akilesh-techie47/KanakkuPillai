"""Read-only reversal previews. Financial commits are deliberately unavailable."""
import json
import secrets
import sqlite3
import threading
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool

import reversal_evidence as evidence
from shop_api import _LoginThrottle, _normalize_account


class PreviewLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    line_id: int = Field(gt=0, strict=True)
    quantity: int = Field(gt=0, le=1000000, strict=True)


class PreviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["return", "cancel"]
    reason: str = Field(min_length=1, max_length=500)
    password: str = Field(min_length=1, max_length=1024, repr=False)
    lines: list[PreviewLine] = Field(default_factory=list, max_length=100)


def _state(db, bill_id, kind, requested):
    conn = db.get_readonly_connection()
    try:
        conn.execute("BEGIN")
        snap = evidence.snapshot(conn, bill_id)
        h = snap["header"]
        if (h["deleted"] or h["original_bill_id"] or h["bill_status"] not in ("Normal", "Edited", "Return")
                or h["payment_mode"] not in ("Cash", "UPI") or not snap["lines"]):
            raise ValueError("Invoice requires manual review.")
        total = db._paise(h["total_amount"])
        if total <= 0:
            raise ValueError("Invoice requires manual review.")
        evidence.verify_sale_journal(conn, {"action": True, "bill_id": bill_id, "before": snap}, db._paise)
        if any(i["net_subtotal"] is None or i["discount_share"] is None or
               i["gst_amount"] is None or i["quantity"] <= 0 for i in snap["lines"]):
            raise ValueError("Invoice allocation evidence is incomplete.")
        if sum(db._paise(i["net_subtotal"]) for i in snap["lines"]) != total:
            raise ValueError("Invoice totals require review.")
        active = [r for r in snap["related"] if not r["deleted"] and r["bill_status"] != "Cancelled"]
        if h["bill_status"] == "Return" and not active:
            raise ValueError("Earlier returns require review.")
        if active:
            exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='bill_reversal_evidence'").fetchone()
            if not exists:
                raise ValueError("Earlier returns require review.")
            receipts = conn.execute("SELECT result_json FROM bill_reversal_evidence WHERE bill_id=? AND kind='return'",
                                    (bill_id,)).fetchall()
            ids = {json.loads(r[0])["return_bill_id"] for r in receipts}
            if any(r["bill_id"] not in ids or r["total_amount"] >= 0 for r in active):
                raise ValueError("Earlier returns require review.")
        if kind == "cancel":
            if requested or active or h["bill_status"] == "Return":
                raise ValueError("Only an unreturned invoice can be cancelled.")
            if db._locked_day_error(conn, h["bill_date"]):
                raise ValueError("The original closing period is locked.")
            quantities = {i["id"]: i["quantity"] for i in snap["lines"]}
        else:
            quantities = {r.line_id: r.quantity for r in requested}
            if not quantities or len(quantities) != len(requested):
                raise ValueError("Select unique invoice lines.")
        by_id = {i["id"]: i for i in snap["lines"]}
        items, public = [], []
        for lid, qty in quantities.items():
            line = by_id.get(lid)
            if not line or qty > line["quantity"]:
                raise ValueError("Invalid return quantity.")
            item_type = line["item_type"] or "product"
            pid = line["product_id"]
            if item_type not in ("product", "tempered_glass") or not pid:
                raise ValueError("Stock reference requires review.")
            table = "products" if item_type == "product" else "tempered_glass"
            if not conn.execute(f"SELECT 1 FROM {table} WHERE id=?", (pid,)).fetchone():
                raise ValueError("Stock reference requires review.")
            if item_type == "product":
                import inventory_tracking
                if inventory_tracking.mode(conn, pid):
                    moves = conn.execute("""SELECT lot_id,-delta AS sold FROM lot_movements
                        WHERE reference_type='sale' AND reference_id=?""", (lid,)).fetchall()
                    if len(moves) != 1:
                        raise ValueError("Tracked stock evidence is incomplete.")
                    restored = conn.execute("""SELECT COALESCE(SUM(delta),0) FROM lot_movements
                        WHERE lot_id=? AND reference_type='sale_return' AND reference_id=?""",
                                            (moves[0]["lot_id"], lid)).fetchone()[0]
                    if restored + qty > moves[0]["sold"]:
                        raise ValueError("Tracked stock entitlement exceeded.")
            items.append({"id": lid, "product_id": pid, "item_type": item_type, "quantity": qty})
            public.append({"line_id": lid, "name": line["product_name"], "quantity": qty})
        return evidence.digest(snap), total, active, items, public
    finally:
        conn.rollback()
        conn.close()


def preview_routes(db, authorize, clock):
    router = APIRouter(prefix="/reversals")
    throttle = _LoginThrottle(clock=clock)
    lock = threading.Lock()
    previews = {}

    def compute(bill_id, body, request, session):
        actor = session["username"]
        key = _normalize_account(actor)
        retry, expiry = throttle.reserve(request.client.host if request.client else "unknown", key)
        if retry:
            raise HTTPException(429, headers={"Retry-After": str(retry)})
        account = db.validate_user(actor, body.password)
        if not account or account["id"] != session["id"] or account.get("role") != "admin":
            raise HTTPException(403, "Owner confirmation failed.")
        throttle.success(key, expiry)
        reason = body.reason.strip()
        if not reason:
            raise HTTPException(422, "A reason is required.")
        try:
            version, total, prior, items, public = _state(db, bill_id, body.kind, body.lines)
            if body.kind == "return":
                amount, error = db.add_bill_return(bill_id, items, reason, 0, preview=True)
                if error or amount is None:
                    raise ValueError("Return eligibility requires review.")
                paise = db._paise(amount)
                already = sum(-db._paise(r["total_amount"]) for r in prior)
                if paise <= 0 or already < 0 or already + paise > total:
                    raise ValueError("Refund exceeds invoice entitlement.")
            else:
                paise = total
            latest, *_ = _state(db, bill_id, body.kind, body.lines)
            if latest != version:
                raise HTTPException(409, "Invoice changed. Request a new preview.")
        except (ValueError, sqlite3.Error, KeyError, TypeError, OverflowError):
            raise HTTPException(409, "Invoice is ineligible or requires manual review.")
        token = secrets.token_urlsafe(32)
        result = {"preview_id": token, "bill_id": bill_id, "kind": body.kind, "reason": reason,
                  "lines": public, "amount_paise": paise, "version": version,
                  "expires_in": 120, "can_commit": False}
        with lock:
            now = clock()
            for old in [k for k, v in previews.items() if v[0] <= now]:
                del previews[old]
            if len(previews) >= 128:
                raise HTTPException(503, "Preview capacity reached.")
            previews[token] = (now + 120, session, result)
        return result

    @router.post("/{bill_id}/preview")
    async def preview(bill_id: int, request: Request, session=Depends(authorize)):
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 16384:
                raise HTTPException(413)
        try:
            body = PreviewBody.model_validate_json(bytes(raw))
        except (ValidationError, ValueError):
            raise HTTPException(422, "Invalid preview request.")
        if bill_id < 1:
            raise HTTPException(404)
        return await run_in_threadpool(compute, bill_id, body, request, session)

    @router.get("/previews/{preview_id}")
    def retrieve(preview_id: str, session=Depends(authorize)):
        with lock:
            entry = previews.get(preview_id)
            if not entry or entry[0] <= clock() or entry[1] is not session:
                raise HTTPException(404, "Preview expired or unavailable.")
            result = entry[2]
        try:
            lines = ([PreviewLine(line_id=r["line_id"], quantity=r["quantity"])
                      for r in result["lines"]] if result["kind"] == "return" else [])
            version, *_ = _state(db, result["bill_id"], result["kind"], lines)
        except (ValueError, sqlite3.Error, KeyError, TypeError, OverflowError):
            raise HTTPException(409, "Invoice changed. Request a new preview.")
        if version != result["version"]:
            raise HTTPException(409, "Invoice changed. Request a new preview.")
        return {**result, "expires_in": max(0, int(entry[0] - clock()))}

    return router
