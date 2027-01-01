"""M2 actual DDL migration / purchase-specific constraints on synthetic in-memory SQLite.
These are not Android runtime tests or accounting/GST certification.
"""
import pathlib
import re
import sqlite3
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "android/app/src/main/java/com/kanakkupillai/mobile/ShopStore.java").read_text(encoding="utf-8")
def ddl(section):
    return re.findall(r'd\.execSQL\("([^"\\]*(?:\\.[^"\\]*)*)"\);', section)
BASE = ddl(SOURCE.split("private static void createV2", 1)[0])
V2 = ddl(SOURCE.split("private static void createV2", 1)[1].split("private static void createV3", 1)[0])

class PurchaseSchemaTest(unittest.TestCase):
    def setUp(self):
        self.d=sqlite3.connect(":memory:", isolation_level=None)
        self.d.execute("PRAGMA foreign_keys=ON")
        self.assertEqual(len(BASE),9)
        self.assertEqual(len(V2),15)
        for sql in BASE: self.d.execute(sql)
        self.d.execute("INSERT INTO users VALUES(1,'admin',x'01',x'02',600000,'ADMIN')")
        self.d.execute("INSERT INTO users VALUES(2,'stock',x'03',x'04',600000,'STOCK_MANAGER')")
        self.d.execute("INSERT INTO products VALUES(1,'TST','Synthetic','Demo',4,1,100)")
        self.d.execute("INSERT INTO sales VALUES(1,1,'old-request','old',1,100)")
        self.d.execute("INSERT INTO movements VALUES(1,1,1,4,0,4,'Opening stock',1)")
        self.d.execute("BEGIN")
        try:
            for sql in V2:self.d.execute(sql)
            self.d.execute("COMMIT")
        except Exception:
            self.d.execute("ROLLBACK")
            raise
        self.d.execute("INSERT INTO suppliers(code,name) VALUES('SUP','Synthetic Supplier')")

    def tearDown(self):self.d.close()

    def insert_purchase(self, **overrides):
        data=dict(actor=1,supplier_id=1,product_id=1,supplier_code='SUP',supplier_name='Synthetic Supplier',
            sku='TST',product_name='Synthetic',invoice_ref='INV-1',request='request-1',request_payload='payload',
            quantity=3,free_qty=1,unit_paise=109,before_qty=4,after_qty=8,total_paise=327,payment_mode='CASH',
            tax_paise=0,discount_paise=0,created=1)
        data.update(overrides)
        sql=f"INSERT INTO purchases({','.join(data)}) VALUES({','.join('?' for _ in data)})"
        return self.d.execute(sql,tuple(data.values())).lastrowid

    def post(self, wrong_journal=False):
        self.d.execute("BEGIN")
        try:
            purchase=self.insert_purchase()
            updated=self.d.execute("UPDATE products SET quantity=8 WHERE id=1 AND quantity=4").rowcount
            self.assertEqual(updated,1)
            self.d.execute("INSERT INTO purchase_cash_journal VALUES(?,?,?,?)",(purchase,328 if wrong_journal else 327,328 if wrong_journal else 327,1))
            self.d.execute("INSERT INTO movements(actor,product,delta,before_qty,after_qty,reason,created,purchase_id) VALUES(1,1,4,4,8,'Purchase',1,?)",(purchase,))
            self.d.execute("INSERT INTO audit(actor,action,object_id,created) VALUES(1,'CREATE_PURCHASE',?,1)",(purchase,))
            self.d.execute("COMMIT")
            return purchase
        except Exception:
            self.d.execute("ROLLBACK")
            raise

    def test_v1_preserved(self):
        self.assertEqual(self.d.execute("SELECT username,active FROM users ORDER BY id").fetchall(),[('admin',1),('stock',1)])
        self.assertEqual(self.d.execute("SELECT quantity FROM products").fetchone(),(4,))
        self.assertEqual(self.d.execute("SELECT total_paise FROM sales").fetchone(),(100,))
        self.assertEqual(self.d.execute("SELECT purchase_id FROM movements").fetchone(),(None,))

    def test_fk_supplier_and_product(self):
        for fields in (dict(supplier_id=99),dict(product_id=99)):
            with self.assertRaises(sqlite3.IntegrityError): self.insert_purchase(**fields)

    def test_duplicate_replay_and_invoice(self):
        self.insert_purchase()
        with self.assertRaises(sqlite3.IntegrityError):self.insert_purchase(invoice_ref="OTHER")
        with self.assertRaises(sqlite3.IntegrityError):self.insert_purchase(request="other")

    def test_unsupported_finance(self):
        for fields in (dict(tax_paise=1),dict(discount_paise=1),dict(payment_mode='CREDIT'),dict(unit_paise=0)):
            with self.assertRaises(sqlite3.IntegrityError): self.insert_purchase(**fields)

    def test_snapshot_constraints(self):
        for fields in (dict(total_paise=328),dict(after_qty=9),dict(quantity=0),dict(free_qty=-1)):
            with self.assertRaises(sqlite3.IntegrityError): self.insert_purchase(**fields)

    def test_post_balanced_purchase(self):
        p=self.post()
        self.assertEqual(self.d.execute("SELECT quantity FROM products").fetchone(),(8,))
        self.assertEqual(self.d.execute("SELECT debit_inventory_paise,credit_cash_paise FROM purchase_cash_journal").fetchone(),(327,327))
        self.assertEqual(self.d.execute("SELECT delta,before_qty,after_qty FROM movements WHERE purchase_id=?",(p,)).fetchone(),(4,4,8))
        self.assertEqual(self.d.execute("SELECT count(*) FROM audit WHERE action='CREATE_PURCHASE' AND object_id=?",(p,)).fetchone(),(1,))

    def test_atomic_failure(self):
        with self.assertRaises(sqlite3.IntegrityError):self.post(wrong_journal=True)
        self.assertEqual(self.d.execute("SELECT quantity FROM products").fetchone(),(4,))
        for table in ("purchases","purchase_cash_journal","audit"):
            self.assertEqual(self.d.execute("SELECT count(*) FROM "+table).fetchone(),(0,))
        self.assertEqual(self.d.execute("SELECT count(*) FROM movements").fetchone(),(1,))

    def test_movement_match(self):
        p=self.insert_purchase()
        with self.assertRaises(sqlite3.IntegrityError):
            self.d.execute("INSERT INTO movements(actor,product,delta,before_qty,after_qty,reason,created,purchase_id) VALUES(1,1,3,4,7,'Purchase',1,?)",(p,))

    def test_immutable_evidence(self):
        p=self.post()
        for sql in ("UPDATE purchases SET sku='changed' WHERE id=?", "DELETE FROM purchases WHERE id=?",
                    "UPDATE purchase_cash_journal SET created=2 WHERE purchase_id=?", "DELETE FROM purchase_cash_journal WHERE purchase_id=?",
                    "UPDATE movements SET reason='changed' WHERE purchase_id=?", "DELETE FROM movements WHERE purchase_id=?"):
            with self.assertRaises(sqlite3.IntegrityError):self.d.execute(sql,(p,))

    def test_active_flag(self):
        self.d.execute("UPDATE users SET active=0 WHERE id=2")
        self.assertEqual(self.d.execute("SELECT count(*) FROM users WHERE username='stock' AND active=1").fetchone(),(0,))
        with self.assertRaises(sqlite3.IntegrityError):self.d.execute("UPDATE users SET active=2 WHERE id=2")

if __name__=="__main__":unittest.main(verbosity=2)
