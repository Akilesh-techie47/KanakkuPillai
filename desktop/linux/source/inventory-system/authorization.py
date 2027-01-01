"""Current-account checks shared by desktop navigation and protected services."""
import hmac
import functools
import inspect
import secrets
import threading

_desktop = threading.local()
_sessions = {}
_sessions_lock = threading.Lock()
_LEGACY_INFRASTRUCTURE = frozenset({
    'get_connection', 'get_readonly_connection', 'validate_user', 'log_activity',
})


def bind_desktop(session):
    """Bind the Tk thread to its authenticated account; None ends the session."""
    _desktop.session = session


def check_legacy_transaction(conn):
    """Recheck the desktop identity on the transaction's own connection."""
    session = getattr(_desktop, 'session', None)
    if session is not None:
        user = current(conn, session)
        if not user or user['role'] == 'stock_manager':
            raise PermissionError('This operation is unavailable to this account.')


def protect_desktop_database(namespace):
    """Deny legacy database entry points to a stock-only or revoked Tk session.

    Internal connection helpers remain available to the separately authorized stock
    service. This is an application boundary, not a sandbox for arbitrary Python.
    """
    def guarded(fn):
        @functools.wraps(fn)
        def call(*args, **kwargs):
            session = getattr(_desktop, 'session', None)
            if session is not None:
                user = live(session)
                if not user or user['role'] == 'stock_manager':
                    raise PermissionError('This operation is unavailable to this account.')
            return fn(*args, **kwargs)
        return call
    for name, fn in list(namespace.items()):
        if (not name.startswith('_') and name not in _LEGACY_INFRASTRUCTURE
            and inspect.isfunction(fn) and fn.__module__ == namespace['__name__']):
            namespace[name] = guarded(fn)

CAPABILITIES = {
    'admin': frozenset({'stock.read', 'stock.adjust', 'stock.expiry', 'stock.import', 'stock.export', 'stock.configure', 'users.manage'}),
    'stock_manager': frozenset({'stock.read', 'stock.adjust', 'stock.expiry', 'stock.import', 'stock.export', 'stock.configure'}),
}


def issue(verified_user):
    """Issue a process-local desktop session after successful password verification."""
    import database as db
    if not isinstance(verified_user, dict): raise PermissionError('Sign in again.')
    conn = db.get_readonly_connection()
    try:
        row = conn.execute('SELECT id,username,role,password_hash,auth_version FROM users WHERE id=?',
                           (verified_user.get('id'),)).fetchone()
        stamp = verified_user.get('password_hash')
        if (not row or not isinstance(stamp, str) or row['role'] not in ('admin','user','stock_manager')
            or any(row[k] != verified_user.get(k) for k in ('username','role','auth_version'))
            or not hmac.compare_digest(row['password_hash'], stamp)):
            raise PermissionError('Sign in again.')
        identity = {k: row[k] for k in ('id','username','role','auth_version')}
    finally: conn.close()
    token = secrets.token_urlsafe(32)
    with _sessions_lock: _sessions[token] = identity.copy()
    return dict(identity, session_handle=token)


def end(session):
    if isinstance(session, dict):
        with _sessions_lock: _sessions.pop(session.get('session_handle'), None)


def current(conn, session):
    if not isinstance(session, dict) or not isinstance(session.get('session_handle'), str): return None
    with _sessions_lock: identity = _sessions.get(session['session_handle'])
    keys = ('id','username','role','auth_version')
    if not identity or any(identity[k] != session.get(k) for k in keys): return None
    row = conn.execute('SELECT id,username,role,auth_version FROM users WHERE id=?', (identity['id'],)).fetchone()
    if not row or any(row[k] != identity[k] for k in keys): return None
    return {k: row[k] for k in keys}


def live(session):
    import database as db
    try:
        conn = db.get_readonly_connection()
        try: return current(conn, session)
        finally: conn.close()
    except Exception: return None


def require(conn, session, capability):
    user = current(conn, session)
    if not user or capability not in CAPABILITIES.get(user['role'], ()): raise PermissionError('Access denied.')
    return user
