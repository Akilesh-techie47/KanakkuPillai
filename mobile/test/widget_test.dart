import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kanakkupillai_mobile/main.dart';
import 'package:kanakkupillai_mobile/shop_api.dart' as api;

class FakeShop implements api.ShopApi {
  FakeShop(this.role);
  final String role;
  final calls = <String>[];
  @override
  Future<Object?> call(String method, [api.Row args = const {}]) async {
    calls.add(method);
    switch (method) {
      case 'state':
        return {
          'configured': true,
          'role': role,
          'username': 'synthetic',
          'shop': 'Synthetic Shop',
        };
      case 'products':
        return [
          {
            'id': 1,
            'sku': 'TEST',
            'name': 'Notebook',
            'category': 'Stationery',
            'quantity': 3,
            'threshold': 1,
            if (role != 'STOCK_MANAGER') 'sell_paise': 1500,
          },
        ];
      case 'history':
        return [];
      case 'stockMovements':
        return [];
      case 'users':
        return [];
      case 'logout':
        return true;
      default:
        throw StateError('Unexpected call: $method');
    }
  }
}

void main() {
  testWidgets('stock manager has inventory only, no money or users', (
    tester,
  ) async {
    final repo = FakeShop('STOCK_MANAGER');
    await tester.pumpWidget(KanakkuPillaiMobile(api: repo));
    await tester.pumpAndSettle();
    expect(
      find.text('Stock Manager'),
      findsNothing,
    ); // username and role combined in the status
    expect(find.textContaining('Stock Manager'), findsOneWidget);
    expect(find.byKey(const ValueKey('nav-Billing')), findsNothing);
    expect(find.byKey(const ValueKey('nav-Receipts')), findsNothing);
    expect(find.byKey(const ValueKey('nav-Users')), findsNothing);
    expect(find.byKey(const ValueKey('nav-Purchases')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('nav-Stock')));
    await tester.pumpAndSettle();
    expect(find.text('Notebook'), findsOneWidget);
    expect(find.textContaining('₹'), findsNothing);
    expect(find.byTooltip('Adjust stock'), findsOneWidget);
    expect(find.byTooltip('Add product'), findsNothing);
    expect(find.byTooltip('Tax policy'), findsNothing);
    expect(find.byTooltip('Inventory valuation'), findsNothing);
    expect(repo.calls.contains('history'), isFalse);
  });
  testWidgets('admin navigation exposes all implemented operations', (
    tester,
  ) async {
    await tester.pumpWidget(KanakkuPillaiMobile(api: FakeShop('ADMIN')));
    await tester.pumpAndSettle();
    for (final tab in [
      'Home',
      'Billing',
      'Stock',
      'Receipts',
      'Movements',
      'Purchases',
      'Users',
    ]) {
      expect(find.byKey(ValueKey('nav-$tab')), findsOneWidget);
    }
    await tester.tap(find.byKey(const ValueKey('nav-Stock')));
    await tester.pumpAndSettle();
    expect(find.byTooltip('Add product'), findsOneWidget);
    expect(find.byTooltip('Tax policy'), findsOneWidget);
    expect(find.byTooltip('Inventory valuation'), findsOneWidget);
  });
  testWidgets('cashier can bill, cannot adjust stock or manage users', (
    tester,
  ) async {
    await tester.pumpWidget(KanakkuPillaiMobile(api: FakeShop('CASHIER')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('nav-Billing')), findsOneWidget);
    expect(find.byKey(const ValueKey('nav-Users')), findsNothing);
    expect(find.byKey(const ValueKey('nav-Purchases')), findsNothing);
    expect(find.byKey(const ValueKey('nav-Movements')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('nav-Stock')));
    await tester.pumpAndSettle();
    expect(find.byTooltip('Adjust stock'), findsNothing);
    expect(find.byTooltip('Add product'), findsNothing);
    expect(find.byTooltip('Tax policy'), findsNothing);
    expect(find.byTooltip('Inventory valuation'), findsNothing);
  });
}
