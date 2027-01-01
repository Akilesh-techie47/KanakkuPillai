"""Test-only ASCII DataOutputStream model, actual Java AES-GCM/PBKDF2 envelope, actual schema SQL.
Not Android JNI, app UI or an independent cryptographic certification."""
import hashlib,os,struct,subprocess,unittest
from test_backup_schema import db,seed,restore,dump,schema,tables,verified
J=os.environ['KP_JAVA'];CP=os.environ['KP_JAVA_CLASSES']
def utf(s):
    # Fixture intentionally ASCII only; not a substitute for Android modified UTF-8.
    b=s.encode('ascii');return struct.pack('>H',len(b))+b
def encode(d):
    fingerprint=hashlib.sha256(b''.join(utf(x) for row in schema(d) for x in row)).digest()
    output=bytearray(fingerprint+struct.pack('>i',len(tables)))
    for t in tables:
        c=d.execute('SELECT * FROM '+t+' ORDER BY rowid')
        cols=[x[0] for x in c.description]; rows=c.fetchall()
        output+=utf(t)+struct.pack('>ii',len(cols),len(rows))+b''.join(utf(x) for x in cols)
        for row in rows:
            for x in row:
                if x is None: output+=b'\0'
                elif isinstance(x,int):output+=b'\1'+struct.pack('>q',x)
                elif isinstance(x,str):output+=b'\2'+utf(x)
                elif isinstance(x,bytes):output+=b'\3'+struct.pack('>i',len(x))+x
                else:raise ValueError('Unexpected type')
    return bytes(output)
def decode(data,stage):
    pos=0
    def read(n):
        nonlocal pos
        if n<0 or pos+n>len(data):raise ValueError('truncated')
        b=data[pos:pos+n];pos+=n;return b
    def i():return struct.unpack('>i',read(4))[0]
    def txt():return read(struct.unpack('>H',read(2))[0]).decode('ascii')
    fingerprint=hashlib.sha256(b''.join(utf(x) for row in schema(stage) for x in row)).digest()
    if read(32)!=fingerprint or i()!=len(tables):raise ValueError('schema')
    rows={}
    for t in tables:
        if txt()!=t:raise ValueError('table')
        c=stage.execute('SELECT * FROM '+t+' LIMIT 0');cols=[x[0] for x in c.description]
        if i()!=len(cols):raise ValueError('columns')
        n=i()
        if n<0 or n>20000 or [txt() for _ in cols]!=cols:raise ValueError('rows')
        values=[]
        for _ in range(n):
            row=[]
            for _ in cols:
                typ=read(1)[0]
                if typ==0:row.append(None)
                elif typ==1:row.append(struct.unpack('>q',read(8))[0])
                elif typ==2:row.append(txt())
                elif typ==3:row.append(read(i()))
                else:raise ValueError('type')
            values.append(tuple(row))
        rows[t]=values
    if pos!=len(data):raise ValueError('trailing data')
    return rows
def java(mode,data):
    return subprocess.run([J,'-Xmx128m','-XX:ActiveProcessorCount=2','-cp',CP,
        'com.kanakkupillai.mobile.RestoreRehearsalEnvelopeHarness',mode],
        input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=90)
class Rehearsal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.live=db();seed(cls.live);cls.before=cls.live.serialize()
        cls.payload=encode(cls.live)
        sealed=java('seal',cls.payload);assert sealed.returncode==0
        cls.encrypted=sealed.stdout
    @classmethod
    def tearDownClass(cls):cls.live.close()
    def tearDown(self):self.assertEqual(self.live.serialize(),self.before)
    def test_real_java_encrypt_transfer_decrypt_commit_readback(self):
        self.assertNotIn(b'Synthetic',self.encrypted)
        result=java('open',self.encrypted);self.assertEqual(result.returncode,0);self.assertEqual(result.stdout,self.payload)
        stage=db()
        try:
            rows=decode(result.stdout,stage);restore(stage,rows)
            self.assertFalse(stage.in_transaction)
            stage.execute('BEGIN')
            verified(stage);self.assertEqual(encode(stage),self.payload)
            self.assertEqual(stage.execute('SELECT quantity,value_paise FROM valuation_pool').fetchone(),(15,72000))
            self.assertEqual(stage.execute('SELECT total_paise FROM sales').fetchone(),(21240,))
            self.assertEqual(stage.execute('SELECT total_paise FROM purchases').fetchone(),(12000,))
            self.assertEqual(stage.execute('SELECT total_paise FROM sale_returns').fetchone(),(10620,))
            stage.rollback()
        finally:stage.close()
    def test_wrong_passphrase_rejected(self):
        failed=java('wrong',self.encrypted);self.assertNotEqual(failed.returncode,0);self.assertEqual(failed.stdout,b'')
    def test_tamper_rejected(self):
        tampered=self.encrypted[:-1]+bytes([self.encrypted[-1]^1]);failed=java('open',tampered)
        self.assertNotEqual(failed.returncode,0);self.assertEqual(failed.stdout,b'')
    def test_truncated_rejected(self):
        failed=java('open',self.encrypted[:-1]);self.assertNotEqual(failed.returncode,0);self.assertEqual(failed.stdout,b'')
    def test_schema_mismatch_rejected_before_insert(self):
        stage=db()
        try:
            altered=bytes([self.payload[0]^1])+self.payload[1:]
            before=stage.serialize()
            with self.assertRaises(ValueError):decode(altered,stage)
            self.assertEqual(before,stage.serialize())
        finally:stage.close()
    def test_missing_journal_and_interruption_rollback(self):
        stage=db()
        try:
            before=dump(stage);rows=decode(self.payload,stage);rows['return_cash_journal']=[]
            with self.assertRaises(ValueError):restore(stage,rows)
            self.assertEqual(dump(stage),before)
            with self.assertRaises(ValueError):restore(stage,decode(self.payload,stage),fail_after='sale_returns')
            self.assertEqual(dump(stage),before)
        finally:stage.close()
if __name__=='__main__':unittest.main(verbosity=2)
