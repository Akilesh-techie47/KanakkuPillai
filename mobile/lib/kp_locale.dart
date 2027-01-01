import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import 'kp_locale_data.dart';

import 'kp_locale_core.dart';
export 'kp_locale_core.dart';

abstract interface class KpLanguagePreference {
  Future<String?> load();
  Future<void> save(String code);
}

class KpNativeLanguagePreference implements KpLanguagePreference {
  const KpNativeLanguagePreference();
  static const _channel = MethodChannel('com.kanakkupillai.mobile/ui_locale');
  @override
  Future<String?> load() async {
    try {
      return await _channel.invokeMethod<String>('getLocale');
    } on MissingPluginException {
      return null;
    } on PlatformException {
      return null;
    }
  }

  @override
  Future<void> save(String code) async {
    await _channel.invokeMethod<void>('setLocale', code);
  }
}

class KpLocaleScope extends InheritedWidget {
  const KpLocaleScope({
    super.key,
    required this.code,
    required this.onChanged,
    required super.child,
  });
  final String code;
  final ValueChanged<String> onChanged;
  static KpLocaleScope? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<KpLocaleScope>();
  @override
  bool updateShouldNotify(KpLocaleScope oldWidget) => oldWidget.code != code;
}

String kpText(
  BuildContext context,
  String key, [
  Map<String, Object?> values = const {},
]) => kpRender(KpLocaleScope.maybeOf(context)?.code ?? 'en', key, values);

/// Only for known presentation labels. Do not pass identifiers, prices or user
/// data through this lookup. Unknown labels intentionally retain source English.
String kpLabel(BuildContext context, String sourceEnglish) {
  final key = kpEnglishKeys[sourceEnglish];
  return key == null ? sourceEnglish : kpText(context, key);
}

class KpLanguageMenu extends StatelessWidget {
  const KpLanguageMenu({super.key});
  @override
  Widget build(BuildContext context) {
    final scope = KpLocaleScope.maybeOf(context);
    final code = scope?.code ?? 'en';
    return PopupMenuButton<String>(
      key: const ValueKey('kp-language-menu'),
      tooltip: kpText(context, 'language'),
      initialValue: code,
      icon: const Icon(Icons.language),
      onSelected: scope?.onChanged,
      itemBuilder: (_) => [
        for (final entry in kpLocaleMeta.entries)
          PopupMenuItem<String>(
            key: ValueKey('kp-locale-' + entry.key),
            value: entry.key,
            enabled: kpLocaleSelectable(entry.key),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  entry.value['native']! + ' · ' + entry.value['name']!,
                  textDirection: kpRightToLeft(entry.key)
                      ? TextDirection.rtl
                      : TextDirection.ltr,
                ),
                Text(
                  entry.key == 'en'
                      ? 'English'
                      : kpLocaleSelectable(entry.key)
                      ? 'Partial translation · ' +
                            entry.value['translated_key_count']! +
                            ' labels, remaining text in English'
                      : 'Not available yet',
                  style: Theme.of(context).textTheme.labelSmall,
                ),
              ],
            ),
          ),
      ],
    );
  }
}
