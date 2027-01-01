import 'package:material_ui/material_ui.dart';

import 'shop_api.dart' as shop;
import 'session_reconcile.dart';

/// Native activity handles selection, fresh same-admin auth, result, and cancellation.
/// This widget does not retain file references or passphrases.
class BackupCard extends StatefulWidget {
  const BackupCard({super.key, required this.api, required this.role});
  final shop.ShopApi api;
  final String role;
  @override
  State<BackupCard> createState() => _BackupCardState();
}

class _BackupCardState extends State<BackupCard> {
  bool busy = false;
  Future<void> start(String action) async {
    if (busy || widget.role != 'ADMIN') return;
    final reconcile = SessionReconcileScope.maybeOf(context);
    setState(() => busy = true);
    try {
      await widget.api.call(action);
      // Native screen owns completed/cancelled results; no success toast here.
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Backup screen could not be opened. Sign in and retry.')),
        );
      }
    } finally {
      // Native may have signed out before an Activity launch failure. Re-read actual state.
      try { if (reconcile != null) await reconcile(); } catch (_) {}
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (widget.role != 'ADMIN') return const SizedBox.shrink();
    return Card(
      key: const ValueKey('admin-backup-card'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text('Encrypted local backup', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            const Text('Select a trusted file location. Re-enter your administrator password and a separate strong backup passphrase. The main workspace signs out. Only encrypted bytes are exported.'),
            const SizedBox(height: 8),
            FilledButton(
              key: const ValueKey('backup-export'),
              onPressed: busy ? null : () => start('backupExport'),
              child: const Text('Export encrypted backup'),
            ),
            OutlinedButton(
              key: const ValueKey('backup-verify'),
              onPressed: busy ? null : () => start('backupVerify'),
              child: const Text('Verify backup'),
            ),
            OutlinedButton(
              key: const ValueKey('backup-rehearse'),
              onPressed: busy ? null : () => start('backupRehearse'),
              child: const Text('Restore rehearsal (no live changes)'),
            ),
            const Text('Live shop data: Restore unavailable. Rehearsal restores only into a temporary database, checks the committed records and discards them. Keep the backup passphrase separately.'),
          ],
        ),
      ),
    );
  }
}
