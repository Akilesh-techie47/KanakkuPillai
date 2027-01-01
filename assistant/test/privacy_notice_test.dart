import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/privacy_notice.dart';

void main() {
  test('only explicit HTTPS policy URLs are accepted', () {
    for (final value in ['', 'http://example.invalid', 'https://user@example.invalid',
      'https://example.invalid/#fragment', 'not a URL']) {
      expect(validPrivacyUrl(value), isNull);
    }
    expect(validPrivacyUrl('https://example.invalid/privacy')?.host, 'example.invalid');
  });

  testWidgets('local notice works without a configured URL', (tester) async {
    await tester.pumpWidget(MaterialApp(home: Builder(builder: (context) =>
      TextButton(onPressed: () => showPrivacyNotice(context, policyUrl: ''),
        child: const Text('Privacy')))));
    await tester.tap(find.text('Privacy'));
    await tester.pumpAndSettle();
    expect(find.text('Privacy information'), findsOneWidget);
    expect(find.text('Open privacy policy'), findsNothing);
    expect(find.textContaining('The full privacy policy is not available yet. Use this app only for approved testing.'), findsOneWidget);
    await tester.tap(find.text('Close'));
    await tester.pumpAndSettle();
    expect(find.text('Privacy information'), findsNothing);
  });

  testWidgets('configured policy opens only on explicit action', (tester) async {
    final opened = <String>[];
    await tester.pumpWidget(MaterialApp(home: Builder(builder: (context) =>
      TextButton(onPressed: () => showPrivacyNotice(context,
        policyUrl: 'https://example.invalid/privacy',
        openUrl: (url) async => opened.add(url)), child: const Text('Privacy')))));
    await tester.tap(find.text('Privacy'));
    await tester.pumpAndSettle();
    expect(opened, isEmpty);
    expect(find.textContaining('Open our full privacy policy for details.'), findsOneWidget);
    expect(find.textContaining('The full privacy policy is not available yet'), findsNothing);
    await tester.tap(find.text('Open privacy policy'));
    await tester.pumpAndSettle();
    expect(opened, ['https://example.invalid/privacy']);
  });
}
