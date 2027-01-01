import 'package:flutter/services.dart';

typedef Row = Map<String, Object?>;

abstract interface class ShopApi {
  Future<Object?> call(String method, [Row args = const {}]);
}

class NativeShopApi implements ShopApi {
  static const _channel = MethodChannel('com.kanakkupillai.mobile/shop');
  void setPrivacyListener(void Function()? listener) {
    _channel.setMethodCallHandler(listener == null ? null : (call) async {
      if (call.method == 'workspaceLocked') listener();
    });
  }
  @override
  Future<Object?> call(String method, [Row args = const {}]) =>
      _channel.invokeMethod<Object?>(method, args);
}

Row row(Object? value) => Map<String, Object?>.from(value as Map);
List<Row> rows(Object? value) =>
    (value as List).map<Row>((value) => row(value)).toList();

String messageFor(Object error) => error is PlatformException
    ? error.message ?? 'Operation failed safely.'
    : error is FormatException
    ? error.message
    : 'Operation failed. Please retry.';

String money(int paise) =>
    '₹${paise ~/ 100}.${(paise % 100).toString().padLeft(2, '0')}';

int whole(
  String input, {
  required String label,
  int min = 0,
  int max = 1000000,
}) {
  final value = int.tryParse(input.trim());
  if (value == null || value < min || value > max) {
    throw FormatException(
      '$label must be a whole number between $min and $max.',
    );
  }
  return value;
}

int paise(String input) {
  final match = RegExp(r'^(\d{1,8})(?:\.(\d{1,2}))?$').firstMatch(input.trim());
  if (match == null)
    throw const FormatException('Enter a price with up to two decimal places.');
  final value =
      int.parse(match[1]!) * 100 + int.parse((match[2] ?? '').padRight(2, '0'));
  if (value > 1000000000)
    throw const FormatException('Price exceeds supported limit.');
  return value;
}

String roleLabel(String value) => switch (value) {
  'ADMIN' => 'Admin',
  'STOCK_MANAGER' => 'Stock Manager',
  'CASHIER' => 'Cashier',
  _ => 'Unknown',
};
