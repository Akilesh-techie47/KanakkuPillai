import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:yuva_owner/dashboard_widgets.dart';
import 'package:yuva_owner/theme.dart';

void main() {
  for (final brightness in Brightness.values) {
    testWidgets('Welcome card fits a compact phone in $brightness', (tester) async {
      await tester.pumpWidget(MaterialApp(
        theme: buildYuvaTheme(brightness),
        home: const Scaffold(
          body: Center(
            child: SizedBox(width: 280, child: OwnerWelcomeCard()),
          ),
        ),
      ));
      expect(find.text('Your shop at a glance'), findsOneWidget);
      expect(find.textContaining('View sales, profit and stock'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
}
