"""M3 schema and transaction constraints on synthetic in-memory SQLite.
Not device/service or statutory GST acceptance.
"""
import pathlib,re,sqlite3,unittest
SOURCE=(pathlib.Path(__file__).resolve().parents[1]/"android/app/src/main/java/com/kanakkupillai/mobile/ShopStore.java").read_text(encoding="utf-8")
def ddl(s):return re.findall(r'd\.execSQL\("([^"\\]*(?:\\.[^"\\]*)*)"\);',s)
BASE=ddl(SOURCE.split("private static void createV2",1)[0])
V2=ddl(SOURCE.split("private static void createV2",1)[1].split("private static void createV3",1)[0])
V3=ddl(SOURCE.split("private static void createV3",1)[1].split("private static void createV4",1)[0])

class SaleSchemaTest(unittest.TestCase):
    def setUp(self):
        self.d=sqlite3.connect(":memory:",isolation_level=None);self.d.execute("PRAGMA foreign_keys=ON")
        self.assertEqual(len(BASE),9);self.assertEqual(len(V2),15);self.assertGreaterEqual(len(V3),35)
        for sql in BASE+V2:self.d.execute(sql)
        self.d.execute("INSERT INTO users(id,username,salt,hash,iterations,role) VALUES(1,'admin',x'01',x'02',600000,'ADMIN')")
        self.d.execute("INSERT INTO products(id,sku,name,category,quantity,threshold,sell_paise) VALUES(1,'SKU','Synthetic','Demo',4,0,11800)")
        self.d.execute("INSERT INTO sales VALUES(1,1,'legacy','legacy',1,100)")
        self.d.execute("INSERT INTO sale_items VALUES(1,1,'SKU','Synthetic',1,100)")
        self.d.execute("BEGIN")
        try:
            for sql in V3:self.d.execute(sql)
            self.d.execute("COMMIT")
        except BaseException:
            self.d.execute("ROLLBACK");raise
        self.d.execute("UPDATE products SET tax_mode='INCLUSIVE',tax_rate_bp=1800 WHERE id=1")
    def tearDown(self):self.d.close()
    def post(self,wrong_journal=False):
        self.d.execute("BEGIN")
        try:
            self.d.execute("INSERT INTO sales VALUES(2,1,'m3','payload',2,15930)")
            self.d.execute("INSERT INTO sale_financials VALUES(2,3,'CASH','FIXED',1770,17700,1770,15930,13500,2430,15930,'UNVALUED','quote')")
            self.d.execute("INSERT INTO sale_items VALUES(2,1,'SKU','Synthetic',3,5900)")
            self.d.execute("UPDATE products SET quantity=1 WHERE id=1 AND quantity=4")
            self.d.execute("INSERT INTO sale_line_financials VALUES(2,1,3,5900,'INCLUSIVE',1800,17700,1770,15930,13500,2430,15930,4,1)")
            self.d.execute("INSERT INTO movements(actor,product,delta,before_qty,after_qty,reason,created,sale_ref) VALUES(1,1,-3,4,1,'Sale',2,2)")
            self.d.execute("INSERT INTO sale_cash_journal VALUES(2,15930,13501,2429,2)" if wrong_journal else "INSERT INTO sale_cash_journal VALUES(2,15930,13500,2430,2)")
            self.d.execute("INSERT INTO audit(actor,action,object_id,created) VALUES(1,'CREATE_SALE_V3',2,2)")
            self.d.execute("COMMIT")
        except BaseException:self.d.execute("ROLLBACK");raise
    def post_return(self,request='ret',qty=1,previous=0,before=1,after=2,gross=5900,discount=590,net=5310,taxable=4500,tax=810,total=5310):
        self.d.execute("BEGIN")
        try:
            cur=self.d.execute("INSERT INTO sale_returns(actor,original_sale,product_id,request,request_payload,reason,previous_qty,qty,before_qty,after_qty,gross_paise,discount_paise,net_price_paise,taxable_paise,tax_paise,total_paise,created) VALUES(1,2,1,?,'payload','synthetic',?,?,?,?,?,?,?,?,?,?,3)",(request,previous,qty,before,after,gross,discount,net,taxable,tax,total))
            id=cur.lastrowid
            self.assertEqual(self.d.execute("UPDATE products SET quantity=? WHERE id=1 AND quantity=?",(after,before)).rowcount,1)
            self.d.execute("INSERT INTO return_cash_journal VALUES(?,?,?,?,3)",(id,total,taxable,tax))
            self.d.execute("INSERT INTO movements(actor,product,delta,before_qty,after_qty,reason,created,return_ref) VALUES(1,1,?,?,?,'Sale return',3,?)",(qty,before,after,id))
            self.d.execute("INSERT INTO audit(actor,action,object_id,created) VALUES(1,'CREATE_RETURN_V3',?,3)",(id,))
            self.d.execute("COMMIT");return id
        except BaseException:self.d.execute("ROLLBACK");raise
    def test_migration_legacy_unchanged_no_backfill(self):
        self.assertEqual(self.d.execute("SELECT total_paise FROM sales WHERE id=1").fetchone(),(100,))
        self.assertEqual(self.d.execute("SELECT qty,unit_paise FROM sale_items WHERE sale=1").fetchone(),(1,100))
        self.assertEqual(self.d.execute("SELECT COUNT(*) FROM sale_financials").fetchone(),(0,))
        self.assertEqual(self.d.execute("SELECT COUNT(*) FROM sale_cash_journal").fetchone(),(0,))
    def test_tax_mode_constraint(self):
        with self.assertRaises(sqlite3.IntegrityError):self.d.execute("UPDATE products SET tax_mode='NONE' WHERE id=1")
    def test_sale_reconciles(self):
        self.post()
        self.assertEqual(self.d.execute("SELECT quantity FROM products").fetchone(),(1,))
        self.assertEqual(self.d.execute("SELECT cash_debit_paise,revenue_credit_paise,tax_credit_paise FROM sale_cash_journal").fetchone(),(15930,13500,2430))
    def test_sale_atomic_failure(self):
        with self.assertRaises(sqlite3.IntegrityError):self.post(wrong_journal=True)
        self.assertEqual(self.d.execute("SELECT quantity FROM products").fetchone(),(4,))
        self.assertEqual(self.d.execute("SELECT COUNT(*) FROM sales").fetchone(),(1,))
        self.assertEqual(self.d.execute("SELECT COUNT(*) FROM sale_financials").fetchone(),(0,))
    def test_duplicate_sale_request(self):
        self.post()
        with self.assertRaises(sqlite3.IntegrityError):self.d.execute("INSERT INTO sales VALUES(3,1,'m3','new',3,100)")
    def test_snapshot_immutable(self):
        self.post()
        for sql in ("UPDATE sale_financials SET cost_status='POSTED' WHERE sale_id=2","UPDATE sale_items SET qty=1 WHERE sale=2","DELETE FROM sale_line_financials WHERE sale_id=2","DELETE FROM sale_cash_journal WHERE sale_id=2","UPDATE movements SET delta=1 WHERE sale_ref=2"):
            with self.assertRaises(sqlite3.IntegrityError):self.d.execute(sql)
    def test_return_cumulative_and_immutable(self):
        self.post();r=self.post_return();self.post_return(request='ret2',previous=1,before=2,after=3);self.post_return(request='ret3',previous=2,before=3,after=4)
        self.assertEqual(self.d.execute("SELECT SUM(qty),SUM(discount_paise),SUM(tax_paise),SUM(total_paise) FROM sale_returns").fetchone(),(3,1770,2430,15930))
        self.assertEqual(self.d.execute("SELECT quantity FROM products").fetchone(),(4,))
        with self.assertRaises(sqlite3.IntegrityError):self.post_return(request='ret4',previous=3,before=4,after=5)
        with self.assertRaises(sqlite3.IntegrityError):self.d.execute("UPDATE sale_returns SET reason='changed' WHERE id=?",(r,))
    def test_return_duplicate_and_stale(self):
        self.post();self.post_return()
        with self.assertRaises(sqlite3.IntegrityError):self.post_return(previous=1,before=2,after=3)
        with self.assertRaises(sqlite3.IntegrityError):self.post_return(request='new',previous=0,before=2,after=3)
        self.assertEqual(self.d.execute("SELECT quantity FROM products").fetchone(),(2,))
    def test_return_legacy_blocked(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.d.execute("INSERT INTO sale_returns(actor,original_sale,product_id,request,request_payload,reason,previous_qty,qty,before_qty,after_qty,gross_paise,discount_paise,net_price_paise,taxable_paise,tax_paise,total_paise,created) VALUES(1,1,1,'legacy','x','reason',0,1,4,5,100,0,100,100,0,100,1)")
if __name__=="__main__":unittest.main(verbosity=2)
