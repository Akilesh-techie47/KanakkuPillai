import 'package:material_ui/material_ui.dart';
import 'shop_api.dart' as shop;
import 'session_reconcile.dart';

/// Observe before the native future starts, so a pause/resume while waiting
/// cannot later display private text in a new foreground session.
class _PreviewForeground extends WidgetsBindingObserver {
  bool valid = WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed;
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed) valid = false;
  }
}

/// Native store creates the sanitized preview and later revalidates it.
/// No recipient or external app is chosen automatically; do not claim delivery.
Future<void> showReceiptShare(BuildContext context, shop.ShopApi api, int id) async {
  final foreground = _PreviewForeground();
  final reconcile = SessionReconcileScope.maybeOf(context);
  WidgetsBinding.instance.addObserver(foreground);
  String? token;
  bool chooserAttempted = false;
  try {
    if (!foreground.valid || !context.mounted) return;
    final preview = shop.row(await api.call('receiptSharePreview', {'id': id}));
    final text = preview['text'];
    final receivedToken = preview['token'];
    if (receivedToken is String && receivedToken.length == 36) token = receivedToken;
    if (text is! String || text.isEmpty || text.length > 65536 || token == null) {
      throw const FormatException('Invalid receipt preview');
    }
    if (!foreground.valid || !context.mounted) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (_) => ReceiptShareConfirm(text: text, isAllowed: () => foreground.valid),
    );
    if (confirmed != true || !foreground.valid || !context.mounted) return;
    chooserAttempted = true;
    await api.call('receiptShareChooser', {'id': id, 'token': token});
    token = null; // Native consumed exact permit; success means chooser opened only.
  } catch (_) {
    if (context.mounted && foreground.valid) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
        content: Text('Receipt share unavailable. Sign in again or reopen the receipt. Existing bill remains unchanged.'),
      ));
    }
  } finally {
    WidgetsBinding.instance.removeObserver(foreground);
    if (token != null) {
      // Exact-token revocation is safe even if the app paused or another session has started.
      try { await api.call('receiptShareDiscard', {'id': id, 'token': token}); } catch (_) {}
    }
    if (chooserAttempted) {
      // Native may have logged out before a failed chooser launch.
      try { if (reconcile != null) await reconcile(); } catch (_) {}
    }
  }
}

/// Dismiss transient private text on foreground loss; the outer guard also
/// handles a pause before this dialog is even mounted.
class ReceiptShareConfirm extends StatefulWidget {
  const ReceiptShareConfirm({super.key, required this.text, required this.isAllowed});
  final String text;
  final bool Function() isAllowed;
  @override
  State<ReceiptShareConfirm> createState() => _ReceiptShareConfirmState();
}
class _ReceiptShareConfirmState extends State<ReceiptShareConfirm> with WidgetsBindingObserver {
  bool invalid = false;
  bool dismissScheduled = false;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    invalid = !widget.isAllowed();
    if (invalid) _cancelAfterFrame();
  }
  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }
  void _cancelAfterFrame() {
    if (dismissScheduled) return;
    dismissScheduled = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      dismissScheduled = false;
      if (mounted && ModalRoute.of(context)?.isCurrent == true) {
        Navigator.of(context).pop(false);
      }
    });
  }
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed && mounted) {
      setState(() => invalid = true);
      _cancelAfterFrame();
    }
  }
  @override
  Widget build(BuildContext context) {
    if (invalid || !widget.isAllowed()) {
      return AlertDialog(
        title: const Text('Preview expired'),
        actions: [TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Close'))],
      );
    }
    return AlertDialog(
      title: const Text('Preview original receipt copy'),
      content: SingleChildScrollView(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text('Review exactly what will be shared. Choose a trusted recipient/app in the Android chooser. That app may store or forward the text. This is not a statutory invoice; returns are not reflected. Opening the chooser signs out this workspace.'),
            const Divider(),
            Directionality(
              textDirection: TextDirection.ltr,
              child: Text(widget.text, key: const ValueKey('receipt-share-preview-text')),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          key: const ValueKey('receipt-share-cancel'),
          onPressed: () => Navigator.of(context).pop(false),
          child: const Text('Cancel'),
        ),
        FilledButton(
          key: const ValueKey('receipt-share-confirm'),
          onPressed: () => Navigator.of(context).pop(widget.isAllowed() && !invalid),
          child: const Text('Open share chooser'),
        ),
      ],
    );
  }
}
