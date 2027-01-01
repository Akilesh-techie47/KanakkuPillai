"""Step-up protected, allowlisted device management for the opt-in service."""
import math
import re
import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from device_registry import RegistryConflict
from shop_api import _LoginThrottle, _normalize_account


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["create_counter", "enroll", "assign", "revoke", "revoke_counter"]
    target: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")
    password: str = Field(min_length=1, max_length=1024, repr=False)
    expected_version: int | None = Field(default=None, ge=1, strict=True)
    kind: Literal["owner", "terminal"] | None = None
    username: str | None = Field(default=None, min_length=1, max_length=128)
    counter_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,80}$")
    label: str | None = Field(default=None, min_length=1, max_length=80)
    section: str | None = Field(default=None, min_length=1, max_length=80)
    discount_limit: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)


def management_routes(db, registry, authorize, clock):
    router = APIRouter(prefix="/management")
    throttle = _LoginThrottle(clock=clock)

    @router.get("")
    def listing(session=Depends(authorize)):
        return registry.list_public()

    def check_user(username, kind):
        if not username:
            raise HTTPException(422, "An assigned account is required.")
        conn = db.get_connection()
        try:
            row = conn.execute("SELECT id,role FROM users WHERE username=?", (username,)).fetchone()
        finally:
            conn.close()
        if not row or row["role"] not in (("admin",) if kind == "owner" else ("admin", "user")):
            raise HTTPException(422, "Account is unavailable for this device.")
        return row["id"]

    @router.post("/change")
    def change(body: Change, request: Request, session=Depends(authorize)):
        actor, device = session["username"], session["device"]
        source = request.client.host if request.client else "unknown"
        retry, expiry = throttle.reserve(source, _normalize_account(actor))
        if retry:
            raise HTTPException(429, headers={"Retry-After": str(retry)})
        account = db.validate_user(actor, body.password)
        if not account or account["id"] != session["id"] or account.get("role") != "admin":
            registry.denied(actor, device, body.action, body.target)
            raise HTTPException(403, "Owner password confirmation failed.")
        throttle.success(_normalize_account(actor), expiry)
        values = {}
        if body.action == "create_counter":
            if not body.label or not body.section or body.discount_limit is None:
                raise HTTPException(422, "Counter label, section and discount limit are required.")
            values = {"label": body.label.strip(), "section": body.section.strip(),
                      "discount_limit": body.discount_limit}
            if not values["label"] or not values["section"]:
                raise HTTPException(422)
        elif body.action == "enroll":
            if body.kind is None or (body.kind == "terminal") != (body.counter_id is not None):
                raise HTTPException(422, "Terminal enrollment requires a counter.")
            account_id = check_user(body.username, body.kind)
            values = {"kind": body.kind, "username": body.username, "account_id": account_id,
                      "counter_id": body.counter_id}
        elif body.action == "assign":
            if body.expected_version is None or body.counter_id is None:
                raise HTTPException(422, "Version and counter are required.")
            account_id = check_user(body.username, "terminal")
            values = {"username": body.username, "account_id": account_id, "counter_id": body.counter_id}
        elif body.expected_version is None:
            raise HTTPException(422, "Device version is required.")
        try:
            token = registry.mutate(body.action, body.target, values, body.expected_version,
                                    actor, device, session["device_revision"])
        except RegistryConflict as error:
            registry.denied(actor, device, body.action, body.target)
            raise HTTPException(409, str(error))
        result = {"status": "ok"}
        if token is not None:
            result["device_token"] = token
        return result

    return router
