import 'dart:convert';
import 'dart:io';
import '../lib/kp_locale_core.dart';
import '../lib/kp_locale_data.dart';
void main(){
  var checks=0;
  void check(bool v,String m){if(!v)throw StateError(m); checks++;}
  final cat=jsonDecode(File('docs/locale_catalog.json').readAsStringSync()) as Map;
  final loc=cat['locales'] as Map;
  check(loc.length==23 && kpLocaleMeta.length==23,'catalogue count');
  check(kpEnglish.length==109,'key count');
  check(kpEnglish.keys.every((k)=>kpEnglishKeys[kpEnglish[k]]==k),'key reverse mapping');
  final regex=RegExp(r'\{([a-zA-Z_][a-zA-Z_0-9]*)\}');
  for(final e in loc.entries){
    final code=e.key as String; final meta=e.value as Map;
    final values=Map<String,String>.from(meta['translations'] as Map);
    check(values.length==kpTranslations[code]!.length,'translation count');
    check(values.entries.every((p)=>kpTranslations[code]![p.key]==p.value),'JSON parity');
    check(kpLocaleSelectable(code)==(meta['preview_enabled']==true),'selectable');
    check(kpRightToLeft(code)==(meta['direction']=='rtl'),'direction');
    for(final key in kpEnglish.keys){
      final actual=kpRender(code,key);
      final expected=kpTranslations[kpLocaleOrEnglish(code)]?[key]??kpEnglish[key]!;
      check(actual==expected,'fallback '+code+':'+key);
      final names=regex.allMatches(kpEnglish[key]!).map((m)=>m[1]!).toSet();
      final vals={for(final n in names)n:'123.45-ABC'};
      if(names.isNotEmpty){
        final want=expected.replaceAllMapped(regex,(m)=>kpRightToLeft(kpLocaleOrEnglish(code))?'\u2068'+vals[m[1]]!+'\u2069':vals[m[1]]!);
        check(kpRender(code,key,vals)==want,'placeholder and RTL '+code+':'+key);
      }
    }
  }
  check(kpRender('unknown','cancel')=='Cancel','unsupported fallback');
  check(kpRender('brx','save')=='Save','catalog-only fallback');
  check(kpRender('ur','quoted_total',{'amount':'₹123.45'}).contains('\u2068₹123.45\u2069'),'actual RTL monetary input retained');
  check(kpRender('ta','quoted_total',{'amount':'₹123.45'}).endsWith('₹123.45'),'LTR monetary input retained');
  print(jsonEncode({'status':'passed','checks':checks,'scope':'pure Dart, no Flutter runtime'}));
}