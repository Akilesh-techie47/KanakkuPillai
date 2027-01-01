"""M4 synthetic actual DDL migration and bounded valuation linkage/rollback tests.
Does not execute Android service or certify financial reporting.
"""
import pathlib,re,sqlite3,unittest
SOURCE=(pathlib.Path(__file__).resolve().parents[1]/"android/app/src/main/java/com/kanakkupillai/mobile/ShopStore.java").read_text(encoding="utf-8")
def ddl(s):return re.findall(r'd\.execSQL\("([^"\\]*(?:\\.[^"\\]*)*)"\);',s)
s1,s2=SOURCE.split("private static void createV2",1);s2,s3=s2.split("private static void createV3",1)
s3,s4=s3.split("private static void createV4",1);s4=s4.split("@Override public void onUpgrade",1)[0]
BASE=ddl(s1);V2=ddl(s2);V3=ddl(s3);V4=ddl(s4)
class ValuationSchemaTest(unittest.TestCase):
    def setUp(self):
        self.d=sqlite3.connect(":memory:",isolation_level=None);self.d.execute("PRAGMA foreign_keys=ON")
        self.assertEqual(len(V4),11)
        for sql in BASE+V2+V3:self.d.execute(sql)
        self.d.execute("INSERT INTO users(id,username,salt,hash,iterations,role) VALUES(1,'admin',x'01',x'02',600000,'ADMIN')")
        self.d.execute("INSERT INTO products(id,sku,name,category,quantity,threshold,sell_paise) VALUES(1,'SKU','Synthetic','Demo',3,0,11800)")
        self.d.execute("INSERT INTO products(id,sku,name,category,quantity,threshold,sell_paise) VALUES(2,'UNK','Unvalued','Demo',1,0,100)")
        self.d.execute("INSERT INTO sales VALUES(1,1,'legacy','legacy',1,100)")
        self.d.execute("INSERT INTO sale_items VALUES(1,1,'SKU','Synthetic',1,100)")
        self.d.execute("BEGIN")
        try:
            for sql in V4:self.d.execute(sql)
            self.d.execute("COMMIT")
        except BaseException:self.d.execute("ROLLBACK");raise
        self.d.execute("INSERT INTO suppliers(code,name) VALUES('SUP','Synthetic Supplier')")
    def tearDown(self):self.d.close()
    def event(self,kind,source,bq,aq,bv,av,posting,debit,credit,product=1,amount=None):
        delta=av-bv;amount=abs(delta) if amount is None else amount
        row=self.d.execute("INSERT INTO valuation_events(product_id,actor,kind,source_id,reason,before_qty,after_qty,before_value,after_value,qty_delta,value_delta,posting_kind,debit_account,credit_account,amount_paise,created) VALUES(?,1,?,?,'synthetic review',?,?,?,?,?,?,?,?,?,?,1)",(product,kind,source,bq,aq,bv,av,aq-bq,delta,posting,debit,credit,amount))
        if kind!="OPENING":self.d.execute("INSERT INTO flow_valuation VALUES(?,?,?,'VALUED',?)",(kind,source,product,row.lastrowid))
        return row.lastrowid
    def opening(self):
        self.d.execute("INSERT INTO valuation_pool VALUES(1,3,300)")
        self.event("OPENING",1,0,3,0,300,"VALUATION_ENTRY","INVENTORY","OPENING_CLEARING")
    def test_migration_no_backfill(self):
        self.assertEqual(self.d.execute("SELECT COUNT(*) FROM valuation_pool").fetchone(),(0,))
        self.assertEqual(self.d.execute("SELECT COUNT(*) FROM valuation_events").fetchone(),(0,))
        self.assertEqual(self.d.execute("SELECT total_paise FROM sales WHERE id=1").fetchone(),(100,))
    def test_opening_and_one_per_product(self):
        self.opening()
        with self.assertRaises(sqlite3.IntegrityError):self.event("OPENING",2,0,3,0,301,"VALUATION_ENTRY","INVENTORY","OPENING_CLEARING")
        with self.assertRaises(sqlite3.IntegrityError):self.d.execute("DELETE FROM valuation_pool WHERE product_id=1")
    def test_paid_free_purchase_link(self):
        self.opening()
        self.d.execute("BEGIN")
        self.d.execute("INSERT INTO purchases(actor,supplier_id,product_id,supplier_code,supplier_name,sku,product_name,invoice_ref,request,request_payload,quantity,free_qty,unit_paise,before_qty,after_qty,total_paise,payment_mode,tax_paise,discount_paise,created) VALUES(1,1,1,'SUP','Supplier','SKU','Synthetic','I1','p1','payload',2,1,101,3,6,202,'CASH',0,0,1)")
        self.d.execute("INSERT INTO purchase_cash_journal VALUES(1,202,202,1)")
        self.d.execute("UPDATE products SET quantity=6 WHERE id=1")
        self.d.execute("UPDATE valuation_pool SET quantity=6,value_paise=502 WHERE product_id=1")
        self.event("PURCHASE",1,3,6,300,502,"LINKED_PURCHASE","INVENTORY","CASH")
        self.d.execute("COMMIT")
        self.assertEqual(self.d.execute("SELECT quantity,value_paise FROM valuation_pool").fetchone(),(6,502))
        self.assertEqual(self.d.execute("SELECT posting_kind,amount_paise FROM valuation_events WHERE kind='PURCHASE'").fetchone(),("LINKED_PURCHASE",202))
    def test_cost_posting_checks(self):
        self.opening()
        with self.assertRaises(sqlite3.IntegrityError):self.event("SALE",2,3,2,300,200,"VALUATION_ENTRY","CASH","INVENTORY")
        with self.assertRaises(sqlite3.IntegrityError):self.event("SALE",2,3,2,300,200,"VALUATION_ENTRY","COGS","INVENTORY",amount=99)
        with self.assertRaises(sqlite3.IntegrityError):self.event("RETURN",2,3,4,300,250,"VALUATION_ENTRY","INVENTORY","COGS")
    def test_reconciled_chain_and_original_return(self):
        self.opening()
        self.event("PURCHASE",1,3,6,300,502,"LINKED_PURCHASE","INVENTORY","CASH")
        self.event("SALE",2,6,4,502,335,"VALUATION_ENTRY","COGS","INVENTORY")
        self.event("RETURN",1,4,5,335,419,"VALUATION_ENTRY","INVENTORY","COGS")
        self.event("RETURN",2,5,6,419,502,"VALUATION_ENTRY","INVENTORY","COGS")
        self.d.execute("UPDATE valuation_pool SET quantity=6,value_paise=502 WHERE product_id=1")
        self.assertEqual(self.d.execute("SELECT SUM(value_delta) FROM valuation_events").fetchone(),(502,))
        self.assertEqual(self.d.execute("SELECT SUM(amount_paise) FROM valuation_events WHERE kind='RETURN'").fetchone(),(167,))
    def test_atomic_rollback_on_bad_posting(self):
        self.opening()
        self.d.execute("BEGIN")
        self.d.execute("UPDATE products SET quantity=2 WHERE id=1")
        self.d.execute("UPDATE valuation_pool SET quantity=2,value_paise=200 WHERE product_id=1")
        with self.assertRaises(sqlite3.IntegrityError):self.event("SALE",2,3,2,300,200,"VALUATION_ENTRY","COGS","INVENTORY",amount=99)
        self.d.execute("ROLLBACK")
        self.assertEqual(self.d.execute("SELECT quantity FROM products WHERE id=1").fetchone(),(3,))
        self.assertEqual(self.d.execute("SELECT quantity,value_paise FROM valuation_pool").fetchone(),(3,300))
        self.assertEqual(self.d.execute("SELECT COUNT(*) FROM flow_valuation").fetchone(),(0,))
    def test_immutable_flow_and_no_fake_link(self):
        self.opening();eid=self.event("SALE",2,3,2,300,200,"VALUATION_ENTRY","COGS","INVENTORY")
        with self.assertRaises(sqlite3.IntegrityError):self.d.execute("UPDATE valuation_events SET reason='changed' WHERE id=?",(eid,))
        with self.assertRaises(sqlite3.IntegrityError):self.d.execute("DELETE FROM flow_valuation WHERE event_id=?",(eid,))
        with self.assertRaises(sqlite3.IntegrityError):self.d.execute("INSERT INTO flow_valuation VALUES('RETURN',5,1,'VALUED',?)",(eid,))
    def test_unvalued_has_no_monetary_event(self):
        self.d.execute("INSERT INTO flow_valuation(kind,source_id,product_id,status) VALUES('SALE',5,2,'UNVALUED')")
        self.assertEqual(self.d.execute("SELECT event_id FROM flow_valuation").fetchone(),(None,))
        self.assertEqual(self.d.execute("SELECT COUNT(*) FROM valuation_pool WHERE product_id=2").fetchone(),(0,))
        with self.assertRaises(sqlite3.IntegrityError):self.d.execute("INSERT INTO flow_valuation(kind,source_id,product_id,status) VALUES('SALE',6,2,'VALUED')")
    def test_empty_pool_no_phantom_value(self):
        with self.assertRaises(sqlite3.IntegrityError):self.d.execute("INSERT INTO valuation_pool VALUES(2,0,100)")
if __name__=="__main__":unittest.main(verbosity=2)
