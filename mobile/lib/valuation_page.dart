import 'package:material_ui/material_ui.dart';

import 'kp_locale.dart';

import 'dialog_route.dart';
import 'shop_api.dart' as shop;

/// Admin-only reconciled valuation scope. This is not a complete ledger.
class ValuationPage extends StatefulWidget {
  const ValuationPage({super.key, required this.api});
  final shop.ShopApi api;
  @override
  State<ValuationPage> createState() => _ValuationPageState();
}

class _ValuationPageState extends State<ValuationPage> {
  late Future<shop.Row> report;
  @override
  void initState() {
    super.initState();
    report = fetch();
  }

  Future<shop.Row> fetch() async =>
      shop.row(await widget.api.call('valuationReport'));
  void refresh() {
    setState(() {
      report = fetch();
    });
  }

  Future<void> open(shop.Row product) async {
    final unit = TextEditingController(text: '0.00'),
        reason = TextEditingController();
    bool busy = false;
    String? error;
    try {
      final saved = await showManagedDialog<bool>(
        context: context,
        builder: (c) => StatefulBuilder(
          builder: (c, update) => PopScope(
            canPop: !busy,
            child: AlertDialog(
              title: Text('Review opening value: ${product['sku']}'),
              content: SingleChildScrollView(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text('Observed quantity: ${product['quantity']} units'),
                    const Text(
                      'Enter a separately reviewed current unit cost. This starts a moving-average value pool now; historical amounts are not inferred or backfilled.',
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      key: const Key('opening-unit-cost'),
                      controller: unit,
                      enabled: !busy,
                      keyboardType: const TextInputType.numberWithOptions(
                        decimal: true,
                      ),
                      decoration: const InputDecoration(
                        labelText: 'Reviewed unit cost (₹)',
                      ),
                    ),
                    const SizedBox(height: 8),
                    TextField(
                      key: const Key('opening-reason'),
                      controller: reason,
                      enabled: !busy,
                      decoration: InputDecoration(
                        labelText: kpLabel(context, 'Review evidence / reason'),
                      ),
                    ),
                    if (error != null)
                      Text(
                        error!,
                        style: TextStyle(color: Theme.of(c).colorScheme.error),
                      ),
                  ],
                ),
              ),
              actions: [
                TextButton(
                  onPressed: busy ? null : () => Navigator.pop(c, false),
                  child: Text(kpLabel(context, 'Cancel')),
                ),
                FilledButton(
                  onPressed: busy
                      ? null
                      : () async {
                          try {
                            final price = shop.paise(unit.text),
                                qty = product['quantity'] as int;
                            if (reason.text.trim().length < 8)
                              throw const FormatException(
                                'Enter a reviewed opening reason (8+ characters).',
                              );
                            if (qty == 0 && price != 0)
                              throw const FormatException(
                                'Empty stock cannot have an opening value.',
                              );
                            final confirmed = await showDialog<bool>(
                              context: c,
                              builder: (inner) => AlertDialog(
                                title: const Text(
                                  'Confirm current opening value',
                                ),
                                content: Text(
                                  '$qty units × ${shop.money(price)} = ${shop.money(qty * price)}. This is a reviewed opening entry, not a purchase or historic profit adjustment.',
                                ),
                                actions: [
                                  TextButton(
                                    onPressed: () =>
                                        Navigator.pop(inner, false),
                                    child: Text(kpLabel(context, 'Cancel')),
                                  ),
                                  FilledButton(
                                    onPressed: () => Navigator.pop(inner, true),
                                    child: Text(kpLabel(context, 'Confirm opening')),
                                  ),
                                ],
                              ),
                            );
                            if (confirmed != true || !c.mounted) return;
                            update(() {
                              busy = true;
                              error = null;
                            });
                            await widget.api.call('openValuation', {
                              'id': product['id'],
                              'expected_stock': qty,
                              'unit_cost_paise': price,
                              'reason': reason.text,
                            });
                            if (c.mounted) {
                              update(() => busy = false);
                              Navigator.pop(c, true);
                            }
                          } catch (e) {
                            if (c.mounted)
                              update(() {
                                busy = false;
                                error = shop.messageFor(e);
                              });
                          }
                        },
                  child: Text(kpLabel(context, busy ? 'Saving…' : 'Review opening value')),
                ),
              ],
            ),
          ),
        ),
      );
      if (saved == true && mounted) refresh();
    } finally {
      unit.dispose();
      reason.dispose();
    }
  }

  Widget metric(String label, int value) => Card(
    child: ListTile(
      title: Text(label),
      trailing: Text(
        shop.money(value),
        style: Theme.of(context).textTheme.titleMedium,
      ),
    ),
  );
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(kpLabel(context, 'Inventory valuation')),
      actions: [
        IconButton(
          tooltip: kpLabel(context, 'Refresh valuation'),
          onPressed: refresh,
          icon: const Icon(Icons.refresh),
        ),
      ],
    ),
    body: FutureBuilder<shop.Row>(
      future: report,
      builder: (c, snapshot) {
        if (snapshot.connectionState != ConnectionState.done)
          return const Center(child: CircularProgressIndicator());
        if (snapshot.hasError)
          return Center(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(kpLabel(context, shop.messageFor(snapshot.error!))),
                TextButton(
                  onPressed: refresh,
                  child: Text(kpLabel(context, 'Retry')),
                ),
              ],
            ),
          );
        final data = snapshot.data!;
        return ListView(
          padding: const EdgeInsets.all(12),
          children: [
            const Text(
              'Moving average • Admin reviewed • no historical backfill. Values below cover eligible, reconciled stock only. Not a general ledger, tax filing or profit statement.',
            ),
            const SizedBox(height: 10),
            metric(
              'Verified valued stock',
              data['valued_inventory_paise'] as int,
            ),
            Text(
              '${data['valued_products']} valued products • ${data['valued_units']} units; ${data['unvalued_products']} unvalued products • ${data['unvalued_units']} units.',
            ),
            Text(
              '${data['unvalued_sale_lines']} unvalued/legacy sale lines; ${data['unvalued_purchases']} unvalued/legacy purchases.',
            ),
            metric(
              'Explicit opening value',
              data['opening_value_paise'] as int,
            ),
            metric(
              'Linked purchase cost (not duplicate posting)',
              data['linked_purchase_paise'] as int,
            ),
            metric('Known cost of goods sold', data['known_cogs_paise'] as int),
            metric(
              'Original cost restored by returns',
              data['known_return_cost_paise'] as int,
            ),
            metric('Known net COGS', data['known_net_cogs_paise'] as int),
            Card(
              child: ListTile(
                title: const Text('Net reviewed valuation adjustments'),
                trailing: Text(
                  '${(data['valuation_adjustment_paise'] as int) < 0 ? '-' : ''}${shop.money((data['valuation_adjustment_paise'] as int).abs())}',
                ),
              ),
            ),
            const Divider(),
            for (final item in shop.rows(data['items']))
              Card(
                child: ListTile(
                  title: Text('${item['sku']} • ${item['name']}'),
                  subtitle: Text(
                    '${item['quantity']} units • ${item['valuation_status'] == 'VALUED' ? shop.money(item['value_paise'] as int) : 'Unvalued: cost unknown'}',
                  ),
                  trailing: item['valuation_status'] == 'VALUED'
                      ? null
                      : TextButton(
                          onPressed: () => open(item),
                          child: const Text('Open value'),
                        ),
                ),
              ),
          ],
        );
      },
    ),
  );
}
