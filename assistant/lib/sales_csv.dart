/// Daily aggregates only. Imported files never write to the shop.
const _header = 'day,documents,revenue,profit';

String exportSalesCsv(List rows) {
  final lines = <String>[_header];
  for (final row in rows) {
    final day = '${row['day']}';
    final documents = '${row['documents']}';
    final revenue = '${row['revenue']}';
    final profit = '${row['profit']}';
    final line = '$day,$documents,$revenue,$profit';
    _parseRow(line);
    lines.add(line);
  }
  return '${lines.join('\n')}\n';
}

List<Map<String, Object>> importSalesCsv(String csv) {
  if (csv.length > 1024 * 1024) throw const FormatException('File too large');
  final lines = csv.replaceFirst('\uFEFF', '').split(RegExp(r'\r?\n'));
  while (lines.isNotEmpty && lines.last.isEmpty) {
    lines.removeLast();
  }
  if (lines.length < 2 || lines.length > 10001 || lines.first != _header) {
    throw const FormatException('Expected daily sales CSV');
  }
  final seen = <String>{};
  return [
    for (final line in lines.skip(1))
      _uniqueRow(line, seen),
  ];
}

Map<String, Object> _uniqueRow(String line, Set<String> seen) {
  final row = _parseRow(line);
  if (!seen.add(row['day'] as String)) throw const FormatException('Duplicate day');
  return row;
}

Map<String, Object> _parseRow(String line) {
  final fields = line.split(',');
  if (fields.length != 4 ||
      !RegExp(r'^\d{4}-\d{2}-\d{2}$').hasMatch(fields[0]) ||
      !RegExp(r'^\d{1,9}$').hasMatch(fields[1]) ||
      !RegExp(r'^-?\d{1,12}(\.\d{1,6})?$').hasMatch(fields[2]) ||
      !RegExp(r'^-?\d{1,12}(\.\d{1,6})?$').hasMatch(fields[3])) {
    throw const FormatException('Invalid sales row');
  }
  final date = DateTime.tryParse(fields[0]);
  if (date == null || date.toIso8601String().substring(0, 10) != fields[0]) {
    throw const FormatException('Invalid date');
  }
  return {
    'day': fields[0],
    'documents': int.parse(fields[1]),
    'revenue': double.parse(fields[2]),
    'profit': double.parse(fields[3]),
  };
}
