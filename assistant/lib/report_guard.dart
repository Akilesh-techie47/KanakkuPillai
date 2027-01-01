/// Check the entire snapshot before replacing the last usable report.
/// LAN responses have no revision. Cloud revisions are scoped to a session.
Map checkedReport(Map next, Map? previous) {
  final revision = next['revision'];
  final prior = previous?['revision'];
  final shop = previous?['shop_id'];
  if (shop != null && next['shop_id'] != shop) {
    throw const FormatException('Unexpected shop');
  }
  if (next.containsKey('revision') || prior != null) {
    if (revision is! int ||
        revision < 0 ||
        (prior is int && revision < prior)) {
      throw const FormatException('Unexpected revision');
    }
    if (revision == 0) {
      if (!next.containsKey('payload') || next['payload'] != null) {
        throw const FormatException('Invalid empty report');
      }
      return next;
    }
  }
  final payload = next['payload'];
  if (payload is! Map ||
      payload['products'] is! List ||
      payload['sales'] is! List) {
    throw const FormatException('Incomplete report');
  }
  bool finite(Object? value) => value is num && value.isFinite;
  for (final row in payload['products']) {
    if (row is! Map || row['name'] is! String || !finite(row['quantity'])) {
      throw const FormatException('Invalid product');
    }
  }
  for (final row in payload['sales']) {
    if (row is! Map ||
        row['day'] is! String ||
        !finite(row['profit']) ||
        !finite(row['revenue'])) {
      throw const FormatException('Invalid sale');
    }
  }
  return next;
}

/// A paired report is accepted only under the new revocable Windows grant.
/// Server-side expiry is authoritative; a local clock is only an extra guard.
Map checkedPairedReport(Map next, Map? previous, int nowSeconds) {
  final expiry = next['grant_expires'];
  if (expiry is! int || expiry <= nowSeconds) {
    throw const FormatException('Current Windows grant required');
  }
  return checkedReport(next, previous);
}
