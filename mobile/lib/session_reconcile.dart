import 'package:material_ui/material_ui.dart';

/// Re-read native authentication state after a workflow that may have logged out
/// even if launching the private Android screen/chooser failed.
class SessionReconcileScope extends InheritedWidget {
  const SessionReconcileScope({super.key, required this.reconcile, required super.child});
  final Future<void> Function() reconcile;
  static Future<void> Function()? maybeOf(BuildContext context) =>
      context.getInheritedWidgetOfExactType<SessionReconcileScope>()?.reconcile;
  @override
  bool updateShouldNotify(SessionReconcileScope oldWidget) => reconcile != oldWidget.reconcile;
}
