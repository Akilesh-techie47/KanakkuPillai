"""Local recovery for an active, pre-enrolled administrator.

Only pre-enrolled administrators can redeem a saved code. No delivery provider
or universal recovery credential is provided.
"""
import hashlib
import hmac
import secrets
import time

import authorization as auth
import database as db

WINDOW = 15 * 60
ACCOUNT_LIMIT = 5
GLOBAL_LIMIT = 20
CODE_LIFETIME = 365 * 86400
_SCHEMA = {
    "recovery_codes": """CREATE TABLE recovery_codes(
        user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        auth_version INTEGER NOT NULL, digest BLOB NOT NULL CHECK(length(digest)=32),
        issued_at INTEGER NOT NULL, expires_at INTEGER NOT NULL CHECK(expires_at>issued_at))""",
    "recovery_attempts": """CREATE TABLE recovery_attempts(
        subject TEXT PRIMARY KEY, started INTEGER NOT NULL, count INTEGER NOT NULL)""",
}


def _schema(conn, *, create=False):
    """Install both tables together only on an authenticated Admin action."""
    if not conn.in_transaction or conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        raise RuntimeError("Recovery requires a protected transaction.")
    found = dict(conn.execute("""SELECT name,sql FROM sqlite_master
        WHERE lower(name) IN ('recovery_codes','recovery_attempts')
        OR (type='trigger' AND lower(tbl_name) IN ('recovery_codes','recovery_attempts'))"""))
    if not found:
        if not create:
            return False
        for statement in _SCHEMA.values():
            conn.execute(statement)
    elif found != _SCHEMA:
        raise RuntimeError("Unsupported recovery schema.")
    return True


def _replace_password(conn, uid, version, hashed):
    changed = conn.execute("UPDATE users SET password_hash=? WHERE id=? AND auth_version=?",
                           (hashed, uid, version))
    if changed.rowcount != 1 or conn.execute(
            "SELECT auth_version FROM users WHERE id=?", (uid,)).fetchone()[0] != version + 1:
        raise RuntimeError("Account change could not invalidate previous sessions.")
    conn.execute("DELETE FROM recovery_codes WHERE user_id=?", (uid,))


def _digest(value):
    return hashlib.sha256(value.encode("utf-8")).digest()


def _password(value):
    return isinstance(value, str) and bool(value.strip()) and 8 <= len(value.encode("utf-8")) <= 72


def _audit(conn, username, action, user_id):
    conn.execute("""INSERT INTO activity_log(username,action,ref_type,ref_id,details,ts)
                    VALUES(?,?,'user',?,'',CURRENT_TIMESTAMP)""",
                 (username, action, user_id))


def _step_up(conn, session, current_password):
    import bcrypt
    if not isinstance(current_password, str) or not 1 <= len(current_password.encode()) <= 72:
        raise PermissionError("Unable to verify account.")
    actor = auth.require(conn, session, "users.manage")
    _schema(conn, create=True)
    subject = "enroll:" + str(actor["id"])
    if not _attempt(conn, subject, ACCOUNT_LIMIT, int(time.time())):
        conn.commit()
        raise PermissionError("Unable to verify account.")
    row = conn.execute("SELECT password_hash,auth_version FROM users WHERE id=? AND role='admin'",
                       (actor["id"],)).fetchone()
    if not row or not bcrypt.checkpw(current_password.encode(), row["password_hash"].encode()):
        conn.commit()
        raise PermissionError("Unable to verify account.")
    conn.execute("DELETE FROM recovery_attempts WHERE subject=?", (subject,))
    return actor, row


def enroll(session, current_password):
    """Return a new code once, after live Admin authorization and reauthentication."""
    conn = db.get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        actor, row = _step_up(conn, session, current_password)
        code = secrets.token_urlsafe(32)
        now = int(time.time())
        conn.execute("""INSERT OR REPLACE INTO recovery_codes
            (user_id,auth_version,digest,issued_at,expires_at) VALUES(?,?,?,?,?)""",
                     (actor["id"], row["auth_version"], _digest(code), now, now + CODE_LIFETIME))
        _audit(conn, actor["username"], "recovery_enrolled", actor["id"])
        conn.commit()
        return code
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def reset_staff(session, admin_password, target_id, new_password, *, expected):
    """Admin-only staff reset. Other administrators cannot be reset this way."""
    import bcrypt
    if type(target_id) is not int or not _password(new_password):
        raise ValueError("Invalid reset request.")
    conn = db.get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        actor, _ = _step_up(conn, session, admin_password)
        target = conn.execute("SELECT username,role,auth_version FROM users WHERE id=?", (target_id,)).fetchone()
        if (not target or tuple(target) != expected or target_id == actor["id"]
                or target["role"] not in ("user", "stock_manager")):
            raise PermissionError("Staff reset unavailable.")
        hashed = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
        _replace_password(conn, target_id, target["auth_version"], hashed)
        _audit(conn, actor["username"], "staff_password_reset", target_id)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_own_account(session, current_password, username, password):
    """Commit the name, credential and audit together or leave all unchanged."""
    import bcrypt
    if (not username and not password) or len(username) > 128 or (password and not _password(password)):
        raise ValueError("Enter a new username or a nonblank password of 8–72 bytes.")
    conn = db.get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        actor, row = _step_up(conn, session, current_password)
        name = username or actor['username']
        if not password and name == actor['username']:
            raise ValueError("Enter a different username.")
        if conn.execute("SELECT 1 FROM users WHERE id<>? AND lower(trim(username))=lower(trim(?))",
                        (actor['id'], name)).fetchone():
            raise ValueError("That username is unavailable.")
        hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode() if password else row['password_hash']
        conn.execute("UPDATE users SET username=?, password_hash=? WHERE id=?", (name,hashed,actor['id']))
        if conn.execute("SELECT auth_version FROM users WHERE id=?", (actor['id'],)).fetchone()[0] != row['auth_version']+1:
            raise RuntimeError("Session invalidation failed.")
        conn.execute("DELETE FROM recovery_codes WHERE user_id=?", (actor['id'],))
        _audit(conn, actor["username"], "password_change" if password else "username_change", actor["id"])
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def _attempt(conn, subject, limit, now):
    row = conn.execute("SELECT started,count FROM recovery_attempts WHERE subject=?", (subject,)).fetchone()
    if row and now - row["started"] < WINDOW:
        if row["count"] >= limit:
            return False
        conn.execute("UPDATE recovery_attempts SET count=count+1 WHERE subject=?", (subject,))
    else:
        conn.execute("INSERT OR REPLACE INTO recovery_attempts(subject,started,count) VALUES(?,?,1)",
                     (subject, now))
    return True


def redeem(username, code, new_password):
    """Generic success/failure only. Consume code and change password atomically."""
    import bcrypt
    if (not isinstance(username, str) or not 1 <= len(username.strip()) <= 128
        or not isinstance(code, str) or len(code) > 128 or not _password(new_password)):
        return False
    subject = "user:" + _digest(username.strip().casefold()).hex()
    conn = db.get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if not _schema(conn):
            return False
        now = int(time.time())
        conn.execute("DELETE FROM recovery_attempts WHERE started < ?", (now - WINDOW,))
        if not _attempt(conn, "global", GLOBAL_LIMIT, now) or not _attempt(conn, subject, ACCOUNT_LIMIT, now):
            conn.commit()
            return False
        rows = conn.execute("""SELECT u.id,u.username,u.role,u.auth_version,
            r.auth_version AS enrolled_version,r.digest,r.issued_at,r.expires_at
            FROM users u LEFT JOIN recovery_codes r ON r.user_id=u.id
            WHERE lower(trim(u.username))=lower(trim(?)) LIMIT 2""",
                            (username,)).fetchall()
        row = rows[0] if len(rows) == 1 else None
        supplied = _digest(code)
        matched = hmac.compare_digest(supplied, row["digest"] if row and isinstance(row["digest"],bytes) else bytes(32))
        if (not row or not matched or row["role"] != "admin"
                or row["auth_version"] != row["enrolled_version"]
                or not row["issued_at"] <= now < row["expires_at"]):
            conn.commit()
            return False
        hashed = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
        _replace_password(conn, row["id"], row["auth_version"], hashed)
        conn.execute("DELETE FROM recovery_attempts WHERE subject=?", (subject,))
        _audit(conn, row["username"], "password_recovered", row["id"])
        conn.commit()
        return True
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
