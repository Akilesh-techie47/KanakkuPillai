"""Explicit-path durable security metadata for the opt-in owner service."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import secrets
import sqlite3
from pathlib import Path
import time
import uuid


class RegistryConflict(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat()


def _digest(token):
    return hashlib.sha256(token.encode("utf-8")).digest()


class DeviceRegistry:
    def __init__(self, path):
        self.path = str(path)

    @contextmanager
    def connection(self, *, write=False, create=False):
        uri = Path(self.path).resolve().as_uri() + ("?mode=rwc" if create else "?mode=rw")
        conn = sqlite3.connect(uri, uri=True, timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            if write:
                conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self):
        """Explicit, transactional migration. Never chooses a shop path."""
        with self.connection(write=True, create=True) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2):
                raise RegistryConflict("Unsupported registry schema")
            if version == 0:
                conn.execute("""CREATE TABLE counters(
                    id TEXT PRIMARY KEY, label TEXT NOT NULL, section TEXT NOT NULL,
                    discount_limit REAL NOT NULL, version INTEGER NOT NULL DEFAULT 1,
                    active INTEGER NOT NULL DEFAULT 1)""")
                conn.execute("""CREATE TABLE devices(
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('owner','terminal')),
                    username TEXT NOT NULL, account_id INTEGER NOT NULL, counter_id TEXT REFERENCES counters(id),
                    token_hash BLOB NOT NULL UNIQUE, active INTEGER NOT NULL DEFAULT 1,
                    version INTEGER NOT NULL DEFAULT 1)""")
                conn.execute("""CREATE UNIQUE INDEX active_terminal_counter ON devices(counter_id)
                    WHERE kind='terminal' AND active=1""")
                conn.execute("PRAGMA user_version=1")
            if version < 2:
                conn.execute("""CREATE TABLE audit(
                    id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL,
                    device TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL,
                    result TEXT NOT NULL)""")
                conn.execute("""CREATE TABLE desktop_seen(
                    device_id TEXT PRIMARY KEY REFERENCES devices(id),
                    username TEXT NOT NULL, counter_id TEXT NOT NULL REFERENCES counters(id),
                    session_id TEXT NOT NULL, seen_at TEXT NOT NULL, expires_at REAL NOT NULL,
                    device_version INTEGER NOT NULL)""")
                conn.execute("PRAGMA user_version=2")

    @staticmethod
    def audit(conn, actor, device, action, target, result):
        conn.execute("INSERT INTO audit(at,actor,device,action,target,result) VALUES(?,?,?,?,?,?)",
                     (_now(), actor, device, action, target, result))

    def denied(self, actor, device, action, target):
        with self.connection(write=True) as conn:
            self.audit(conn, actor, device, action, target, "denied")

    def list_public(self):
        with self.connection() as conn:
            return {
                "counters": [dict(r) for r in conn.execute(
                    "SELECT id,label,section,discount_limit,version,active FROM counters ORDER BY id")],
                "devices": [dict(r) for r in conn.execute(
                    "SELECT id,kind,username,counter_id,active,version FROM devices ORDER BY id")],
                "audit": [dict(r) for r in conn.execute(
                    "SELECT id,at,actor,device,action,target,result FROM audit ORDER BY id DESC LIMIT 100")],
            }

    def mutate(self, action, target, values, expected, actor, actor_device, actor_revision):
        """Internal transaction. Call only after server-side authorization and step-up."""
        token = None
        try:
            with self.connection(write=True) as conn:
                authority = conn.execute("""SELECT 1 FROM devices WHERE id=? AND kind='owner'
                    AND username=? AND active=1 AND version=?""",
                    (actor_device, actor, actor_revision)).fetchone()
                if not authority:
                    raise RegistryConflict("Owner device authority changed")
                if action == "create_counter":
                    conn.execute("INSERT INTO counters(id,label,section,discount_limit) VALUES(?,?,?,?)",
                                 (target, values["label"], values["section"], values["discount_limit"]))
                elif action == "enroll":
                    if values["kind"] == "terminal":
                        self.require_counter(conn, values["counter_id"])
                    token = secrets.token_urlsafe(32)
                    conn.execute("""INSERT INTO devices(id,kind,username,account_id,counter_id,token_hash)
                        VALUES(?,?,?,?,?,?)""", (target, values["kind"], values["username"],
                                              values["account_id"], values.get("counter_id"), _digest(token)))
                elif action == "assign":
                    self.require_counter(conn, values["counter_id"])
                    current = conn.execute("SELECT kind FROM devices WHERE id=?", (target,)).fetchone()
                    if not current or current["kind"] != "terminal":
                        raise RegistryConflict("Only terminal assignments can change")
                    changed = conn.execute("""UPDATE devices SET username=?,account_id=?,counter_id=?,version=version+1
                        WHERE id=? AND active=1 AND version=?""",
                        (values["username"], values["account_id"], values.get("counter_id"), target, expected)).rowcount
                    if changed != 1:
                        raise RegistryConflict("Device changed or was revoked")
                elif action == "revoke":
                    current = conn.execute("SELECT kind FROM devices WHERE id=?", (target,)).fetchone()
                    if current and current["kind"] == "owner" and conn.execute(
                        "SELECT COUNT(*) FROM devices WHERE kind='owner' AND active=1"
                    ).fetchone()[0] <= 1:
                        raise RegistryConflict("Enroll another owner device before revoking the last one")
                    changed = conn.execute("""UPDATE devices SET active=0,version=version+1
                        WHERE id=? AND active=1 AND version=?""", (target, expected)).rowcount
                    if changed != 1:
                        raise RegistryConflict("Device changed or was revoked")
                elif action == "revoke_counter":
                    changed = conn.execute("""UPDATE counters SET active=0,version=version+1
                        WHERE id=? AND active=1 AND version=?""", (target, expected)).rowcount
                    if changed != 1:
                        raise RegistryConflict("Counter changed or was revoked")
                else:
                    raise RegistryConflict("Unknown action")
                self.audit(conn, actor, actor_device, action, target, "ok")
        except sqlite3.IntegrityError as error:
            raise RegistryConflict("Duplicate registration or invalid counter") from error
        return token

    @staticmethod
    def require_counter(conn, counter_id):
        if not conn.execute("SELECT 1 FROM counters WHERE id=? AND active=1",
                            (counter_id,)).fetchone():
            raise RegistryConflict("Counter is unavailable")

    def bootstrap_owner(self, db, username, password, device_id):
        """Local operator only. Never expose this first-owner bootstrap as HTTP."""
        import re
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", device_id):
            raise ValueError("Invalid device identifier")
        account = db.validate_user(username, password)
        if not account or account.get("role") != "admin":
            raise PermissionError("Owner authentication required")
        token = secrets.token_urlsafe(32)
        with self.connection(write=True) as conn:
            if conn.execute("SELECT 1 FROM devices WHERE kind='owner'").fetchone():
                raise RegistryConflict("Owner bootstrap already used")
            conn.execute("""INSERT INTO devices(id,kind,username,account_id,token_hash)
                VALUES(?,'owner',?,?,?)""", (device_id, account["username"], account["id"], _digest(token)))
            self.audit(conn, account["username"], device_id, "bootstrap_owner", device_id, "ok")
        return token

    def device(self, device_id):
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM devices WHERE id=? AND active=1", (device_id,)).fetchone()
            return dict(row) if row else None

    def terminal(self, counter_id):
        with self.connection() as conn:
            row = conn.execute("""SELECT d.username,d.account_id,d.token_hash,d.version AS device_version,
                c.label,c.section,c.discount_limit,c.version AS counter_version
                FROM devices d JOIN counters c ON c.id=d.counter_id
                WHERE d.kind='terminal' AND d.active=1 AND c.active=1 AND c.id=?""", (counter_id,)).fetchone()
            return dict(row) if row else None

    def terminal_ids(self):
        with self.connection() as conn:
            return [r[0] for r in conn.execute(
                """SELECT d.counter_id FROM devices d JOIN counters c ON c.id=d.counter_id
                    WHERE d.kind='terminal' AND d.active=1 AND c.active=1""")]

    def active_counters(self):
        with self.connection() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT id,label,section FROM counters WHERE active=1 ORDER BY id")]

    def desktop_observations(self):
        with self.connection() as conn:
            rows = conn.execute("""SELECT s.session_id,s.username,s.counter_id,s.seen_at,
                s.expires_at,c.label,c.section FROM desktop_seen s
                JOIN devices d ON d.id=s.device_id AND d.active=1 AND d.kind='terminal'
                AND d.version=s.device_version AND d.username=s.username
                AND d.counter_id=s.counter_id JOIN counters c ON c.id=s.counter_id AND c.active=1
                WHERE s.expires_at>?""", (time.time() - 3600,)).fetchall()
            return [{"session_id": r["session_id"], "employee": r["username"],
                     "counter_id": r["counter_id"], "counter": r["label"],
                     "section": r["section"], "last_seen": r["seen_at"],
                     "status": "active" if r["expires_at"] > time.time() else "stale",
                     "source": "desktop"} for r in rows]

    @property
    def counters(self):
        return CounterView(self)

    @property
    def owners(self):
        return OwnerView(self)


class CounterView:
    def __init__(self, registry):
        self.registry = registry

    def get(self, key):
        from owner_command import Counter
        row = self.registry.terminal(key)
        if not row:
            return None
        return Counter(row["label"], row["section"], frozenset([row["username"]]),
                       row["token_hash"], row["discount_limit"],
                       (row["device_version"], row["counter_version"]), row["account_id"])

    def items(self):
        return [(key, value) for key in self.registry.terminal_ids()
                if (value := self.get(key)) is not None]


class OwnerView:
    def __init__(self, registry):
        self.registry = registry

    def get(self, key):
        from owner_command import OwnerDevice
        row = self.registry.device(key)
        if not row or row["kind"] != "owner":
            return None
        return OwnerDevice(row["username"], row["token_hash"], row["version"], row["account_id"])


class DesktopObserver:
    """Opt-in local observer. Supply a provisioned terminal token in memory only.

    Use only with a registry on the same host. Remote desktops need a separate
    authenticated HTTPS heartbeat transport, which is not provided here.
    """
    def __init__(self, registry, db, device_id, token):
        self.registry, self.db = registry, db
        self.device_id, self.token = device_id, token
        self.session_id = None
        self.username = None
        self.account_id = None
        self.version = None

    def start(self, authenticated_user):
        self.stop()
        self.version = None
        self.username = authenticated_user["username"]
        self.account_id = authenticated_user["id"]
        self.session_id = uuid.uuid4().hex
        if not self.heartbeat():
            self.session_id = None
            return False
        return True

    def heartbeat(self):
        if not self.session_id:
            return False
        conn = self.db.get_connection()
        try:
            user = conn.execute("SELECT id,role FROM users WHERE username=?", (self.username,)).fetchone()
        finally:
            conn.close()
        if not user or user["id"] != self.account_id or user["role"] not in ("admin", "user"):
            return False
        with self.registry.connection(write=True) as conn:
            device = conn.execute("""SELECT * FROM devices WHERE id=? AND kind='terminal'
                AND active=1 AND username=?""", (self.device_id, self.username)).fetchone()
            if (not device or not conn.execute("SELECT 1 FROM counters WHERE id=? AND active=1",
                                                (device["counter_id"],)).fetchone()
                    or device["account_id"] != self.account_id or
                    not secrets.compare_digest(device["token_hash"], _digest(self.token))):
                return False
            if self.version is not None and self.version != device["version"]:
                return False
            self.version = device["version"]
            previous = conn.execute("SELECT session_id,expires_at,device_version FROM desktop_seen WHERE device_id=?",
                                    (self.device_id,)).fetchone()
            if (previous and previous["session_id"] != self.session_id
                    and previous["expires_at"] > time.time()
                    and previous["device_version"] == device["version"]):
                return False
            conn.execute("""INSERT INTO desktop_seen(device_id,username,counter_id,session_id,
                seen_at,expires_at,device_version) VALUES(?,?,?,?,?,?,?)
                ON CONFLICT(device_id) DO UPDATE SET username=excluded.username,
                counter_id=excluded.counter_id,session_id=excluded.session_id,seen_at=excluded.seen_at,
                expires_at=excluded.expires_at,device_version=excluded.device_version""",
                (self.device_id, self.username, device["counter_id"], self.session_id,
                 _now(), time.time() + 90, device["version"]))
            if not previous or previous["session_id"] != self.session_id:
                self.registry.audit(conn, self.username, self.device_id,
                                    "desktop_login", device["counter_id"], "ok")
        return True

    def stop(self):
        if not self.session_id:
            return
        with self.registry.connection(write=True) as conn:
            deleted = conn.execute("DELETE FROM desktop_seen WHERE device_id=? AND session_id=?",
                                   (self.device_id, self.session_id)).rowcount
            if deleted:
                self.registry.audit(conn, self.username, self.device_id,
                                    "desktop_logout", self.device_id, "ok")
        self.session_id = None
        self.username = None
        self.account_id = None
        self.version = None
