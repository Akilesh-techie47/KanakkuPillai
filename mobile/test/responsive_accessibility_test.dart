import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:kanakkupillai_mobile/main.dart';
import 'widget_test.dart' show FakeShop;
import 'checkout_test.dart' show RetryShop;

void viewport(WidgetTester tester, Size size, {double scale = 1}) {
  tester.view.devicePixelRatio = 1;
  tester.view.physicalSize = size;
  tester.platformDispatcher.textScaleFactorTestValue = scale;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
  addTearDown(tester.view.resetViewInsets);
}

Future<void> scrollToHit(
  WidgetTester tester,
  Finder target,
  Finder scrollable,
  Offset drag,
) async {
  expect(scrollable, findsOneWidget);
  for (var i=0; i<16 && target.hitTestable().evaluate().isEmpty; i++) {
    await tester.drag(scrollable, drag);
    await tester.pumpAndSettle();
  }
  expect(target.hitTestable(), findsOneWidget);
}

Finder nav(String id) => find.byKey(ValueKey('nav-$id'));
Finder navSemantics(String id) => find.byKey(ValueKey('nav-semantics-$id'));
final navScroll = find.byKey(const ValueKey('workspace-nav-scroll'));
final compactScroll = find.byKey(const ValueKey('billing-compact-scroll'));
// Compact checkout uses slivers: offscreen children may not be mounted.
// Scroll the real viewport in bounded, viewport-relative steps before reading
// a widget or tapping it. Never equate an unmounted sliver with lost cart data.
Future<void> checkoutHit(
  WidgetTester tester,
  Finder target, {
  required bool towardProducts,
}) async {
  expect(compactScroll, findsOneWidget);
  for (var i = 0; i < 48 && target.hitTestable().evaluate().isEmpty; i++) {
    final height = tester.getSize(compactScroll).height;
    final step = (height * .45).clamp(20.0, 100.0).toDouble();
    await tester.drag(compactScroll, Offset(0, towardProducts ? -step : step));
    await tester.pumpAndSettle();
  }
  expect(target.hitTestable(), findsOneWidget);
  expect(tester.takeException(), isNull);
}

void verifyNav(WidgetTester tester, List<String> ids, String selected) {
  for (final id in ids) {
    expect(nav(id), findsOneWidget);
    final size=tester.getSize(nav(id));
    expect(size.width, greaterThanOrEqualTo(48), reason:'$id width');
    expect(size.height, greaterThanOrEqualTo(48), reason:'$id height');
    final semantics=tester.widget<Semantics>(navSemantics(id)).properties;
    expect(semantics.label,id);
    expect(semantics.button,isTrue);
    expect(semantics.selected,id==selected);
    final label=tester.widget<Text>(find.descendant(of:nav(id),matching:find.byType(Text)));
    expect(label.data,id);
    expect(label.maxLines,isNull);
    expect(label.overflow,isNot(TextOverflow.ellipsis));
  }
}

void main() {
  testWidgets('320x568 Admin navigation scrolls all full labels with real touch targets', (tester) async {
    viewport(tester,const Size(320,568));
    final repo=FakeShop('ADMIN');
    await tester.pumpWidget(KanakkuPillaiMobile(api:repo));
    await tester.pumpAndSettle();
    final ids=['Home','Billing','Stock','Receipts','Movements','Purchases','Users'];
    verifyNav(tester,ids,'Home');
    expect(nav('Users').hitTestable(),findsNothing);
    await scrollToHit(tester,nav('Users'),navScroll,const Offset(-160,0));
    await tester.tap(nav('Users').hitTestable());
    await tester.pumpAndSettle();
    verifyNav(tester,ids,'Users');
    expect(repo.calls,contains('users'));
    expect(tester.takeException(),isNull);
  });

  testWidgets('360x640 cashier at 2x text keeps only permitted tabs and full labels', (tester) async {
    viewport(tester,const Size(360,640),scale:2);
    final repo=FakeShop('CASHIER');
    await tester.pumpWidget(KanakkuPillaiMobile(api:repo));
    await tester.pumpAndSettle();
    final ids=['Home','Billing','Stock','Receipts'];
    verifyNav(tester,ids,'Home');
    for(final denied in ['Movements','Purchases','Users']) {
      expect(nav(denied),findsNothing);
    }
    await scrollToHit(tester,nav('Billing'),navScroll,const Offset(-130,0));
    await tester.tap(nav('Billing').hitTestable());
    await tester.pumpAndSettle();
    verifyNav(tester,ids,'Billing');
    expect(compactScroll,findsOneWidget);
    expect(tester.takeException(),isNull);
  });

  testWidgets('narrow Stock Manager keeps only stock navigation', (tester) async {
    viewport(tester,const Size(320,568),scale:2);
    final repo=FakeShop('STOCK_MANAGER');
    await tester.pumpWidget(KanakkuPillaiMobile(api:repo));
    await tester.pumpAndSettle();
    final ids=['Home','Stock','Movements'];
    verifyNav(tester,ids,'Home');
    for(final denied in ['Billing','Receipts','Purchases','Users']) {
      expect(nav(denied),findsNothing);
    }
    await scrollToHit(tester,nav('Stock'),navScroll,const Offset(-130,0));
    await tester.tap(nav('Stock').hitTestable());
    await tester.pumpAndSettle();
    verifyNav(tester,ids,'Stock');
    expect(repo.calls.contains('history'),isFalse);
    expect(tester.takeException(),isNull);
  });

  testWidgets('320x568 2x checkout keyboard and retry remain reachable without losing cart', (tester) async {
    viewport(tester,const Size(320,568),scale:2);
    final repo=RetryShop();
    await tester.pumpWidget(KanakkuPillaiMobile(api:repo));
    await tester.pumpAndSettle();
    await scrollToHit(tester,nav('Billing'),navScroll,const Offset(-130,0));
    await tester.tap(nav('Billing').hitTestable());
    await tester.pumpAndSettle();
    expect(compactScroll,findsOneWidget);
    expect(tester.takeException(),isNull);

    final add=find.byTooltip('Add TEST');
    await scrollToHit(tester,add,compactScroll,const Offset(0,-125));
    await tester.tap(add.hitTestable());
    await tester.pumpAndSettle();
    final total=find.byKey(const ValueKey('billing-total'));
    await checkoutHit(tester,total,towardProducts:false);
    expect(tester.widget<Text>(total).data,contains('15.00'));

    final discount=find.byKey(const Key('bill-discount'));
    await checkoutHit(tester,discount,towardProducts:true);
    await tester.tap(discount.hitTestable());
    await tester.enterText(discount,'0');
    tester.view.viewInsets=const FakeViewPadding(bottom:180);
    await tester.pumpAndSettle();
    expect(compactScroll,findsOneWidget);
    expect(nav('Billing'),findsNothing); // temporary keyboard space only
    expect(tester.widget<TextField>(discount).controller!.text,'0');
    expect(tester.takeException(),isNull);
    FocusManager.instance.primaryFocus?.unfocus();
    tester.view.resetViewInsets();
    await tester.pumpAndSettle();
    expect(nav('Billing'),findsOneWidget);
    // Keyboard resize can lazily unmount preceding summary slivers. The
    // focused discount is checked above while the keyboard is visible; after
    // closing it, verify that the same field and exact total are reachable.
    await checkoutHit(tester,discount,towardProducts:false);
    expect(tester.widget<TextField>(discount).controller!.text,'0');
    await checkoutHit(tester,total,towardProducts:false);
    expect(tester.widget<Text>(total).data,contains('15.00'));

    final review=find.byKey(const ValueKey('billing-review'));
    // The discount field precedes the review button in the same scroll view.
    await checkoutHit(tester,review,towardProducts:true);
    await tester.tap(review.hitTestable());
    await tester.pumpAndSettle();
    expect(repo.requests,isEmpty);
    final record=find.text('Record cash sale');
    expect(record.hitTestable(),findsOneWidget);
    await tester.tap(record.hitTestable());
    await tester.pumpAndSettle();
    expect(repo.requests,hasLength(1));
    final uncertain=find.textContaining('Response uncertain.');
    await checkoutHit(tester,uncertain,towardProducts:false);
    expect(uncertain,findsOneWidget);
    expect(tester.takeException(),isNull);
    // Retry remains the same checkout operation and must never allocate a new ID.
    await checkoutHit(tester,review,towardProducts:true);
    expect(find.text('Retry same request'),findsOneWidget);
    await tester.tap(review.hitTestable());
    await tester.pumpAndSettle();
    expect(repo.requests,hasLength(2));
    expect(repo.requests.first,repo.requests.last);
    expect(find.text('Receipt #1'),findsOneWidget);
    expect(tester.takeException(),isNull);
    await tester.tap(find.text('Done'));
    await tester.pumpAndSettle();
    expect(tester.takeException(),isNull);
  });
}
