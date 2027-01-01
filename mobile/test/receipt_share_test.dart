import 'dart:async';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:kanakkupillai_mobile/receipt_share.dart';
import 'package:kanakkupillai_mobile/session_reconcile.dart';
import 'package:kanakkupillai_mobile/shop_api.dart' as shop;

const previewText='Original cash total: INR 212.40';
const previewToken='12345678-1234-1234-1234-123456789012';
class FakeReceiptShare implements shop.ShopApi {
  final calls = <String>[];
  final args = <shop.Row>[];
  bool fail = false;
  bool chooserFail = false;
  Completer<Object?>? delayedPreview;
  @override
  Future<Object?> call(String method, [shop.Row values = const {}]) async {
    calls.add(method);
    args.add(values);
    if (fail) throw StateError('private provider detail');
    if (method == 'receiptSharePreview') {
      if (delayedPreview != null) return delayedPreview!.future;
      return {'text': previewText, 'token': previewToken};
    }
    if (method == 'receiptShareChooser') {
      if (chooserFail) throw StateError('private provider detail');
      return null;
    }
    if (method == 'receiptShareDiscard') return null;
    throw StateError('Unexpected method');
  }
}
Widget fixture(FakeReceiptShare api, {Future<void> Function()? reconcile, bool rtl = false}) => MaterialApp(
  builder: (context, child) => SessionReconcileScope(
    reconcile: reconcile ?? () async {},
    child: Directionality(textDirection: rtl ? TextDirection.rtl : TextDirection.ltr, child: child!),
  ),
  home: Scaffold(
    body: Builder(builder: (context) => TextButton(
      onPressed: () => showReceiptShare(context, api, 7),
      child: const Text('Open receipt share'),
    )),
  ),
);
void main() {
  setUp(() { TestWidgetsFlutterBinding.ensureInitialized().handleAppLifecycleStateChanged(AppLifecycleState.resumed); });
  testWidgets('cancel preview revokes exact permit; no chooser', (tester) async {
    final api = FakeReceiptShare();
    await tester.pumpWidget(fixture(api));
    await tester.tap(find.text('Open receipt share'));
    await tester.pumpAndSettle();
    expect(api.calls, ['receiptSharePreview']);
    expect(api.args.single, {'id': 7});
    expect(find.text(previewText), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('receipt-share-cancel')));
    await tester.pumpAndSettle();
    expect(api.calls, ['receiptSharePreview','receiptShareDiscard']);
    expect(api.args.last, {'id': 7, 'token': previewToken});
  });
  testWidgets('explicit confirmation sends only receipt ID and native token then reconciles', (tester) async {
    final api = FakeReceiptShare(); var reconciled=0;
    await tester.pumpWidget(fixture(api, reconcile: () async {reconciled++;}));
    await tester.tap(find.text('Open receipt share'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('receipt-share-confirm')));
    await tester.pumpAndSettle();
    expect(api.calls, ['receiptSharePreview','receiptShareChooser']);
    expect(api.args.last, {'id': 7, 'token': previewToken});
    expect(reconciled,1);
    expect(find.textContaining('sent successfully'), findsNothing);
  });
  testWidgets('failed preview does not leak private error or imply sale failure', (tester) async {
    final api = FakeReceiptShare()..fail = true;
    await tester.pumpWidget(fixture(api));
    await tester.tap(find.text('Open receipt share'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Existing bill remains unchanged'), findsOneWidget);
    expect(find.textContaining('private provider detail'), findsNothing);
    expect(api.calls, ['receiptSharePreview']);
  });
  testWidgets('backgrounding cancels receipt preview and discards exact permit', (tester) async {
    final api = FakeReceiptShare();
    await tester.pumpWidget(fixture(api));
    await tester.tap(find.text('Open receipt share'));
    await tester.pumpAndSettle();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    await tester.pumpAndSettle();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('receipt-share-confirm')), findsNothing);
    expect(api.calls, ['receiptSharePreview','receiptShareDiscard']);
    expect(api.args.last, {'id': 7,'token':previewToken});
  });
  testWidgets('pause and resume before delayed preview completes never displays text', (tester) async {
    final api = FakeReceiptShare()..delayedPreview=Completer<Object?>();
    await tester.pumpWidget(fixture(api));
    await tester.tap(find.text('Open receipt share'));
    await tester.pump();
    expect(api.calls,['receiptSharePreview']);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    api.delayedPreview!.complete({'text':previewText,'token':previewToken});
    await tester.pumpAndSettle();
    expect(find.text(previewText),findsNothing);
    expect(find.byKey(const ValueKey('receipt-share-confirm')),findsNothing);
    expect(api.calls,['receiptSharePreview','receiptShareDiscard']);
  });
  testWidgets('native chooser failure discards permit and reconciles', (tester) async {
    final api=FakeReceiptShare()..chooserFail=true; var reconciled=0;
    await tester.pumpWidget(fixture(api,reconcile:() async {reconciled++;}));
    await tester.tap(find.text('Open receipt share'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('receipt-share-confirm')));
    await tester.pumpAndSettle();
    expect(api.calls,['receiptSharePreview','receiptShareChooser','receiptShareDiscard']);
    expect(reconciled,1);
    expect(find.textContaining('private provider detail'),findsNothing);
  });
  testWidgets('receipt text stays LTR inside RTL app', (tester) async {
    final api=FakeReceiptShare();
    await tester.pumpWidget(fixture(api,rtl:true));
    await tester.tap(find.text('Open receipt share'));
    await tester.pumpAndSettle();
    final element=tester.element(find.byKey(const ValueKey('receipt-share-preview-text')));
    expect(Directionality.of(element),TextDirection.ltr);
    await tester.tap(find.byKey(const ValueKey('receipt-share-cancel')));
    await tester.pumpAndSettle();
  });
}
