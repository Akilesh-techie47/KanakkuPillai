import 'package:material_ui/material_ui.dart';

import 'invoice_history.dart';

const businessDomains = <String, String>{
  'purchases': 'Purchases and returns',
  'suppliers': 'Suppliers and payments',
  'customers': 'Customers and receipts',
  'stock': 'Stock and lots',
  'expenses': 'Expenses',
  'income': 'Other income',
  'bank': 'Bank transactions',
  'closings': 'Saved daily closings',
  'services': 'Service jobs',
  'recharge': 'Recharge',
  'xerox': 'Xerox',
  'damage': 'Damage',
  'sales-orders': 'Sales orders',
  'purchase-orders': 'Purchase orders',
  'purchase-tax': 'Purchase GST review',
};

class BusinessBrowser extends StatelessWidget {
  const BusinessBrowser({super.key, required this.request});
  final InvoiceRequest request;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Business records')),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      const Text('Owner views · read only'),
      for (final domain in businessDomains.entries)
        Card(child: ListTile(
          title: Text(domain.value), trailing: const Icon(Icons.chevron_right),
          onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
            builder: (_) => BusinessRecords(request: request, domain: domain.key),
          )),
        )),
    ]),
  );
}

class BusinessRecords extends StatefulWidget {
  const BusinessRecords({super.key, required this.request, required this.domain,
    this.parent});
  final InvoiceRequest request;
  final String domain;
  final int? parent;

  @override
  State<BusinessRecords> createState() => _BusinessRecordsState();
}

class _BusinessRecordsState extends State<BusinessRecords> {
  final search = TextEditingController();
  final rows = <Map>[];
  int? next;
  String scope = '';
  String captured = '';
  String message = '';
  bool busy = false;

  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  void dispose() {
    search.dispose();
    super.dispose();
  }

  Future<void> load({bool more = false}) async {
    if (busy) return;
    setState(() {
      busy = true;
      message = '';
      if (!more) {
        rows.clear();
        next = null;
        captured = '';
      }
    });
    try {
      final query = Uri(queryParameters: {
        if (widget.parent == null) 'q': search.text.trim(),
        'limit': '25',
        if (more && next != null) 'before': '$next',
      }).query;
      final parent = widget.parent == null ? '' : '/${widget.parent}/entries';
      final data = await widget.request('GET', '/business/${widget.domain}$parent?$query');
      final page = (data['rows'] as List).cast<Map>();
      if (mounted) {
        setState(() {
          rows.addAll(page);
          next = data['next_before'] as int?;
          scope = data['scope'] as String? ?? 'Stored detail records.';
          captured = data['captured_at'] as String;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() => message = 'Records unavailable. Displayed pages may be stale.');
      }
    } finally {
      if (mounted) {
        setState(() => busy = false);
      }
    }
  }

  bool get drill => widget.parent == null &&
      const ['purchases', 'stock', 'customers', 'suppliers', 'services',
        'sales-orders', 'purchase-orders'].contains(widget.domain);

  String title(Map row) => '${row['name'] ?? row['product_name'] ?? row['supplier_name'] ??
      row['label'] ?? row['service_name'] ?? row['provider'] ?? row['day'] ??
      row['category'] ?? row['stage'] ?? row['date'] ?? row['id']}';

  String fieldText(String key, Object? value) {
    if (value == null) return 'Unknown';
    if (key == 'discount' && widget.domain == 'purchases') return '$value%';
    if (const {'central', 'state', 'integrated'}.contains(key) && value is num) {
      return '₹${(value / 100).toStringAsFixed(2)}';
    }
    if (key.endsWith('_paise') && value is num) {
      return '₹${(value / 100).toStringAsFixed(2)}';
    }
    if (const {
      'amount', 'total_amount', 'returned_amount', 'purchase_price',
      'refund_amount', 'loss_amount', 'subtotal', 'rate', 'commission', 'advance', 'unit_price',
      'opening_cash', 'cash_in', 'cash_out', 'expected_cash', 'counted_cash', 'difference',
    }.contains(key) && value is num) {
      return '₹${value.toStringAsFixed(2)}';
    }
    if (key == 'locked') return value == 1 ? 'Locked' : 'Open';
    if (key == 'closed') return value == 1 ? 'Closed' : 'Open';
    if (value is List) return value.isEmpty ? 'None' : value.join(', ');
    return '$value';
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(widget.parent == null
        ? businessDomains[widget.domain] ?? widget.domain : 'Record details')),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      if (widget.parent == null) ...[
        TextField(controller: search, enabled: !busy, onSubmitted: (_) => load(),
            decoration: const InputDecoration(labelText: 'Search records')),
        OutlinedButton(onPressed: busy ? null : () => load(), child: const Text('Search / refresh')),
      ],
      if (scope.isNotEmpty) Text(scope),
      if (captured.isNotEmpty) Text('Last page captured $captured'),
      if (message.isNotEmpty) Text(message),
      if (busy) const LinearProgressIndicator(),
      if (!busy && rows.isEmpty && message.isEmpty) const Text('No matching records.'),
      for (final row in rows)
        Card(child: ListTile(
          title: Text(title(row)),
          subtitle: Text([
            for (final field in row.entries)
              if (field.key != 'id')
                '${field.key.replaceAll('_', ' ')} · ${fieldText(field.key as String, field.value)}',
            if (row['tracking_mode'] != null && row['quantity'] != row['lot_quantity'])
              'Stock and lot totals disagree',
          ].join('\n')),
          trailing: drill ? const Icon(Icons.chevron_right) : null,
          onTap: !drill || busy ? null : () => Navigator.of(context).push(MaterialPageRoute<void>(
            builder: (_) => BusinessRecords(request: widget.request, domain: widget.domain,
                parent: row['id'] as int),
          )),
        )),
      if (next != null)
        OutlinedButton(onPressed: busy ? null : () => load(more: true), child: const Text('Load more')),
    ]),
  );
}
