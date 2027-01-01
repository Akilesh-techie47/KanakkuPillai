"""Native/static integration checks for a bounded, process-local workspace session."""
import pathlib, unittest, sqlite3, re
from test_backup_schema import db,seed
root=pathlib.Path(__file__).resolve().parents[1]
j=root/'android/app/src/main/java/com/kanakkupillai/mobile'
store=(j/'ShopStore.java').read_text(); main=(j/'MainActivity.java').read_text(); ui=(root/'lib/main.dart').read_text()
class SessionPolicy(unittest.TestCase):
    def test_back_is_navigation_not_logout(self):
        self.assertIn('PopScope',ui); self.assertIn('canPop: false',ui); self.assertIn('index = 0',ui)
    def test_stop_is_lock_not_signout(self):
        stop=main.split('@Override protected void onStop()',1)[1].split('@Override public void cleanUpFlutterEngine',1)[0]
        self.assertIn('lockWorkspace',stop);self.assertNotIn('store.call("logout",null)',stop)
    def test_session_native_monotonic_and_epoch(self):
        self.assertIn('SystemClock.elapsedRealtime()',store);self.assertIn('workspaceWindow.start(',store);self.assertIn('workspaceWindow.usable(',store)
        self.assertIn('active=1 AND epoch=?',store);self.assertIn('case "unlock":',store)
    def test_screen_off_and_private_surfaces(self):
        self.assertIn('ACTION_SCREEN_OFF',main);self.assertIn('FLAG_SECURE',main);self.assertIn('lockWorkspace',main);self.assertIn('Offstage',ui)
    def test_epoch_query_revokes_locked_or_unlocked_identity(self):
        guard=(j/'AccountGuard.java').read_text()
        d=db()
        try:
            seed(d)
            for sql in re.findall(r'd\.execSQL\("([^"\n]+)"\);',guard.split('private static void throttle',1)[0]):
                d.execute(sql)
            q='SELECT role FROM users JOIN account_guard ON actor=id WHERE id=? AND active=1 AND epoch=?'
            self.assertIn(q,store)
            self.assertEqual(d.execute(q,(1,1)).fetchone(),('ADMIN',))
            d.execute("UPDATE users SET hash=? WHERE id=1",(bytes([1])*32,))
            self.assertIsNone(d.execute(q,(1,1)).fetchone())
            self.assertEqual(d.execute(q,(1,2)).fetchone(),('ADMIN',))
            d.execute("INSERT INTO users(id,username,salt,hash,iterations,role) VALUES(2,'synthetic_staff',?,?,600000,'CASHIER')",(bytes(16),bytes(32)))
            self.assertEqual(d.execute(q,(2,1)).fetchone(),('CASHIER',))
            d.execute("UPDATE users SET role='STOCK_MANAGER' WHERE id=2")
            self.assertIsNone(d.execute(q,(2,1)).fetchone())
            self.assertEqual(d.execute(q,(2,2)).fetchone(),('STOCK_MANAGER',))
            d.execute("UPDATE users SET active=0 WHERE id=2")
            self.assertIsNone(d.execute(q,(2,2)).fetchone())
        finally:d.close()
    def test_ordinary_stop_locks_only_when_screen_or_detection_unavailable(self):
        stop=main.split('@Override protected void onStop()',1)[1].split('@Override protected void onDestroy()',1)[0]
        self.assertIn('if(screenUnavailable()||!screenReceiverRegistered||android.os.Build.VERSION.SDK_INT>=34)lockWorkspace()',stop)
        self.assertIn('store.suspendWorkspace()',main)
        self.assertIn('workspaceWindow.canAttemptUnlock(elapsed())',store)
        self.assertIn('workspaceWindow.failedUnlock(elapsed())',store)
    def test_private_workflows_keep_explicit_signout(self):
        self.assertGreaterEqual(main.count('store.call("logout",null)'),2)
if __name__=='__main__':unittest.main()
