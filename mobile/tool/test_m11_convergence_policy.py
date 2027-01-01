import unittest,pathlib
root=pathlib.Path(__file__).resolve().parents[1]
j=root/'android/app/src/main/java/com/kanakkupillai/mobile'
class Policy(unittest.TestCase):
    def test_native_backup_lifecycle(self):
        s=(j/'BackupActivity.java').read_text()
        self.assertIn('activityResumed=false;windowFocused=false;interruptForLifecycle();super.onPause();',s)
        self.assertIn('!hasFocus&&wasFocused&&(state==BackupTicket.Flow.State.SELECTED||state==BackupTicket.Flow.State.RUNNING)',s)
        self.assertIn('if(!activityResumed||!windowFocused||!flow.running()||!fresh())',s)
        self.assertIn('flow.background()',s)
        f=(j/'BackupTicket.java').read_text();self.assertIn('if(state==State.PICKER)return false;',f)
    def test_exact_discard(self):
        s=(j/'ShopStore.java').read_text()
        self.assertIn('permit.receipt!=id||permit.actor!=session||!permit.token.equals(token)',s)
        self.assertIn('permit.discard(id,session,role,token)',s)
        a=(j/'MainActivity.java').read_text()
        self.assertIn('store.discardReceiptShare(id,previewToken)',a)
        self.assertIn('if ("receiptShareDiscard".equals(call.method))',a)
    def test_dart_preawait_foreground_and_direction(self):
        s=(root/'lib/receipt_share.dart').read_text()
        self.assertLess(s.index('addObserver(foreground)'),s.index("api.call('receiptSharePreview'"))
        self.assertIn('if (!foreground.valid || !context.mounted) return;',s)
        self.assertIn("api.call('receiptShareDiscard', {'id': id, 'token': token})",s)
        self.assertIn('textDirection: TextDirection.ltr',s)
        self.assertIn('chooserAttempted',s)
    def test_native_state_reconciliation(self):
        main=(root/'lib/main.dart').read_text()
        self.assertIn('reconcile: reconcilePrivateWorkflowSession',main)
        section=main.split('Future<void> reconcilePrivateWorkflowSession()',1)[1].split('void update',1)[0]
        self.assertIn("widget.api.call('state')",section)
        self.assertIn("session?['role'] == next['role']",section)
        self.assertIn('session = null',section)
        card=(root/'lib/backup_card.dart').read_text()
        self.assertIn('if (reconcile != null) await reconcile()',card)
if __name__=='__main__': unittest.main(verbosity=2)
