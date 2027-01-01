import 'kp_locale_data.dart';

/// Offline presentation language only; business values/IDs and API calls are unchanged.
bool kpLocaleSelectable(String code) =>
    (kpTranslations[code]?.isNotEmpty ?? false);
String kpLocaleOrEnglish(String? code) =>
    code != null && kpLocaleSelectable(code) ? code : 'en';
bool kpRightToLeft(String code) => kpLocaleMeta[code]?['direction'] == 'rtl';

String kpRender(
  String code,
  String key, [
  Map<String, Object?> values = const {},
]) {
  final locale = kpLocaleOrEnglish(code);
  final text = kpTranslations[locale]?[key] ?? kpEnglish[key] ?? key;
  return text.replaceAllMapped(RegExp(r'\{([a-zA-Z_][a-zA-Z_0-9]*)\}'), (
    match,
  ) {
    final value = values[match[1]];
    if (value == null) return match[0]!;
    // Isolate dynamic IDs and money from surrounding RTL text. Never change DB data.
    return kpRightToLeft(locale) ? '\u2068$value\u2069' : '$value';
  });
}
