"""M6 SQLite model round-trip: executes actual v4 DDL and native validation SQL.
Not an Android instrumentation or Java SQLite execution test."""
import pathlib,re,sqlite3,unittest
from test_valuation_schema import BASE,V2,V3,V4
source=pathlib.Path(__file__).resolve().parents[1]/'android/app/src/main/java/com/kanakkupillai/mobile'
code=(source/'BackupRows.java').read_text()
tables=re.findall(r'"([a-z_]+)"',code.split('TABLES={')[1].split('};')[0])
bad=re.findall(r'"(SELECT COUNT\(\*\) FROM [^"]+)"',code.split('String[] bad={')[1].split('};')[0])
def db():
    d=sqlite3.connect(':memory:');d.execute('PRAGMA foreign_keys=ON')
    for sql in BASE+V2+V3+V4:d.execute(sql)
    d.execute('PRAGMA user_version=4');d.commit();return d
def dump(d): return {t:d.execute('SELECT * FROM '+t+' ORDER BY rowid').fetchall() for t in tables}
def schema(d): return d.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' AND name<>'android_metadata' ORDER BY type,name").fetchall()
def verified(d):
    if d.execute('PRAGMA integrity_check').fetchall()!=[('ok',)] or d.execute('PRAGMA foreign_key_check').fetchall():raise ValueError('integrity')
    if any(d.execute(q).fetchone()[0]!=1 for q in ("SELECT COUNT(*) FROM shop","SELECT COUNT(*) FROM throttle","SELECT COUNT(*) FROM users WHERE role='ADMIN' AND active=1")):raise ValueError('singleton')
    for sql in bad:
        if d.execute(sql).fetchone()[0]!=0:raise ValueError('reconciliation')
def restore(d,rows,fail_after=None):
    assert set(rows)==set(tables)
    with d:
        for t in tables:
            if t=='throttle':
                assert d.execute('SELECT count(*) FROM throttle').fetchone()==(1,);d.execute('DELETE FROM throttle')
            else:assert d.execute('SELECT count(*) FROM '+t).fetchone()==(0,)
        for t in tables:
            for row in rows[t]:
                d.execute('INSERT INTO '+t+' VALUES('+','.join('?' for _ in row)+')',row)
            if t==fail_after:raise ValueError('injected interruption')
        verified(d)
        if dump(d)!=rows:raise ValueError('round-trip mismatch')
def seed(d):
    d.execute("INSERT INTO shop VALUES(1,'Synthetic')")
    d.execute("INSERT INTO users(id,username,salt,hash,iterations,role) VALUES(1,'synthetic',?,?,600000,'ADMIN')",(bytes(range(16)),bytes(range(32))))
    d.execute("INSERT INTO products VALUES(1,'SKU','Rice','Demo',15,0,11800,'INCLUSIVE',1800)")
    d.execute("INSERT INTO suppliers VALUES(1,'SUP','Synthetic',1)")
    d.execute("INSERT INTO purchases VALUES(1,1,1,1,'SUP','Synthetic','SKU','Rice','I1','p1','payload',2,1,6000,12,15,12000,'CASH',0,0,5)")
    d.execute("INSERT INTO purchase_cash_journal VALUES(1,12000,12000,5)")
    d.execute("INSERT INTO sales VALUES(1,1,'s1','payload',2,21240)")
    d.execute("INSERT INTO sale_items VALUES(1,1,'SKU','Rice',2,11800)")
    d.execute("INSERT INTO sale_financials VALUES(1,3,'CASH','FIXED',2360,23600,2360,21240,18000,3240,21240,'UNVALUED','quote')")
    d.execute("INSERT INTO sale_line_financials VALUES(1,1,2,11800,'INCLUSIVE',1800,23600,2360,21240,18000,3240,21240,12,10)")
    d.execute("INSERT INTO sale_cash_journal VALUES(1,21240,18000,3240,2)")
    d.execute("INSERT INTO sale_returns VALUES(1,1,1,1,'r1','payload','Synthetic',0,1,10,11,11800,1180,10620,9000,1620,10620,3)")
    d.execute("INSERT INTO return_cash_journal VALUES(1,10620,9000,1620,3)")
    for id,delta,before,after,purchase,sale,ret in [(1,12,0,12,None,None,None),(2,-2,12,10,None,1,None),(3,1,10,11,None,None,1),(4,1,11,12,None,None,None),(5,3,12,15,1,None,None)]:
        d.execute("INSERT INTO movements(id,actor,product,delta,before_qty,after_qty,reason,created,purchase_id,sale_ref,return_ref) VALUES(?,1,1,?,?,?,'Synthetic',?,?,?,?)",(id,delta,before,after,id,purchase,sale,ret))
    d.execute("INSERT INTO valuation_pool VALUES(1,15,72000)")
    events=[('OPENING',1,0,12,0,60000,'VALUATION_ENTRY','INVENTORY','OPENING_CLEARING'),('SALE',1,12,10,60000,50000,'VALUATION_ENTRY','COGS','INVENTORY'),('RETURN',1,10,11,50000,55000,'VALUATION_ENTRY','INVENTORY','COGS'),('ADJUSTMENT',4,11,12,55000,60000,'VALUATION_ENTRY','INVENTORY','ADJUSTMENT_CLEARING'),('PURCHASE',1,12,15,60000,72000,'LINKED_PURCHASE','INVENTORY','CASH')]
    for id,(kind,src,bq,aq,bv,av,post,debit,credit) in enumerate(events,1):
        d.execute("INSERT INTO valuation_events VALUES(?,1,1,?,?,'Synthetic',?,?,?,?,?,?,?,?,?,?,?)",(id,kind,src,bq,aq,bv,av,aq-bq,av-bv,post,debit,credit,abs(av-bv),id))
        if kind!='OPENING':d.execute("INSERT INTO flow_valuation VALUES(?,?,1,'VALUED',?)",(kind,src,id))
    d.execute("INSERT INTO audit(actor,action,object_id,created) VALUES(1,'BACKUP_GENERATED',0,6)")
    d.commit()
class TestBackup(unittest.TestCase):
    def setUp(self):self.a=db();seed(self.a);self.b=db();self.rows=dump(self.a)
    def tearDown(self):self.a.close();self.b.close()
    def test_table_coverage(self):
        actual={row[0] for row in self.a.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        self.assertEqual(set(tables),actual);self.assertEqual(len(tables),19)
    def test_golden_roundtrip(self):
        verified(self.a);self.assertEqual(schema(self.a),schema(self.b))
        restore(self.b,self.rows)
        self.assertEqual(self.b.execute('SELECT quantity,value_paise FROM valuation_pool').fetchone(),(15,72000))
        self.assertEqual(self.b.execute('SELECT total_paise FROM sales').fetchone(),(21240,))
        self.assertEqual(self.b.execute('SELECT total_paise FROM sale_returns').fetchone(),(10620,))
        self.assertEqual(self.b.execute('SELECT total_paise FROM purchases').fetchone(),(12000,))
        self.assertEqual(dump(self.a),dump(self.b))
    def test_missing_purchase_journal(self):
        self.rows['purchase_cash_journal']=[];before=dump(self.b)
        with self.assertRaises(ValueError):restore(self.b,self.rows)
        self.assertEqual(dump(self.b),before)
    def test_missing_sale_journal(self):
        self.rows['sale_cash_journal']=[]
        with self.assertRaises(ValueError):restore(self.b,self.rows)
    def test_missing_return_journal(self):
        self.rows['return_cash_journal']=[]
        with self.assertRaises(ValueError):restore(self.b,self.rows)
    def test_missing_movement(self):
        self.rows['movements'].pop(0)
        with self.assertRaises(ValueError):restore(self.b,self.rows)
    def test_wrong_stock(self):
        row=list(self.rows['products'][0]);row[4]=16;self.rows['products'][0]=tuple(row)
        with self.assertRaises(ValueError):restore(self.b,self.rows)
    def test_fk_rejection(self):
        self.rows['suppliers']=[]
        with self.assertRaises(sqlite3.IntegrityError):restore(self.b,self.rows)
    def test_interruption_rollback(self):
        before=dump(self.b)
        with self.assertRaises(ValueError):restore(self.b,self.rows,fail_after='sale_returns')
        self.assertEqual(dump(self.b),before)
        self.assertEqual(dump(self.a),self.rows)
    def test_unrecognized_table_or_schema(self):
        self.rows['unknown']=[];self.b.execute('CREATE TABLE extra(x)')
        self.assertNotEqual(schema(self.a),schema(self.b))
        with self.assertRaises(AssertionError):restore(self.b,self.rows)
    def test_wrong_role_and_integration_boundaries(self):
        store=(source/'ShopStore.java').read_text()
        self.assertIn('if(!Rules.ADMIN.equals(currentRole(d)))throw Rules.denied();',store)
        for method in ('createEncryptedBackup','verifyEncryptedBackup'):
            body=store.split('synchronized '+('byte[]' if method.startswith('create') else 'Map<String,Long>')+' '+method,1)[1]
            self.assertLess(body.index('requireBackupAdmin(d)'),body.index('BackupRows.' if method.startswith('create') else 'BackupEnvelope.open'))
            self.assertNotIn('case "'+method+'"',store)
        self.assertIn('!":memory:".equals(stage.getPath())',code)
if __name__=='__main__':unittest.main(verbosity=2)
