import pathlib, sys, unittest
root=pathlib.Path(sys.argv.pop(1)).resolve() if len(sys.argv)>1 else pathlib.Path(__file__).resolve().parents[1]
native=(root/'android/app/src/main/kotlin/com/yuvabiller/yuva_owner/MainActivity.kt').read_text()
ui=(root/'lib/main.dart').read_text()
class PickerBoundary(unittest.TestCase):
    def test_callback_registered_before_launch(self):
        choose=native.split('"choose" ->',1)[1].split('else -> result.notImplemented()',1)[0]
        self.assertLess(choose.index('picker.begin(result)'),choose.index('startActivityForResult(intent, pickInvitation)'))
        self.assertIn('picker.take()?.error',choose)
    def test_recreation_no_secret_and_visible_interruption(self):
        self.assertIn('onSaveInstanceState',native);self.assertIn('putBoolean("pairing_picker_pending"',native)
        self.assertIn('recovery.expireExpected()',native);self.assertIn('picker.take() ?: pendingRead',native)
        self.assertNotIn('putString("pairing',native)
    def test_cancel_and_missing_document_distinct(self):
        self.assertIn('if (resultCode != Activity.RESULT_OK) {',native)
        self.assertIn('No readable pairing document was returned',native)
        self.assertIn('throwOnInvalidSequence = true',native)
        self.assertIn('Pairing file selection cancelled. No invitation was used.',ui)
    def test_confirmation_precedes_redemption_and_save(self):
        flow=ui.split('Future<bool> importShop',1)[1].split('void scheduleRefresh()',1)[0]
        self.assertLess(flow.index('parseInvitation(raw)'),flow.index('showDialog<bool>'))
        self.assertLess(flow.index('_awaitPairingForeground()'),flow.index('showDialog<bool>'))
        self.assertLess(flow.index('confirmed != true || !active'),flow.index('redeemInvitation(invitation)'))
        self.assertLess(flow.index('redeemInvitation(invitation)'),flow.index("invokeMethod<void>('save'"))
    def test_busy_released_before_reload(self):
        flow=ui.split('Future<bool> importShop',1)[1].split('void scheduleRefresh()',1)[0]
        self.assertLess(flow.index('busy = false'),flow.index('await readPairing()'))
        self.assertIn('_pairingNeedsReload',ui)
if __name__=='__main__':unittest.main()
