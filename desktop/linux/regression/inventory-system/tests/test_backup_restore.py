"""Backup/restore pipeline tests (v3.3 Feature 8).

Run against an isolated temp database (never the dev inventory.db):
backup creation, listing, retention, integrity verification, restore
round-trip with safety copy, and refusal paths.
"""
import os

import pytest
import sqlite3


def test_restore_rejects_unrelated_sqlite_database(isolated_db, tmp_path):
    path = tmp_path / "unrelated.db"
    with sqlite3.connect(path) as conn:
        for index in range(6):
            conn.execute(f"CREATE TABLE unrelated_{index}(id INTEGER)")
    pid = isolated_db.add_product("Keep stock", "Test", 7, 1.0, 2.0)
    ok, error = isolated_db.restore_backup(str(path))
    assert not ok
    assert "compatible Yuva" in error
    assert isolated_db.get_product_by_id(pid)["quantity"] == 7


def test_restore_safety_copy_preserves_wal_data(isolated_db):
    db = isolated_db
    backup = db.create_backup()
    keeper = db.get_connection()
    try:
        keeper.execute("PRAGMA wal_autocheckpoint=0")
        keeper.execute(
            "INSERT INTO products(name,category,quantity,purchase_price,selling_price) "
            "VALUES('Committed WAL item','Test',9,1,2)")
        keeper.commit()
        ok, safety = db.restore_backup(backup)
        assert ok, safety
        with sqlite3.connect(safety) as conn:
            assert conn.execute(
                "SELECT quantity FROM products WHERE name='Committed WAL item'"
            ).fetchone()[0] == 9
        assert not any(p["name"] == "Committed WAL item" for p in db.get_all_products())
    finally:
        keeper.close()


@pytest.fixture()
def isolated_db(monkeypatch, tmp_path):
    import database as db

    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(db, "DB_PATH", str(data / "inventory.db"))
    monkeypatch.setattr(db, "BACKUP_DIR", str(data / "backups"))
    os.makedirs(db.BACKUP_DIR, exist_ok=True)
    db.initialize_database()
    return db


def test_backup_creates_listable_file(isolated_db, tmp_path):
    dest = isolated_db.create_backup()
    assert dest and os.path.isfile(dest)
    backups = isolated_db.list_backups()
    assert len(backups) == 1
    assert backups[0]["path"] == dest
    assert backups[0]["size"] > 0
    assert "mtime" in backups[0]


def test_backup_custom_location(isolated_db, tmp_path):
    custom = tmp_path / "custom"
    dest = isolated_db.create_backup(str(custom))
    assert dest and os.path.isfile(dest)
    assert os.path.dirname(dest) == str(custom)
    assert len(isolated_db.list_backups(str(custom))) == 1


def test_backup_retention_keeps_ten(isolated_db):
    import database as db

    for i in range(11):
        name = f"inventory_backup_2020010{i}_000000.db"
        with open(os.path.join(db.BACKUP_DIR, name), "w") as f:
            f.write("dummy")
    dest = isolated_db.create_backup()
    assert dest
    assert len(isolated_db.list_backups()) == 10


def test_restore_round_trip_with_safety_copy(isolated_db):
    import database as db

    pid = db.add_product("Backup Cover", "Accessories", 5, 10.0, 20.0,
                         product_code="PC-BKP")
    dest = db.create_backup()
    assert dest
    db.add_product("After Backup", "Accessories", 1, 1.0, 2.0,
                   product_code="PC-AFTER")
    ok, safety = db.restore_backup(dest, created_by="admin")
    assert ok, safety
    assert os.path.isfile(safety)
    assert "pre_restore_" in os.path.basename(safety)
    names = [p["name"] for p in db.get_all_products()]
    assert "Backup Cover" in names
    assert "After Backup" not in names
    ok2, err2 = db.verify_backup_integrity(db.DB_PATH)
    assert ok2, err2


def test_restore_refuses_corrupt_file(isolated_db, tmp_path):
    import database as db

    pid = db.add_product("Keep Me", "Accessories", 3, 1.0, 2.0,
                         product_code="PC-KEEP")
    bad = tmp_path / "bad.db"
    bad.write_text("this is not a database")
    ok, err = db.restore_backup(str(bad))
    assert ok is False
    assert err
    # live DB untouched
    assert db.get_product_by_id(pid)["quantity"] == 3


def test_backup_verification_escapes_uri_characters(isolated_db, tmp_path):
    target = tmp_path / "shop #100% backup"
    backup = isolated_db.create_backup(str(target))
    assert backup
    ok, error = isolated_db.verify_backup_integrity(backup)
    assert ok, error


def test_restore_refuses_missing_and_live_file(isolated_db):
    import database as db

    ok, err = db.restore_backup("/nonexistent/path/x.db")
    assert ok is False
    ok2, err2 = db.restore_backup(db.DB_PATH)
    assert ok2 is False


def test_settings_backup_now_uses_location(isolated_db, app_root, tmp_path, monkeypatch):
    from ui.settings_page import SettingsPage
    import authorization as auth
    assert isolated_db.create_first_admin("synthetic_backup_admin", "Synthetic123!")
    session=auth.issue(isolated_db.validate_user("synthetic_backup_admin","Synthetic123!"))
    app_root._current_user=session
    monkeypatch.setattr("tkinter.messagebox.showinfo",lambda *a,**k:None)
    monkeypatch.setattr("tkinter.messagebox.showerror",lambda *a,**k:pytest.fail(str(a)))
    page=None
    try:
        pid=isolated_db.add_product("Synthetic saved stock","Test",7,2,4)
        page=SettingsPage(app_root)
        dest=tmp_path/"shopbackups"
        page.e_backup.delete(0,"end");page.e_backup.insert(0,str(dest))
        page._backup_now()
        backups=isolated_db.list_backups(str(dest))
        assert len(backups)==1
        assert os.path.dirname(backups[0]["path"])==str(dest)
        assert isolated_db.verify_backup_integrity(backups[0]["path"])[0]
        with sqlite3.connect(backups[0]["path"]) as copy:
            assert copy.execute("SELECT quantity FROM products WHERE id=?",(pid,)).fetchone()[0]==7
        page._refresh_backup_label()
    finally:
        if page is not None:page.destroy()
        app_root._current_user=None
        auth.end(session)


def test_settings_backup_denied_for_non_admin(isolated_db, app_root, monkeypatch):
    from ui.settings_page import SettingsPage
    import authorization as auth
    import account_admin
    assert isolated_db.create_first_admin("synthetic_owner","Synthetic123!")
    owner=auth.issue(isolated_db.validate_user("synthetic_owner","Synthetic123!"))
    account_admin.create(owner,"synthetic_cashier","Synthetic123!","user")
    auth.end(owner)
    cashier=auth.issue(isolated_db.validate_user("synthetic_cashier","Synthetic123!"))
    app_root._current_user=cashier
    shown=[]
    monkeypatch.setattr("tkinter.messagebox.showwarning",lambda *a,**k:shown.append(a))
    monkeypatch.setattr(isolated_db,"create_backup",lambda *a,**k:pytest.fail("Non-admin reached backup service"))
    monkeypatch.setattr("tkinter.filedialog.askopenfilename",lambda *a,**k:pytest.fail("Non-admin reached restore picker"))
    page=None
    try:
        page=SettingsPage(app_root)
        page._backup_now()
        page._restore_backup()
        assert len(shown)==2
    finally:
        if page is not None:page.destroy()
        app_root._current_user=None
        auth.end(cashier)


def test_backup_contains_wal_writes_while_old_reader_is_active(isolated_db, tmp_path):
    from contextlib import closing
    from pathlib import Path
    db = isolated_db
    pid = db.add_product("Busy store", "Test", 20, 60, 118)
    with closing(db.get_connection()) as reader, closing(db.get_connection()) as writer:
        reader.execute("BEGIN")
        query = "SELECT quantity FROM products WHERE id=?"
        assert reader.execute(query, (pid,)).fetchone()[0] == 20
        writer.execute("UPDATE products SET quantity=17 WHERE id=?", (pid,))
        writer.commit()
        assert reader.execute(query, (pid,)).fetchone()[0] == 20
        backup = Path(db.create_backup())
        assert db.verify_backup_integrity(backup)[0]
        assert not list(backup.parent.glob(backup.name + "-*"))
        with closing(sqlite3.connect(backup.as_uri()+"?mode=ro&immutable=1", uri=True)) as copy:
            assert copy.execute(query, (pid,)).fetchone()[0] == 17


def test_backup_never_overwrites_another_snapshot(isolated_db):
    db = isolated_db
    first = db.create_backup()
    second = db.create_backup()
    assert first and second and first != second
    assert os.path.isfile(first) and os.path.isfile(second)


def test_restore_rollback_when_initialization_fails(isolated_db, monkeypatch):
    db = isolated_db
    backup = db.create_backup()
    pid = db.add_product("Preserve me", "Test", 14, 50, 100)
    def fail():
        raise RuntimeError("simulated initialization failure")
    monkeypatch.setattr(db, "initialize_database", fail)
    ok, message = db.restore_backup(backup)
    assert not ok and "Reverted" in message
    assert db.get_product_by_id(pid)["quantity"] == 14
