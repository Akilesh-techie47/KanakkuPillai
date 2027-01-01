"""Exercise the actual new Android schema DDL using temporary in-memory SQLite.
Not an Android service/runtime test. Never opens a shop database.
"""
import pathlib
import re
import sqlite3
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "android/app/src/main/java/com/kanakkupillai/mobile/ShopStore.java"
DDL = re.findall(r'd\.execSQL\("([^"\\]*(?:\\.[^"\\]*)*)"\);', SOURCE.read_text(encoding="utf-8").split("private static void createV2", 1)[0])

class SchemaTest(unittest.TestCase):
    def setUp(self):
        self.d = sqlite3.connect(":memory:", isolation_level=None)
        self.d.execute("PRAGMA foreign_keys=ON")
        self.assertEqual(len(DDL), 9)
        for sql in DDL:
            self.d.execute(sql)
        self.d.execute("INSERT INTO users VALUES(1,'synthetic',x'01',x'02',600000,'ADMIN')")
        self.d.execute("INSERT INTO products VALUES(1,'TST','Synthetic','Demo',3,1,100)")

    def tearDown(self):
        self.d.close()

    def test_no_negative_stock(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.d.execute("UPDATE products SET quantity=-1 WHERE id=1")

    def test_duplicate_sku(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.d.execute("INSERT INTO products VALUES(2,'TST','Dup','Demo',1,1,100)")

    def test_invalid_role(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.d.execute("INSERT INTO users VALUES(2,'other',x'01',x'02',600000,'SUPER')")

    def test_sale_request_unique_per_actor(self):
        self.d.execute("INSERT INTO sales VALUES(1,1,'request','1:1;',1,100)")
        with self.assertRaises(sqlite3.IntegrityError):
            self.d.execute("INSERT INTO sales VALUES(2,1,'request','1:1;',1,100)")

    def test_line_foreign_keys(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.d.execute("INSERT INTO sale_items VALUES(99,1,'TST','Synthetic',1,100)")

    def test_atomic_rollback_at_constraint_failure(self):
        self.d.execute("BEGIN")
        self.d.execute("INSERT INTO sales VALUES(1,1,'r','1:1;',1,100)")
        self.d.execute("UPDATE products SET quantity=2 WHERE id=1")
        with self.assertRaises(sqlite3.IntegrityError):
            self.d.execute("INSERT INTO sale_items VALUES(1,1,'TST','Synthetic',0,100)")
        self.d.execute("ROLLBACK")
        self.assertEqual(self.d.execute("SELECT quantity FROM products WHERE id=1").fetchone(), (3,))
        self.assertEqual(self.d.execute("SELECT count(*) FROM sales").fetchone(), (0,))

    def test_nonnegative_prices(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.d.execute("UPDATE products SET sell_paise=-1 WHERE id=1")

if __name__ == "__main__":
    unittest.main(verbosity=2)
