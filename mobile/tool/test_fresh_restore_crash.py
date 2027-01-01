"""Disposable on-disk SQLite WAL process-death model using actual app DDL and reconciliation SQL.
No actual Android SQLite runtime or real shop DB."""
import hashlib,hmac,os,pathlib,re,sqlite3,subprocess,sys,tempfile,unittest
from test_backup_schema import db,seed,dump,verified,tables,BASE,V2,V3,V4
root=pathlib.Path(__file__).resolve().parents[1];j=root/'android/app/src/main/java/com/kanakkupillai/mobile'
GUARD=re.findall(r'd\.execSQL\("([^"\n]+)"\);',(j/'AccountGuard.java').read_text().split('private static void throttle',1)[0])
PASS='Synthetic backed-up admin password 2027'
def snapshot():
    source=db();seed(source);salt=bytes(range(16));proof=hashlib.pbkdf2_hmac('sha256',PASS.encode(),salt,600000,32)
    source.execute('UPDATE users SET salt=?,hash=? WHERE id=1',(salt,proof));source.commit()
    data=dump(source);source.close();return data
def empty(path):
    d=sqlite3.connect(path);d.execute('PRAGMA journal_mode=WAL');d.execute('PRAGMA synchronous=FULL');d.execute('PRAGMA foreign_keys=ON')
    for sql in BASE+V2+V3+V4+GUARD:d.execute(sql)
    d.execute('PRAGMA user_version=5');d.commit();d.close()
def blank(d):
    for t in tables:
        n=d.execute('SELECT COUNT(*) FROM '+t).fetchone()[0]
        if n!=(1 if t=='throttle' else 0):raise ValueError('not empty')
    if d.execute('SELECT COUNT(*) FROM account_guard').fetchone()!=(0,):raise ValueError('not empty')
    if d.execute('SELECT COUNT(*) FROM recovery_throttle').fetchone()!=(1,):raise ValueError('security')
def crash_at(phase,check):
    if phase==check:os._exit(71)
def restore_worker(path,phase):
    d=sqlite3.connect(path);d.execute('PRAGMA foreign_keys=ON');d.execute('PRAGMA synchronous=FULL')
    data=snapshot()
    crash_at(phase,'before_begin')
    try:
        d.execute('BEGIN IMMEDIATE');blank(d)
        # Model verifies the actual fixture credential hash rather than assuming a result.
        owner=data['users'][0]
        candidate='incorrect synthetic password' if phase=='bad_password' else PASS
        if not hmac.compare_digest(hashlib.pbkdf2_hmac('sha256',candidate.encode(),owner[2],owner[4],32),owner[3]):
            d.execute('UPDATE throttle SET failures=failures+1 WHERE id=1');d.commit();return 3
        crash_at(phase,'after_auth')
        if phase=='mismatch':
            data['users']=[]
        d.execute('DELETE FROM throttle')
        for t in tables:
            for row in data[t]:d.execute('INSERT INTO '+t+' VALUES('+','.join('?' for _ in row)+')',row)
            crash_at(phase,t)
        verified(d)
        if dump(d)!=data:raise ValueError('reconciliation')
        if d.execute('SELECT COUNT(*) FROM account_guard WHERE epoch=1 AND proof IS NULL').fetchone()!=d.execute('SELECT COUNT(*) FROM users').fetchone():raise ValueError('epoch')
        d.execute('UPDATE throttle SET failures=0,locked_until=0 WHERE id=1')
        d.execute('UPDATE recovery_throttle SET failures=0,locked_until=0 WHERE id=1')
        d.execute("INSERT INTO audit(actor,action,object_id,created) VALUES(1,'RESTORE_NEW_SHOP',1,7)")
        crash_at(phase,'after_audit');crash_at(phase,'before_commit')
        d.commit()
        crash_at(phase,'after_commit')
        return 0
    except (sqlite3.Error,ValueError):
        d.rollback();return 4
    finally:d.close()
class FreshRestoreCrash(unittest.TestCase):
    def reopened(self,path):
        d=sqlite3.connect(path);d.execute('PRAGMA foreign_keys=ON')
        self.assertEqual(d.execute('PRAGMA integrity_check').fetchall(),[('ok',)])
        self.assertFalse(d.execute('PRAGMA foreign_key_check').fetchall());return d
    def run_phase(self,path,phase):
        return subprocess.run([sys.executable,'-B',__file__,'--worker',str(path),phase],timeout=40).returncode
    def assert_imported(self,d):
        data=snapshot();actual=dump(d)
        self.assertEqual(actual['audit'][:-1],data['audit'])
        self.assertEqual(actual['audit'][-1][2],'RESTORE_NEW_SHOP')
        for t in tables:
            if t not in ('audit','throttle'):self.assertEqual(actual[t],data[t],t)
        self.assertEqual(d.execute('SELECT actor,epoch,proof,proof_salt,issued,expires FROM account_guard').fetchall(),[(1,1,None,None,None,None)])
        self.assertEqual(d.execute('SELECT failures,locked_until FROM throttle').fetchone(),(0,0))
        self.assertEqual(d.execute('SELECT failures,locked_until FROM recovery_throttle').fetchone(),(0,0))
        verified(d)
    def test_power_loss_before_commit_reopens_blank(self):
        for phase in ('before_begin','after_auth','shop','users','products','sale_returns','valuation_events','audit','after_audit','before_commit'):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as td:
                path=pathlib.Path(td)/'synthetic.db';empty(path)
                self.assertEqual(self.run_phase(path,phase),71)
                d=self.reopened(path)
                try:blank(d);self.assertEqual(d.execute('SELECT failures FROM throttle').fetchone(),(0,))
                finally:d.close()
    def test_after_commit_abrupt_exit_reopens_complete(self):
        with tempfile.TemporaryDirectory() as td:
            path=pathlib.Path(td)/'synthetic.db';empty(path)
            self.assertEqual(self.run_phase(path,'after_commit'),71)
            d=self.reopened(path)
            try:self.assert_imported(d)
            finally:d.close()
    def test_success_and_configured_overwrite_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path=pathlib.Path(td)/'synthetic.db';empty(path)
            self.assertEqual(self.run_phase(path,'success'),0)
            d=self.reopened(path)
            try:self.assert_imported(d);before=dump(d)
            finally:d.close()
            self.assertEqual(self.run_phase(path,'success'),4)
            d=self.reopened(path)
            try:self.assertEqual(dump(d),before)
            finally:d.close()
    def test_concurrent_restore_attempts_only_one_commits(self):
        with tempfile.TemporaryDirectory() as td:
            path=pathlib.Path(td)/'synthetic.db';empty(path)
            cmd=[sys.executable,'-B',__file__,'--worker',str(path),'success']
            children=[subprocess.Popen(cmd),subprocess.Popen(cmd)]
            self.assertEqual(sorted(p.wait(timeout=40) for p in children),[0,4])
            d=self.reopened(path)
            try:self.assert_imported(d)
            finally:d.close()
    def test_wrong_password_preserves_empty_business_and_local_throttle(self):
        with tempfile.TemporaryDirectory() as td:
            path=pathlib.Path(td)/'synthetic.db';empty(path)
            self.assertEqual(self.run_phase(path,'bad_password'),3)
            d=self.reopened(path)
            try:blank(d);self.assertEqual(d.execute('SELECT failures FROM throttle').fetchone(),(1,))
            finally:d.close()
    def test_mismatch_transaction_rolls_back(self):
        with tempfile.TemporaryDirectory() as td:
            path=pathlib.Path(td)/'synthetic.db';empty(path)
            self.assertEqual(self.run_phase(path,'mismatch'),4)
            d=self.reopened(path)
            try:blank(d)
            finally:d.close()
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--worker':sys.exit(restore_worker(sys.argv[2],sys.argv[3]))
    unittest.main(verbosity=2)
