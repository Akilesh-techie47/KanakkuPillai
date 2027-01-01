import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:kanakkupillai_mobile/main.dart';
import 'package:kanakkupillai_mobile/shop_api.dart' as api;

class SessionFake implements api.ShopApi {
  bool signedIn = true;
  bool locked = false;
  int? remaining;
  final calls = <String>[];
  api.Row state() => {
    'configured': true,
    if (signedIn && locked) 'locked': true,
    if (signedIn && remaining != null) 'sessionRemainingMs': remaining,
    if (signedIn && !locked) ...{
      'role': 'STOCK_MANAGER', 'username': 'synthetic', 'shop': 'Synthetic Shop',
    },
  };
  @override
  Future<Object?> call(String method, [api.Row args = const {}]) async {
    calls.add(method);
    if (method == 'state') return state();
    if (method == 'logout') {signedIn = false; locked = false; return true;}
    if (method == 'unlock') {
      if (!signedIn || !locked) return state();
      if (args['password'] != 'synthetic correct password') {
        throw PlatformException(code: 'auth', message: 'Invalid credentials.');
      }
      locked = false;
      return state();
    }
    if (!signedIn || locked) throw PlatformException(code: 'denied');
    if (method == 'products') return [
      {'id': 1,'sku':'TEST','name':'Notebook','category':'Stationery','quantity':3,'threshold':1},
    ];
    if (method == 'stockMovements') return [];
    throw StateError('Unexpected $method');
  }
}
void main() {
  setUp(() {TestWidgetsFlutterBinding.ensureInitialized().handleAppLifecycleStateChanged(AppLifecycleState.resumed);});
  testWidgets('Android Back from Stock returns Home; root Back never signs out', (tester) async {
    final repo = SessionFake();
    await tester.pumpWidget(KanakkuPillaiMobile(api:repo)); await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('nav-Stock'))); await tester.pumpAndSettle();
    expect(find.text('Notebook'), findsOneWidget);
    await tester.binding.handlePopRoute(); await tester.pumpAndSettle();
    expect(find.text('Notebook'), findsNothing);
    expect(find.byKey(const ValueKey('nav-Home')), findsOneWidget);
    await tester.binding.handlePopRoute(); await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('nav-Home')), findsOneWidget);
    expect(repo.calls, isNot(contains('logout')));
  });
  testWidgets('ordinary app switch covers sensitive content and preserves the selected workspace', (tester) async {
    final repo=SessionFake();
    await tester.pumpWidget(KanakkuPillaiMobile(api:repo)); await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('nav-Stock'))); await tester.pumpAndSettle();
    expect(find.text('Notebook'), findsOneWidget);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive); await tester.pump();
    expect(find.text('Notebook'), findsNothing);
    expect(find.text('KanakkuPillai Mobile • Securing workspace'), findsOneWidget);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed); await tester.pumpAndSettle();
    expect(find.text('Notebook'), findsOneWidget);
    expect(find.text('Workspace locked'), findsNothing);
    expect(repo.calls, isNot(contains('logout')));
  });
  testWidgets('screen lock state hides identity and accepts only same-account password; explicit signout remains', (tester) async {
    final repo=SessionFake();
    await tester.pumpWidget(KanakkuPillaiMobile(api:repo)); await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('nav-Stock'))); await tester.pumpAndSettle();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive); await tester.pump();
    repo.locked=true;
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed); await tester.pumpAndSettle();
    expect(find.text('Workspace locked'),findsOneWidget);
    expect(find.text('Notebook'),findsNothing); expect(find.text('Synthetic Shop'),findsNothing);
    final password=find.byKey(const ValueKey('session-unlock-password'));
    await tester.enterText(password,'wrong password'); await tester.tap(find.text('Unlock')); await tester.pumpAndSettle();
    expect(find.text('Invalid credentials.'),findsOneWidget);expect(find.text('Workspace locked'),findsOneWidget);
    await tester.enterText(password,'synthetic correct password'); await tester.tap(find.text('Unlock')); await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('nav-Stock')),findsOneWidget);expect(find.text('Workspace locked'),findsNothing);
    await tester.tap(find.byTooltip('Sign out')); await tester.pumpAndSettle();
    expect(find.text('Sign in'),findsOneWidget);expect(repo.calls.where((m)=>m=='logout').length,1);
  });
  testWidgets('absolute deadline removes cached workspace when native lease expires', (tester) async {
    final repo=SessionFake()..remaining=1000;
    await tester.pumpWidget(KanakkuPillaiMobile(api:repo)); await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('nav-Stock')),findsOneWidget);
    repo.signedIn=false;
    await tester.pump(const Duration(milliseconds:1100)); await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('nav-Stock')),findsNothing);
    expect(find.text('Sign in'),findsOneWidget);
    expect(repo.calls,isNot(contains('logout')));
  });
  testWidgets('partially typed unlock or login passwords are discarded on privacy cover', (tester) async {
    final repo=SessionFake()..locked=true;
    await tester.pumpWidget(KanakkuPillaiMobile(api:repo)); await tester.pumpAndSettle();
    final lockPassword=find.byKey(const ValueKey('session-unlock-password'));
    await tester.enterText(lockPassword,'partly typed synthetic password');
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive); await tester.pump();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed); await tester.pumpAndSettle();
    expect(tester.widget<TextField>(lockPassword).controller!.text,isEmpty);
    await tester.tap(find.text('Sign out')); await tester.pumpAndSettle();
    final loginPassword=find.byKey(const Key('password'));
    await tester.enterText(loginPassword,'partly typed synthetic password');
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive); await tester.pump();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed); await tester.pumpAndSettle();
    expect(tester.widget<TextField>(loginPassword).controller!.text,isEmpty);
  });

}
