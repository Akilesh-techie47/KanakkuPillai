"""Synthetic-only integration tests. No installed profile or live database."""
import os
import sys
import tempfile
import unittest
import uuid
import logging
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TMP = tempfile.TemporaryDirectory(prefix='kp-stock-tests-')
os.environ['APPDATA'] = TMP.name
os.environ['LOCALAPPDATA'] = TMP.name
sys.frozen = True
sys._MEIPASS = str(ROOT / 'source' / 'inventory-system')
sys.path.insert(0, sys._MEIPASS)
logging.getLogger().addHandler(logging.NullHandler())
import database as db
import authorization as auth
import account_admin as accounts
import stock_management as stock
import inventory_tracking as tracking


def request():
    return uuid.uuid4().hex


class StockTests(unittest.TestCase):
    def setUp(self):
        auth.bind_desktop(None)
        db.DB_PATH = str(Path(TMP.name) / (request() + '.db'))
        db.initialize_database()
        self.assertTrue(db.create_first_admin('synthetic_admin', 'Synthetic123!'))
        self.admin = auth.issue(db.validate_user('synthetic_admin', 'Synthetic123!'))
        self.sid = accounts.create(self.admin, 'synthetic_stock', 'Synthetic123!', 'stock_manager')
        self.stock = auth.issue(db.validate_user('synthetic_stock', 'Synthetic123!'))
        self.uid = accounts.create(self.admin, 'synthetic_cashier', 'Synthetic123!', 'user')
        self.cashier = auth.issue(db.validate_user('synthetic_cashier', 'Synthetic123!'))
        self.pid = db.add_product('Synthetic paper', 'Stationery', 10, 5, 10, product_code='SYN001')

    def tearDown(self):
        auth.bind_desktop(None)

    def scalar(self, sql, params=()):
        c = db.get_readonly_connection()
        try: return c.execute(sql, params).fetchone()[0]
        finally: c.close()

    def test_stock_projection_and_role_denials(self):
        rows = stock.catalogue(self.stock)
        self.assertEqual(rows[0]['quantity'], 10)
        self.assertNotIn('selling_price', rows[0])
        self.assertNotIn('purchase_price', rows[0])
        with self.assertRaises(PermissionError): stock.catalogue(self.cashier)
        with self.assertRaises(PermissionError): accounts.create(self.stock, 'other', 'Synthetic123!', 'admin')
        with self.assertRaises(PermissionError): accounts.change_role(self.stock, self.sid, 'admin')
        auth.bind_desktop(self.stock)
        for fn in (lambda: db.get_all_products(), lambda: db.create_bill('x', []),
                   lambda: db.add_product('x','Other',1,1,2),
                   lambda: db.record_customer_receipt(1, 5), lambda: db.get_bill_summary()):
            with self.assertRaises(PermissionError): fn()
        self.assertEqual(stock.catalogue(self.stock)[0]['quantity'], 10)

    def test_count_audit_retry_and_conflict(self):
        rid = request()
        result = stock.count(self.stock, rid, self.pid, 10, 8, 'Counted')
        self.assertEqual(result, stock.count(self.stock, rid, self.pid, 10, 8, 'Counted'))
        with self.assertRaises(ValueError): stock.count(self.stock, rid, self.pid, 10, 7, 'Counted')
        with self.assertRaises(ValueError): stock.count(self.stock, request(), self.pid, 10, 7, 'Counted')
        self.assertEqual(self.scalar('SELECT quantity FROM products WHERE id=?',(self.pid,)), 8)
        self.assertEqual(self.scalar('SELECT count(*) FROM stock_manager_actions'), 1)
        self.assertEqual(stock.movements(self.stock, self.pid)[0]['change_qty'], -2)
        self.assertEqual(self.scalar("SELECT created_by FROM stock_history WHERE ref_type='stock_count'"), 'synthetic_stock')

    def test_audit_failure_rolls_back(self):
        c = db.get_connection()
        c.execute("CREATE TRIGGER fail_audit BEFORE INSERT ON stock_manager_actions BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
        c.commit(); c.close()
        with self.assertRaises(Exception): stock.count(self.stock, request(), self.pid, 10, 9, 'Counted')
        self.assertEqual(self.scalar('SELECT quantity FROM products WHERE id=?',(self.pid,)), 10)
        self.assertEqual(self.scalar("SELECT count(*) FROM stock_history WHERE ref_type='stock_count'"), 0)

    def test_concurrent_counts_serialize(self):
        def run(n):
            try: return stock.count(self.stock, request(), self.pid, 10, n, 'Counted')
            except ValueError: return None
        with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(run, [8, 9]))
        self.assertEqual(sum(r is not None for r in results), 1)
        self.assertEqual(self.scalar('SELECT count(*) FROM stock_manager_actions'), 1)

    def test_batch_expiry_and_tracking(self):
        c = db.get_connection()
        tracking.configure(c, self.pid, 'batch', [('Batch A', 10)])
        c.commit(); c.close()
        lot = stock.lots(self.stock, self.pid)[0]['id']
        stock.set_expiry(self.stock, request(), self.pid, lot, '2028-12-31')
        stock.count(self.stock, request(), self.pid, 10, 7, 'Counted', lot_id=lot)
        self.assertEqual(stock.lots(self.stock,self.pid)[0]['quantity'], 7)
        self.assertEqual(stock.lots(self.stock,self.pid)[0]['expiry_date'], '2028-12-31')
        with self.assertRaises(ValueError): stock.count(self.stock, request(), self.pid, 7, 0, 'Counted', lot_id=999999)
        with self.assertRaises(ValueError): stock.set_expiry(self.stock, request(), self.pid, 999999, '2028-12-31')

    def test_tracking_and_alert_are_audited_without_price_edits(self):
        stock.configure_tracking(self.stock, request(), self.pid, 10, 'batch', [('Batch A', 10)], 'Opening count')
        stock.set_alert(self.stock, request(), self.pid, 5, 3, 'Reorder threshold')
        self.assertEqual(stock.catalogue(self.stock)[0]['low_stock_threshold'], 3)
        self.assertEqual(self.scalar('SELECT selling_price FROM products WHERE id=?',(self.pid,)), 10)
        self.assertEqual(self.scalar('SELECT count(*) FROM stock_manager_actions'), 2)
        with self.assertRaises(ValueError): stock.set_alert(self.stock, request(), self.pid, 5, 4, 'Stale')
        with self.assertRaises(ValueError): stock.configure_tracking(self.stock, request(), self.pid, 10, 'batch', [('B', 10)], 'Again')

    def test_legacy_users_migrate_without_role_or_identity_changes(self):
        old = str(Path(TMP.name) / (request() + '.db'))
        c = sqlite3.connect(old)
        c.execute("CREATE TABLE users(id INTEGER PRIMARY KEY AUTOINCREMENT,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,role TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        c.executemany("INSERT INTO users(id,username,password_hash,role) VALUES(?,?,?,?)",
                      [(8,'legacy_admin','synthetic-hash','admin'),(12,'legacy_user','synthetic-hash','user')])
        c.commit(); c.close()
        db.DB_PATH = old
        db.initialize_database(); db.initialize_database()
        c = db.get_readonly_connection()
        try:
            self.assertEqual([tuple(r) for r in c.execute('SELECT id,username,role,auth_version FROM users ORDER BY id')],
                             [(8,'legacy_admin','admin',0),(12,'legacy_user','user',0)])
        finally: c.close()
        c = db.get_connection(); c.execute("UPDATE users SET role='stock_manager' WHERE id=12"); c.commit(); c.close()
        self.assertEqual(self.scalar('SELECT auth_version FROM users WHERE id=12'), 1)

    def test_serial_cannot_duplicate(self):
        c = db.get_connection()
        c.execute('UPDATE products SET quantity=1 WHERE id=?',(self.pid,))
        tracking.configure(c, self.pid, 'serial', [('SER001',1)])
        c.commit(); c.close()
        with self.assertRaises(ValueError): stock.count(self.stock, request(), self.pid, 1, 2, 'Counted', lot_label='SER001')
        stock.count(self.stock, request(), self.pid, 1, 0, 'Counted', lot_id=stock.lots(self.stock,self.pid)[0]['id'])
        self.assertEqual(self.scalar('SELECT quantity FROM products WHERE id=?',(self.pid,)), 0)

    def test_import_atomic_and_formula_export(self):
        text = f'product_id,expected_quantity,counted_quantity,reason\n{self.pid},10,8,Counted\n999999,1,0,Counted\n'
        with self.assertRaises(ValueError): stock.import_counts(self.stock, request(), text)
        self.assertEqual(self.scalar('SELECT quantity FROM products WHERE id=?',(self.pid,)), 10)
        c = db.get_connection(); c.execute("UPDATE products SET name='=1+1' WHERE id=?",(self.pid,)); c.commit(); c.close()
        self.assertIn("'=1+1", stock.export_csv(self.stock))
        with self.assertRaises(ValueError): stock.import_counts(self.stock, request(), text.replace('999999',str(self.pid)))
        stock.import_counts(self.stock, request(), f'product_id,expected_quantity,counted_quantity,reason\n{self.pid},10,8,Counted\n')
        self.assertEqual(self.scalar('SELECT quantity FROM products WHERE id=?',(self.pid,)), 8)

    def test_role_change_revokes_old_session_even_when_restored(self):
        accounts.change_role(self.admin, self.sid, 'user')
        with self.assertRaises(PermissionError): stock.catalogue(self.stock)
        accounts.change_role(self.admin, self.sid, 'stock_manager')
        with self.assertRaises(PermissionError): stock.count(self.stock, request(), self.pid, 10, 9, 'Counted')
        fresh = auth.issue(db.validate_user('synthetic_stock','Synthetic123!'))
        self.assertEqual(len(stock.catalogue(fresh)),1)

    def test_password_change_revokes(self):
        self.assertTrue(db.change_password_with_verification('synthetic_stock','Synthetic123!','Synthetic456!'))
        with self.assertRaises(PermissionError): stock.catalogue(self.stock)
        self.assertIsNotNone(db.validate_user('synthetic_stock','Synthetic456!'))

    def test_admin_and_cashier_preserved(self):
        self.assertEqual(len(stock.catalogue(self.admin)), 1)
        auth.bind_desktop(self.admin)
        self.assertTrue(db.get_all_products())
        auth.bind_desktop(self.cashier)
        self.assertTrue(db.get_all_products())  # existing service behavior; UI gates billing-only
        self.assertEqual(db.validate_user('synthetic_cashier','Synthetic123!')['role'], 'user')
        with self.assertRaises(PermissionError): accounts.change_role(self.cashier,self.sid,'admin')

    def test_shop_api_denies_stock_role(self):
        from fastapi.testclient import TestClient
        from shop_api import create_shop_app
        with TestClient(create_shop_app(db)) as client:
            r = client.post('/session', json={'username':'synthetic_stock','password':'Synthetic123!'})
            self.assertEqual(r.status_code, 401)
            response = client.post('/session', json={'username':'synthetic_admin','password':'Synthetic123!'})
            self.assertEqual(response.status_code, 200)
            token = response.json()['access_token']
            accounts.change_role(self.admin, self.uid, 'stock_manager')
            second = client.post('/session', json={'username':'synthetic_cashier','password':'Synthetic123!'})
            self.assertEqual(second.status_code, 401)
            self.assertEqual(client.get('/products', headers={'Authorization':'Bearer '+token}).status_code, 200)

    def test_revoked_desktop_session_cannot_use_legacy_entrypoints(self):
        auth.bind_desktop(self.cashier)
        accounts.change_role(self.admin, self.uid, 'stock_manager')
        with self.assertRaises(PermissionError): db.get_all_products()
        with self.assertRaises(PermissionError): db.create_bill('Synthetic', [])

    def test_forged_and_logged_out_handles_are_denied(self):
        self.assertNotIn('password_hash', self.stock)
        forged = dict(self.stock, role='admin')
        with self.assertRaises(PermissionError): accounts.change_role(forged, self.uid, 'admin')
        auth.end(self.stock)
        with self.assertRaises(PermissionError): stock.catalogue(self.stock)

    def test_transaction_rechecks_revoked_desktop_identity(self):
        auth.bind_desktop(self.cashier)
        accounts.change_role(self.admin, self.uid, 'stock_manager')
        c = db.get_connection()
        try:
            c.execute('BEGIN IMMEDIATE')
            with self.assertRaises(PermissionError): auth.check_legacy_transaction(c)
        finally: c.rollback(); c.close()

    def test_direct_business_services_deny_stock_session(self):
        import operations, sales_orders, owner_business
        auth.bind_desktop(self.stock)
        for fn in (lambda: operations.rows('SELECT selling_price FROM products'),
                   lambda: operations.transfer(self.pid, 'A', 'B', 1, 'synthetic_stock'),
                   sales_orders.documents, lambda: owner_business.snapshot(db)):
            with self.assertRaises(PermissionError): fn()

    def test_admin_business_service_remains_available(self):
        import operations, sales_orders
        auth.bind_desktop(self.admin)
        self.assertEqual(operations.rows('SELECT selling_price FROM products')[0]['selling_price'], 10)
        self.assertEqual(sales_orders.documents(), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
