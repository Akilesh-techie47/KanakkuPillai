"""Static integration checks for foreground guard, not Activity instrumentation."""
from pathlib import Path
import unittest
src=(Path(__file__).resolve().parents[1]/'android/app/src/main/java/com/kanakkupillai/mobile/MainActivity.java').read_text()
class TestForeground(unittest.TestCase):
    def test_same_epoch_at_sensitive_worker_and_ui_callbacks(self):
        self.assertIn('final long requestEpoch=privateChooserGate.capture()',src)
        existing, recovery = src.split('if("rotateOwnerCode".equals(call.method)||',1)
        self.assertEqual(existing.count('if(!privateChooserGate.allows(requestEpoch))throw Rules.denied();'),2)
        self.assertEqual(recovery.count('if(!privateChooserGate.allows(requestEpoch))throw Rules.denied();'),1)
        self.assertLess(recovery.index('privateChooserGate.allows(requestEpoch)'),recovery.index('store.call('))
        self.assertLess(recovery.index('!hasWindowFocus()'),recovery.index('proofDialog.show()'))
        self.assertEqual(existing.count('if(!privateChooserGate.allows(requestEpoch)||isFinishing()||!hasWindowFocus())'),3)
        self.assertEqual(recovery.count('if(!privateChooserGate.allows(requestEpoch)||isFinishing()||!hasWindowFocus())'),1)
        self.assertIn('BackupActivity.TICKETS.cancel(t.token)',src)
    def test_lifecycle_revokes_before_framework_pause(self):
        pause=src.split('@Override protected void onPause()',1)[1].split('@Override protected void onStop()',1)[0]
        self.assertLess(pause.index('privateChooserGate.pause()'),pause.index('super.onPause()'))
        stop=src.split('@Override protected void onStop()',1)[1].split('@Override public void cleanUpFlutterEngine',1)[0]
        self.assertIn('privateChooserGate.pause()',stop)
        self.assertIn('if(screenUnavailable()||!screenReceiverRegistered||android.os.Build.VERSION.SDK_INT>=34)lockWorkspace()',stop)
        self.assertNotIn('store.call("logout",null)',stop)
        self.assertIn('ACTION_SCREEN_OFF',src)
        self.assertIn('!power.isInteractive()||keyguard.isKeyguardLocked()',src)
        self.assertIn('store.suspendWorkspace()',pause)
        resume=src.split('@Override protected void onResume()',1)[1].split('@Override protected void onPause()',1)[0]
        self.assertIn('privateChooserGate.resume()',resume)
if __name__=='__main__':unittest.main(verbosity=2)
