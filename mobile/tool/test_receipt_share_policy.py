"""Actual SQLite predicate and static receipt-share boundary checks, not Android runtime."""
import pathlib,re,sqlite3,unittest
from test_backup_schema import db,seed
root=pathlib.Path(__file__).resolve().parents[1]
j=root/'android/app/src/main/java/com/kanakkupillai/mobile'
store=(j/'ShopStore.java').read_text()
main=(j/'MainActivity.java').read_text()
ui=(root/'lib/receipt_share.dart').read_text()
class TestShare(unittest.TestCase):
    def test_existing_role_scoped_receipt_query(self):
        q=re.search(r'String sql="(SELECT id,created,total_paise FROM sales WHERE id=\?)";',store).group(1)
        self.assertIn('rows(d,sql+" AND actor=?",args(id,session))',store)
        d=db()
        try:
            seed(d)
            for actor,role in [(2,'CASHIER'),(3,'STOCK_MANAGER'),(4,'CASHIER')]:
                d.execute("INSERT INTO users(id,username,salt,hash,iterations,role) VALUES(?,?,?,?,600000,?)",(actor,'synthetic'+str(actor),bytes(16),bytes(32),role))
            d.execute("INSERT INTO sales VALUES(2,2,'synthetic2','payload',1,100)")
            self.assertEqual(len(d.execute(q,(1,)).fetchall()),1)
            self.assertEqual(len(d.execute(q+' AND actor=?',(2,2)).fetchall()),1)
            self.assertEqual(d.execute(q+' AND actor=?',(1,2)).fetchall(),[])
            self.assertEqual(d.execute(q+' AND actor=?',(2,4)).fetchall(),[])
        finally:d.close()
    def test_native_revalidates_and_reads_only(self):
        for name,end in [('previewReceiptShare','consumeReceiptShare'),('consumeReceiptShare','Map<String,Object> receipt')]:
            block=store.split(name,1)[1].split(end,1)[0]
            for required in ('currentRole(d)','Rules.require(role,"receipt")','ReceiptShareText.render(receipt(d,id,role))','d.beginTransaction()','d.endTransaction()'):
                self.assertIn(required,block)
            for mutation in ('audit(d','insertOrThrow','d.update','d.delete','setTransactionSuccessful'):
                self.assertNotIn(mutation,block)
        self.assertIn('permit.consume(id,session,role,token,now,text)',store)
        self.assertIn('case "logout":clearSession();',store)
        self.assertIn('session=0;sessionEpoch=0;sharePermit=null;workspaceWindow.clear()',store)
    def test_chooser_no_automatic_recipient(self):
        block=main.split('if ("receiptSharePreview"',1)[1].split('if ("backupExport"',1)[0]
        for expected in ('ACTION_SEND','text/plain','EXTRA_TEXT,text','createChooser','store.call("logout",null)','hasWindowFocus()','store.consumeReceiptShare','a.size()'):
            self.assertIn(expected,block)
        for forbidden in ('ACTION_SENDTO','EXTRA_EMAIL','EXTRA_PHONE_NUMBER','setPackage(','setComponent(','putExtra("recipient"','dataUri','Log.'):
            self.assertNotIn(forbidden,block)
    def test_preview_explicit_confirmation(self):
        self.assertIn("api.call('receiptSharePreview', {'id': id})",ui)
        self.assertIn('confirmed != true',ui)
        self.assertIn("api.call('receiptShareChooser', {'id': id, 'token': token})",ui)
        self.assertNotIn("'text': text",ui)
        self.assertIn('didChangeAppLifecycleState',ui)
        self.assertIn('Navigator.of(context).pop(false)',ui)
    def test_no_legacy_or_return_share_button(self):
        source=(root/'lib/main.dart').read_text()
        receipt=source.split('Future<void> showReceipt(',1)[1].split('class HistoryPage',1)[0]
        self.assertIn('if (modern && shareApi != null)',receipt)
        self.assertIn('CASH_TAX_ONLY_UNVALUED',receipt)
        self.assertIn('await returnLineDialog',receipt)
if __name__=='__main__':unittest.main(verbosity=2)
