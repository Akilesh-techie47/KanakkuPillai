"""Shop billing transport. One durable unresolved checkout per terminal."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import ssl
from urllib.parse import urlparse
import uuid

import httpx


class SaleRejected(ValueError):
    """The server declined this attempt. Settle before editing the checkout."""


class ShopClient:
    def __init__(self, url, pending_path, transport=None, *, certificate=None):
        parsed = urlparse(url)
        if parsed.scheme != "https" and not (
                parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost", "::1")):
            raise ValueError("Use HTTPS for a shop server on the network.")
        if (not parsed.hostname or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment or parsed.path not in ("", "/") or parsed.params):
            raise ValueError("Enter the shop server address without credentials or a path.")
        self.url = url.rstrip("/")
        self.pending_path = Path(pending_path)
        if certificate and parsed.scheme != "https":
            raise ValueError("A shop certificate requires HTTPS.")
        trust = ssl.create_default_context(cafile=str(certificate)) if certificate else True
        self.http = transport or httpx.Client(base_url=self.url, timeout=15, trust_env=False,
                                              verify=trust)
        self.headers = {}
        self.username = None

    def login(self, username, password):
        self.headers = {}
        self.username = None
        response = self.http.post("/session", json={"username": username, "password": password})
        response.raise_for_status()
        self.headers = {"Authorization": "Bearer " + response.json()["access_token"]}
        self.username = username

    def products(self):
        response = self.http.get("/products", headers=self.headers)
        response.raise_for_status()
        return response.json()

    @contextmanager
    def _checkout(self):
        if not self.username:
            raise ValueError("Sign in first.")
        self.pending_path.parent.mkdir(parents=True, exist_ok=True)
        # SQLite releases this process lock automatically if the till crashes.
        guard = sqlite3.connect(str(self.pending_path) + ".lock", timeout=0)
        try:
            try:
                guard.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                raise RuntimeError("Cannot lock this checkout. Check other terminal windows.") from exc
            yield
        finally:
            guard.close()

    def pending(self):
        if not self.pending_path.exists():
            return None
        saved = json.loads(self.pending_path.read_text(encoding="utf-8"))
        if saved["server"] != self.url or saved["username"] != self.username:
            raise ValueError("A pending bill belongs to another server or user.")
        return saved

    def _save(self, saved, path=None):
        path = path or self.pending_path
        tmp = path.with_name(path.name + ".tmp")
        with tmp.open("w", encoding="utf-8") as file:
            json.dump(saved, file, allow_nan=False)
            file.flush()
            os.fsync(file.fileno())
        tmp.replace(path)

    @property
    def receipt_path(self):
        return self.pending_path.with_name(self.pending_path.name + ".receipt")

    def last_receipt(self):
        if self.receipt_path.exists():
            record = json.loads(self.receipt_path.read_text(encoding="utf-8"))
            if record["server"] == self.url and record["username"] == self.username:
                return record
        return None

    def _confirm(self, body, bill_id):
        # Preserve proof even if the till closes before displaying the receipt.
        self._save(dict(server=self.url, username=self.username, bill_id=bill_id,
                        request_id=body["request_id"], payment_mode=body["payment_mode"]),
                   self.receipt_path)
        self.pending_path.unlink()

    def submit(self, customer_name, items, payment_mode="Cash", *, checkout_id=None):
        """Reuse checkout_id for every attempt from the same cart, even after success."""
        with self._checkout():
            body = {"customer_name": customer_name, "items": items, "payment_mode": payment_mode}
            saved = self.pending()
            if saved:
                prior = dict(saved["body"])
                request_id = prior.pop("request_id")
                if body != prior or checkout_id not in (None, request_id):
                    raise ValueError("Resolve the pending bill before changing its details.")
            else:
                if checkout_id is not None and (not isinstance(checkout_id, str)
                        or not checkout_id.strip() or len(checkout_id) > 80):
                    raise ValueError("Invalid checkout identifier.")
                body["request_id"] = checkout_id or str(uuid.uuid4())
                self._save({"server": self.url, "username": self.username, "body": body})
            return self._send(self.pending()["body"])

    def _send(self, body):
        response = self.http.post("/bills", headers=self.headers, json=body)
        if response.status_code in (404, 409, 422):
            detail = response.json().get("detail")
            raise SaleRejected(detail if isinstance(detail, str) else "Check the sale details.")
        response.raise_for_status()
        result = response.json()
        bill_id = result.get("bill_id")
        if (type(bill_id) is not int or bill_id <= 0 or
                result.get("request_id") != body["request_id"]):
            raise ValueError("The server returned an invalid bill confirmation.")
        self._confirm(body, bill_id)
        return bill_id

    def _selected_request(self, request_id):
        saved = self.pending()
        if saved is None:
            raise ValueError("No pending bill.")
        if request_id is not None and request_id != saved["body"]["request_id"]:
            raise ValueError("The pending checkout has changed. Review it again.")
        return saved["body"]

    def retry_pending(self, request_id=None):
        with self._checkout():
            return self._send(self._selected_request(request_id))

    def settle_pending(self, request_id=None):
        """Recover the receipt if posted, otherwise block late delivery permanently."""
        with self._checkout():
            body = self._selected_request(request_id)
            request_id = body["request_id"]
            response = self.http.post("/bills/settle", headers=self.headers,
                                      json={"request_id": request_id})
            response.raise_for_status()
            data = response.json()
            status = data.get("status")
            bill_id = data.get("bill_id")
            if (data.get("request_id") != request_id or
                    status not in ("accepted", "deleted", "cancelled") or
                    (status == "accepted" and (type(bill_id) is not int or bill_id <= 0)) or
                    (status != "accepted" and bill_id is not None)):
                raise ValueError("The server returned an invalid settlement.")
            if status == "accepted":
                self._confirm(body, bill_id)
            else:
                self.pending_path.unlink()
            return data

    def close(self):
        try:
            if self.headers:
                self.http.delete("/session", headers=self.headers)
        finally:
            self.headers = {}
            self.username = None
            self.http.close()
