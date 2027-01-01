"""Source boundary checks; actual Android runtime still requires physical instrumentation."""
import pathlib,sys,unittest
root=pathlib.Path(sys.argv.pop(1)).resolve() if __name__=='__main__' and len(sys.argv)>1 else pathlib.Path(__file__).resolve().parents[1]
j=root/'android/app/src/main/java/com/kanakkupillai/mobile'
s=(j/'ShopStore.java').read_text();b=(j/'BackupRows.java').read_text();t=(j/'BackupTicket.java').read_text();a=(j/'BackupActivity.java').read_text();m=(j/'MainActivity.java').read_text();ui=(root/'lib/main.dart').read_text()
class FreshRestoreBoundary(unittest.TestCase):
    def test_blank_gate_before_crypto_and_insert(self):
        f=s.split('synchronized void restoreNewShop',1)[1].split('// Separate store instance',1)[0]
        self.assertLess(f.index('BackupRows.requireEmptyV5(live,reference)'),f.index('BackupEnvelope.open(pass,encrypted)'))
        self.assertLess(f.index('verifyBackupOwner(portable,owner)'),f.index('BackupRows.restoreEmptyV5(live,reference,stage,snapshot)'))
        self.assertIn('if("throttle".equals(table)?count!=1:count!=0)throw invalid()',b)
        self.assertIn('SELECT COUNT(*) FROM account_guard',b)
        self.assertIn('verifySchema(live,reference)',b)
    def test_one_live_transaction_and_no_file_swap(self):
        f=s.split('synchronized void restoreNewShop',1)[1].split('// Separate store instance',1)[0]
        self.assertEqual(f.count('live.beginTransaction()'),1);self.assertEqual(f.count('live.setTransactionSuccessful()'),1)
        self.assertLess(f.index('BackupRows.restoreEmptyV5'),f.index('audit(live,actor,"RESTORE_NEW_SHOP",actor)'))
        self.assertLess(f.index('portable.endTransaction()'),f.index('live.setTransactionSuccessful()'))
        self.assertLess(f.index('guard.check();\n                if(!ticket.valid(elapsed()))'),f.index('live.setTransactionSuccessful()'))
        for x in ('deleteDatabase','renameTo','FileOutputStream','live.delete','live.execSQL','DROP TABLE'):
            self.assertNotIn(x,f)
    def test_restore_auth_policy_and_failure_throttle(self):
        f=s.split('synchronized void restoreNewShop',1)[1].split('// Separate store instance',1)[0]
        self.assertIn('ticket.operation!=BackupTicket.Operation.RESTORE_NEW',f)
        self.assertIn('!confirmed||guard==null',f)
        self.assertIn('session!=0',f)
        self.assertIn('Rules.verify(new String(password)',s)
        self.assertIn('c.getLong(2)!=Rules.ITERATIONS',s)
        self.assertIn('if(failedAuth)recordNewRestoreFailure(live)',f)
        self.assertIn('clearSession()',f)
        self.assertIn('epoch<>1 OR proof IS NOT NULL',b)
    def test_no_existing_shop_restore_entry(self):
        self.assertIn('if (busy || widget.configured) return;',ui)
        self.assertIn("await widget.api.call('backupRestoreNew');",ui)
        self.assertIn("const ValueKey('restore-new-shop')",ui)
        self.assertIn('store.issueNewShopRestoreTicket',m)
        self.assertIn('registry.issueNew(time)',s)
        self.assertIn('operation!=Operation.RESTORE_NEW&&actorId==id',t)
        self.assertIn('restoreNew()?"Backed-up owner password"',a)
        self.assertIn('store.restoreNewShop(claimed,admin,pass,encrypted,true,this::requireActive)',a)
    def test_credentials_and_state_cleanup(self):
        f=s.split('synchronized void restoreNewShop',1)[1].split('// Separate store instance',1)[0]
        self.assertIn("Arrays.fill(owner,'\x5c0')",f)
        self.assertIn("Arrays.fill(pass,'\x5c0')",f)
        self.assertIn('Arrays.fill(snapshot,(byte)0)',f)
        self.assertIn('clearSession()',f)
if __name__=='__main__':unittest.main(verbosity=2)
