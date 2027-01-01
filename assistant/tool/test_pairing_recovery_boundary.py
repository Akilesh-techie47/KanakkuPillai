import pathlib, sys, unittest
root=pathlib.Path(sys.argv.pop(1)).resolve() if len(sys.argv)>1 else pathlib.Path(__file__).resolve().parents[1]
native=(root/'android/app/src/main/kotlin/com/yuvabiller/yuva_owner/MainActivity.kt').read_text()
ui=(root/'lib/main.dart').read_text()
class RecoveryBoundary(unittest.TestCase):
    def test_restoration_before_super_and_single_consumption(self):
        create=native.split('override fun onCreate',1)[1].split('override fun onSaveInstanceState',1)[0]
        self.assertLess(create.index('recovery.restore'),create.index('super.onCreate'))
        self.assertIn('callback == null && !recovery.acceptDelivered()',native)
        self.assertIn('recovery.take()',native)
    def test_no_secret_persistence(self):
        save=native.split('override fun onSaveInstanceState',1)[1].split('private fun',1)[0]
        self.assertIn('putBoolean("pairing_picker_pending"',save)
        self.assertNotIn('putString',save);self.assertNotIn('putParcelable',save)
        self.assertIn('recovery.clear()',native)
        self.assertNotIn('takePersistableUriPermission',native)
    def test_bounded_native_result(self):
        self.assertIn('ByteArray(8193)',native);self.assertIn('size in 1..8192',native)
        self.assertIn('throwOnInvalidSequence = true',native)
        self.assertIn('require(uri.scheme == "content")',native)
        self.assertIn('deliver("missing")',native)
    def test_native_notification_no_secret_and_startup_drain(self):
        self.assertIn('pairChannel?.invokeMethod("recovered", null)',native)
        self.assertIn('_startPairing()',ui)
        self.assertIn("invokeMapMethod<String, String>('recover')",ui)
        self.assertIn("call.method == 'recovered'",ui)
    def test_recovered_uses_same_strict_confirmation(self):
        flow=ui.split('Future<bool> importShop',1)[1].split('void scheduleRefresh()',1)[0]
        self.assertLess(flow.index("envelope['raw']"),flow.index('parseInvitation(raw)'))
        self.assertLess(flow.index('parseInvitation(raw)'),flow.index('showDialog<bool>'))
        self.assertLess(flow.index('confirmed != true || !active'),flow.index('redeemInvitation(invitation)'))
        self.assertLess(flow.index('redeemInvitation(invitation)'),flow.index("invokeMethod<void>('save'"))
if __name__=='__main__':unittest.main()
