import 'dart:async';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:kanakkupillai_mobile/backup_card.dart';
import 'package:kanakkupillai_mobile/main.dart';
import 'package:kanakkupillai_mobile/shop_api.dart' as shop;

class FakeNativeBackup implements shop.ShopApi {
  final calls = <String>[];
  final payloads = <shop.Row>[];
  Completer<Object?>? pending;
  @override
  Future<Object?> call(String method, [shop.Row args = const {}]) {
    calls.add(method);
    payloads.add(args);
    pending = Completer<Object?>();
    return pending!.future;
  }
}

Widget fixture(FakeNativeBackup repo, String role) => MaterialApp(
  home: Scaffold(body: BackupCard(api: repo, role: role)),
);

void main() {
  testWidgets('only admin sees backup controls; no requests from restricted roles', (tester) async {
    final repo = FakeNativeBackup();
    for (final role in ['STOCK_MANAGER', 'CASHIER', 'UNKNOWN']) {
      await tester.pumpWidget(fixture(repo, role));
      expect(find.byKey(const ValueKey('backup-export')), findsNothing);
      expect(find.byKey(const ValueKey('backup-verify')), findsNothing);
    }
    expect(repo.calls, isEmpty);
  });

  testWidgets('one export request, no credentials or paths and no false completion', (tester) async {
    final repo = FakeNativeBackup();
    await tester.pumpWidget(fixture(repo, 'ADMIN'));
    expect(find.textContaining('Restore unavailable'), findsOneWidget);
    final export = find.byKey(const ValueKey('backup-export'));
    await tester.tap(export);
    await tester.pump();
    expect(repo.calls, ['backupExport']);
    expect(repo.payloads.single, isEmpty);
    expect(tester.widget<FilledButton>(export).onPressed, isNull);
    expect(tester.widget<OutlinedButton>(find.byKey(const ValueKey('backup-verify'))).onPressed, isNull);
    repo.pending!.complete(null);
    await tester.pumpAndSettle();
    expect(find.textContaining('written and read-back verified'), findsNothing);
  });

  testWidgets('verify launches native verify-only; failure message is generic', (tester) async {
    final repo = FakeNativeBackup();
    await tester.pumpWidget(fixture(repo, 'ADMIN'));
    await tester.tap(find.byKey(const ValueKey('backup-verify')));
    await tester.pump();
    expect(repo.calls, ['backupVerify']);
    expect(repo.payloads.single, isEmpty);
    repo.pending!.completeError(StateError('private provider path'));
    await tester.pump();
    expect(find.textContaining('Backup screen could not be opened'), findsOneWidget);
    expect(find.textContaining('private provider path'), findsNothing);
  });
  testWidgets('native backup launch error after logout reconciles root to sign-in', (tester) async {
    await expectBackupLaunchReconciles(tester);
  });

  testWidgets('narrow Admin workspace scrolls to actual export and reconciles logout', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 640);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await expectBackupLaunchReconciles(tester);
    expect(tester.takeException(), isNull);
  });
}

Future<void> expectBackupLaunchReconciles(WidgetTester tester) async {
  final repo = BackupSessionFake();
  await tester.pumpWidget(KanakkuPillaiMobile(api: repo));
  await tester.pumpAndSettle();

  final button = find.byKey(const ValueKey('backup-export'));
  final homeScroll = find.descendant(
    of: find.byKey(const ValueKey('Home')),
    matching: find.byType(Scrollable),
  );
  expect(homeScroll, findsOneWidget);
  // ensureVisible alone can leave a cached ListView child below the viewport.
  // Perform bounded, real scroll gestures and require a hit-testable target.
  for (var i = 0; i < 12 && button.hitTestable().evaluate().isEmpty; i++) {
    await tester.drag(homeScroll, const Offset(0, -140));
    await tester.pumpAndSettle();
  }
  expect(button.hitTestable(), findsOneWidget);
  expect(repo.loggedIn, isTrue);
  expect(repo.calls.where((c) => c == 'backupExport'), isEmpty);
  final statesBefore = repo.calls.where((c) => c == 'state').length;

  await tester.tap(button.hitTestable());
  await tester.pumpAndSettle();

  // Prove the intended native action actually occurred before checking its
  // consequence. A missed/offscreen tap must fail here, not look like logout.
  expect(repo.calls.where((c) => c == 'backupExport'), hasLength(1));
  expect(repo.loggedIn, isFalse);
  final exportIndex = repo.calls.indexOf('backupExport');
  expect(repo.calls.skip(exportIndex + 1), contains('state'));
  expect(repo.calls.where((c) => c == 'state').length, greaterThanOrEqualTo(statesBefore + 1));
  expect(repo.calls.where((c) => c == 'state').length, greaterThanOrEqualTo(2));
  expect(find.byKey(const ValueKey('admin-backup-card')), findsNothing);
  expect(find.byKey(const ValueKey('nav-Users')), findsNothing);
  expect(find.text('Welcome back'), findsOneWidget);
}
class BackupSessionFake implements shop.ShopApi {
  bool loggedIn=true;
  final calls=<String>[];
  @override
  Future<Object?> call(String method,[shop.Row args=const {}]) async {
    calls.add(method);
    if(method=='state')return loggedIn?{'configured':true,'role':'ADMIN','username':'synthetic','shop':'Synthetic'}:{'configured':true};
    if(method=='products')return [];
    if(method=='backupExport'){loggedIn=false;throw StateError('synthetic launch failure after logout');}
    throw StateError('Unexpected method');
  }
}