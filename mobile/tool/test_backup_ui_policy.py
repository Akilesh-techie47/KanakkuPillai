"""Source boundary assertions, not Android instrumentation."""
import pathlib,re,unittest,xml.etree.ElementTree as ET
root=pathlib.Path(__file__).resolve().parents[1]
java=root/'android/app/src/main/java/com/kanakkupillai/mobile'
activity=(java/'BackupActivity.java').read_text()
main=(java/'MainActivity.java').read_text()
store=(java/'ShopStore.java').read_text()
card=(root/'lib/backup_card.dart').read_text()
class Policy(unittest.TestCase):
    def test_private_activity(self):
        x=ET.parse(root/'android/app/src/main/AndroidManifest.xml').getroot()
        a='{http://schemas.android.com/apk/res/android}'
        entries=[n for n in x.findall('.//activity') if n.get(a+'name') in ('.BackupActivity','com.kanakkupillai.mobile.BackupActivity')]
        self.assertEqual([n.get(a+'name') for n in entries],['com.kanakkupillai.mobile.BackupActivity'])
        main_entries=[n for n in x.findall('.//activity') if n.get(a+'name')=='com.kanakkupillai.mobile.MainActivity']
        self.assertEqual(len(main_entries),1)
        self.assertEqual(len(entries),1);self.assertEqual(entries[0].get(a+'exported'),'false')
        self.assertEqual(x.findall('uses-permission'),[])
    def test_credential_hygiene(self):
        for pattern in ('FLAG_SECURE','setSaveEnabled(false)','IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS','TYPE_TEXT_VARIATION_PASSWORD',"Arrays.fill(admin,'\\0')","Arrays.fill(pass,'\\0')"):
            self.assertIn(pattern,activity)
        for pattern in ('Log.','printStackTrace','takePersistableUriPermission','getExternalStorage','getPath()','FileOutputStream'):
            self.assertNotIn(pattern,activity)
    def test_picker_binding(self):
        for pattern in ('ACTION_CREATE_DOCUMENT','ACTION_OPEN_DOCUMENT','"content".equals(uri.getScheme())','DocumentsContract.isDocumentUri','flow.select(allowed)','final Uri selected=document','final BackupTicket claimed=ticket','flow.submit()','flow.background()','store.reauthenticateBackup(claimed,admin)','store.assertBackupActor(claimed)','BackupTransfer.verifyReadback'):
            self.assertIn(pattern,activity)
        self.assertIn('store.issueBackupTicket',main)
        self.assertIn('store.call("logout",null); // Explicit sign-out',main)
        self.assertIn('!((java.util.Map<?,?>)call.arguments).isEmpty()',main)
    def test_verify_no_business_mutation(self):
        start=store.index('synchronized Map<String,Long> verifyEncryptedBackup');end=store.index('synchronized Object call',start)
        verify=store[start:end]
        for pattern in ('audit(','setTransactionSuccessful','insert','delete','update','rename','replace'):
            self.assertNotIn(pattern,verify)
        self.assertIn('return verifySnapshot(snapshot);',verify)
        self.assertIn('Verification passed',activity);self.assertIn('no data restored',activity)
    def test_admin_boundary_and_ui(self):
        self.assertIn('requireBackupAdmin(d);',store)
        self.assertIn('ticket.sameActor(session,name,currentRole(d))',store)
        self.assertIn('if (widget.role != \'ADMIN\')',card)
        self.assertIn('widget.api.call(action)',card);self.assertIn('Restore unavailable.',card)
        self.assertNotIn('PasswordController',card)
if __name__=='__main__':unittest.main(verbosity=2)
