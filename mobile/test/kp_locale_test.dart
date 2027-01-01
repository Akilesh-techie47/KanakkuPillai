import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:kanakkupillai_mobile/kp_locale.dart';
import 'package:kanakkupillai_mobile/kp_locale_data.dart';
import 'package:kanakkupillai_mobile/main.dart';

import 'widget_test.dart' show FakeShop;

class MemoryLocale implements KpLanguagePreference {
  MemoryLocale(this.code);
  String? code;
  final saved = <String>[];
  @override
  Future<String?> load() async => code;
  @override
  Future<void> save(String value) async {
    saved.add(value);
    code = value;
  }
}

void main() {
  test(
    'scheduled locale catalog; explicit fallback and placeholder safety',
    () {
      expect(kpLocaleMeta.length, 23);
      expect(kpTranslations['ta']!.length, 109);
      expect(kpTranslations['gu']!.length, 109);
      expect(kpLocaleSelectable('brx'), isFalse);
      expect(kpLocaleOrEnglish('brx'), 'en');
      expect(kpRender('as', 'receipt_id', {'id': 7}), 'Receipt #7');
      expect(kpRender('ta', 'receipt_id', {'id': 7}), 'ரசீது #7');
      expect(kpRender('ur', 'receipt_id', {'id': 7}), 'Receipt #\u20687\u2069');
      expect(kpRightToLeft('ur'), isTrue);
      expect(kpRightToLeft('hi'), isFalse);
    },
  );
  testWidgets(
    'saved Hindi locale keeps stock role restrictions and stable keys',
    (tester) async {
      final preference = MemoryLocale('hi');
      final repo = FakeShop('STOCK_MANAGER');
      await tester.pumpWidget(
        KanakkuPillaiMobile(api: repo, languagePreference: preference),
      );
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('nav-Stock')), findsOneWidget);
      expect(find.byKey(const ValueKey('nav-Billing')), findsNothing);
      expect(find.byKey(const ValueKey('nav-Purchases')), findsNothing);
      expect(find.text('स्टॉक'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('nav-Stock')));
      await tester.pumpAndSettle();
      expect(find.text('Notebook'), findsOneWidget);
      expect(find.byTooltip('स्टॉक समायोजित करें'), findsOneWidget);
      expect(repo.calls.contains('history'), isFalse);
      expect(preference.saved, isEmpty);
    },
  );
  testWidgets('selection saves preview language; Urdu mirrors direction', (
    tester,
  ) async {
    final preference = MemoryLocale('en');
    final repo = FakeShop('STOCK_MANAGER');
    await tester.pumpWidget(
      KanakkuPillaiMobile(api: repo, languagePreference: preference),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('kp-language-menu')));
    await tester.pumpAndSettle();
    final ur = find.byKey(const ValueKey('kp-locale-ur'));
    await tester.ensureVisible(ur);
    await tester.tap(ur);
    await tester.pumpAndSettle();
    expect(preference.saved, ['ur']);
    final menu = find.byKey(const ValueKey('kp-language-menu'));
    expect(Directionality.of(tester.element(menu)), TextDirection.rtl);
    expect(find.byKey(const ValueKey('nav-Billing')), findsNothing);
    expect(find.byKey(const ValueKey('nav-Stock')), findsOneWidget);
    expect(repo.calls.contains('history'), isFalse);
  });
}
