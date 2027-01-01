import pathlib,sys,unittest
root=pathlib.Path(sys.argv.pop(1)).resolve() if __name__=='__main__' and len(sys.argv)>1 else pathlib.Path(__file__).resolve().parents[1]
j=root/'android/app/src/main/java/com/kanakkupillai/mobile'
s=(j/'ShopStore.java').read_text(); a=(j/'BackupActivity.java').read_text();m=(j/'MainActivity.java').read_text()
r=(j/'RecoveryStage.java').read_text();b=(j/'BackupRows.java').read_text();ui=(root/'lib/backup_card.dart').read_text()
class RecoveryBoundary(unittest.TestCase):
    def test_no_plaintext_file_or_live_handle(self):
        self.assertIn('SQLiteDatabase.create(null)',r)
        self.assertIn('":memory:".equals(stage.getPath())',r)
        self.assertIn('PRAGMA temp_store=MEMORY',r)
        for x in ('FileOutputStream','new File(','openDatabase(','java.nio.file','getNoBackupFilesDir'):
            self.assertNotIn(x,r)
    def test_commit_stage_only_and_read_back(self):
        f=s.split('synchronized Map<String,Long> recoverDisposableBackup',1)[1].split('synchronized Map<String,Long> verifyEncryptedBackup',1)[0]
        self.assertIn('try(RecoveryStage stage=RecoveryStage.create())',f)
        self.assertLess(f.index('BackupRows.restoreIsolated(stage,snapshot)'),f.index('destination.setTransactionSuccessful()'))
        self.assertLess(f.index('destination.setTransactionSuccessful()'),f.index('BackupRows.verifyCommitted(stage,snapshot)'))
        self.assertNotIn('live.setTransactionSuccessful()',f)
        for x in ('live.insert','live.delete','live.update','live.execSQL','renameTo','replace'):
            self.assertNotIn(x,f)
        self.assertIn('MessageDigest.isEqual(check,data)',b)
    def test_authority_cancel_and_crypto_precede_restore(self):
        f=s.split('synchronized Map<String,Long> recoverDisposableBackup',1)[1].split('synchronized Map<String,Long> verifyEncryptedBackup',1)[0]
        self.assertLess(f.index('!confirmed||guard==null'),f.index('BackupEnvelope.open(pass,encrypted)'))
        self.assertLess(f.index('requireRehearsalActor(live,ticket)'),f.index('BackupEnvelope.open(pass,encrypted)'))
        self.assertLess(f.index('BackupEnvelope.open(pass,encrypted)'),f.index('RecoveryStage.create()'))
        self.assertGreaterEqual(f.count('requireRehearsalActor(live,ticket)'),3)
        self.assertGreaterEqual(f.count('guard.check()'),4)
        self.assertIn('ticket.operation!=BackupTicket.Operation.REHEARSE',s)
        self.assertIn('ticket.sameActor(session,c.getString(0),currentRole(live))',s)
    def test_explicit_private_ui_only(self):
        self.assertIn("if (busy || widget.role != 'ADMIN') return;",ui)
        self.assertIn("start('backupRehearse')",ui)
        self.assertIn('Restore unavailable.',ui)
        self.assertIn('BackupTicket.Operation.REHEARSE',m)
        self.assertIn('store.issueBackupTicket',m)
        self.assertIn('rehearsalConfirm=new CheckBox(this)',a)
        self.assertIn('!rehearsalConfirm.isChecked()',a)
        self.assertIn('store.recoverDisposableBackup(claimed,pass,encrypted,true,this::requireActive)',a)
        self.assertIn('Restore rehearsal passed.',a)
    def test_secret_and_lifecycle_hygiene(self):
        self.assertIn('Arrays.fill(snapshot,(byte)0)',s)
        self.assertIn('flow.background()',a)
        self.assertIn('activityResumed&&windowFocused&&flow.running()',a)
        for x in ('takePersistableUriPermission','Log.','printStackTrace'):
            self.assertNotIn(x,a)
if __name__=='__main__':unittest.main(verbosity=2)
