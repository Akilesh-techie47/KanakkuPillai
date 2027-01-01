"""Atomic, administrator-only account management."""
import authorization as auth
import database as db

ROLES = ('admin', 'user', 'stock_manager')


def _audit(c, actor, action, target, details):
    c.execute('INSERT INTO activity_log(username,action,ref_type,ref_id,details,ts) '
              'VALUES(?,?,\'user\',?,?,CURRENT_TIMESTAMP)', (actor['username'], action, target, details))


def _transaction(session, work):
    c = db.get_connection()
    try:
        c.execute('BEGIN IMMEDIATE'); actor = auth.require(c, session, 'users.manage')
        result = work(c, actor); c.commit(); return result
    except BaseException:
        c.rollback(); raise
    finally: c.close()


def create(session, username, password, role):
    c = db.get_readonly_connection()
    try: auth.require(c, session, 'users.manage')
    finally: c.close()
    if role not in ROLES or not isinstance(username, str) or not 1 <= len(username.strip()) <= 128:
        raise ValueError('Invalid account or role.')
    if not isinstance(password, str) or not 8 <= len(password.encode()) <= 72:
        raise ValueError('Password must be 8–72 bytes.')
    import bcrypt  # Fail closed if unavailable.
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    def work(c, actor):
        if c.execute('SELECT 1 FROM users WHERE lower(trim(username))=lower(trim(?))', (username,)).fetchone():
            raise ValueError('Account already exists.')
        uid = c.execute('INSERT INTO users(username,password_hash,role) VALUES(?,?,?)',
                        (username.strip(), hashed, role)).lastrowid
        _audit(c, actor, 'user_create', uid, role); return uid
    return _transaction(session, work)


def change_role(session, target, role):
    if role is not None and role not in ROLES: raise ValueError('Invalid role.')
    def work(c, actor):
        if target == actor['id']: raise ValueError('Cannot change your own role.')
        row = c.execute('SELECT role FROM users WHERE id=?', (target,)).fetchone()
        if not row: raise ValueError('Account not found.')
        if row['role'] == 'admin' and role != 'admin' and c.execute(
                "SELECT count(*) FROM users WHERE role='admin'").fetchone()[0] <= 1:
            raise ValueError('Cannot remove the last administrator.')
        c.execute('UPDATE users SET role=? WHERE id=?', (role, target))
        _audit(c, actor, 'user_role', target, role or 'disabled')
    return _transaction(session, work)


def delete(session, target):
    def work(c, actor):
        if target == actor['id']: raise ValueError('Cannot delete your own account.')
        row = c.execute('SELECT role FROM users WHERE id=?', (target,)).fetchone()
        if not row: raise ValueError('Account not found.')
        if row['role'] == 'admin' and c.execute("SELECT count(*) FROM users WHERE role='admin'").fetchone()[0] <= 1:
            raise ValueError('Cannot delete the last administrator.')
        c.execute('DELETE FROM users WHERE id=?', (target,)); _audit(c, actor, 'user_delete', target, '')
    return _transaction(session, work)
