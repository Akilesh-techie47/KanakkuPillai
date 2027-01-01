import 'dart:math';

import 'package:material_ui/material_ui.dart';

import 'kp_locale.dart';

import 'shop_api.dart' as shop;
import 'dialog_route.dart';

typedef PurchaseData = ({
  List<shop.Row> suppliers,
  List<shop.Row> products,
  List<shop.Row> purchases,
});

/// The M2 purchase module is deliberately Admin-only in the native service and UI.
/// It supports one paid/free stock-in line, cash only, no taxes/discounts.
class PurchasePage extends StatefulWidget {
  const PurchasePage({super.key, required this.api});
  final shop.ShopApi api;
  @override
  State<PurchasePage> createState() => _PurchasePageState();
}

class _PurchasePageState extends State<PurchasePage> {
  late Future<PurchaseData> load;
  Future<PurchaseData> fetch() async => (
    suppliers: shop.rows(await widget.api.call('suppliers')),
    products: shop.rows(await widget.api.call('products')),
    purchases: shop.rows(await widget.api.call('purchases')),
  );
  @override
  void initState() {
    super.initState();
    load = fetch();
  }

  void refresh() {
    setState(() {
      load = fetch();
    });
  }

  void toast(Object e) {
    if (mounted)
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(kpLabel(context, shop.messageFor(e)))));
  }

  Future<void> addSupplier() async {
    final code = TextEditingController(), name = TextEditingController();
    bool busy = false;
    String? error;
    try {
      final saved = await showManagedDialog<bool>(
        context: context,
        barrierDismissible: false,
        builder: (c) => StatefulBuilder(
          builder: (c, update) => PopScope(
            canPop: !busy,
            child: AlertDialog(
              title: Text(kpLabel(context, 'New supplier')),
              content: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    TextField(
                      controller: code,
                      enabled: !busy,
                      decoration: InputDecoration(
                        labelText: kpLabel(context, 'Supplier code'),
                      ),
                    ),
                    const SizedBox(height: 10),
                    TextField(
                      controller: name,
                      enabled: !busy,
                      decoration: InputDecoration(
                        labelText: kpLabel(context, 'Supplier name'),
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
                          update(() {
                            busy = true;
                            error = null;
                          });
                          try {
                            await widget.api.call('createSupplier', {
                              'code': code.text,
                              'name': name.text,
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
                  child: Text(kpLabel(context, busy ? 'Saving…' : 'Save supplier')),
                ),
              ],
            ),
          ),
        ),
      );
      if (saved == true && mounted) refresh();
    } finally {
      code.dispose();
      name.dispose();
    }
  }

  String requestId() {
    final random = Random.secure();
    return List.generate(
      16,
      (_) => random.nextInt(256).toRadixString(16).padLeft(2, '0'),
    ).join();
  }

  Future<void> newPurchase(PurchaseData data) async {
    final suppliers = data.suppliers.where((x) => x['active'] == 1).toList();
    if (suppliers.isEmpty || data.products.isEmpty) {
      toast(
        const FormatException('Create an active supplier and product first.'),
      );
      return;
    }
    var supplierId = suppliers.first['id'] as int;
    var productId = data.products.first['id'] as int;
    final invoice = TextEditingController(),
        quantity = TextEditingController(text: '1'),
        free = TextEditingController(text: '0'),
        cost = TextEditingController(text: '0.00');
    String? error;
    shop.Row? pending;
    bool busy = false;
    try {
      final result = await showManagedDialog<shop.Row>(
        context: context,
        barrierDismissible: false,
        builder: (c) => StatefulBuilder(
          builder: (c, update) {
            final p = data.products.firstWhere((x) => x['id'] == productId);
            return PopScope(
              canPop: !busy,
              child: AlertDialog(
                title: const Text('Receive cash purchase'),
                content: SizedBox(
                  width: 420,
                  child: SingleChildScrollView(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Text(
                          'Single product, cash paid, no GST or discount. Not a tax invoice.',
                        ),
                        const SizedBox(height: 8),
                        Text(kpLabel(context, 'Supplier')),
                        DropdownButton<int>(
                          key: const Key('purchase-supplier'),
                          isExpanded: true,
                          value: supplierId,
                          items: [
                            for (final x in suppliers)
                              DropdownMenuItem(
                                value: x['id'] as int,
                                child: Text(
                                  '${x['code']} • ${x['name']}',
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                          ],
                          onChanged: busy || pending != null
                              ? null
                              : (v) {
                                  if (v != null) update(() => supplierId = v);
                                },
                        ),
                        const SizedBox(height: 8),
                        Text(kpLabel(context, 'Product')),
                        DropdownButton<int>(
                          key: const Key('purchase-product'),
                          isExpanded: true,
                          value: productId,
                          items: [
                            for (final x in data.products)
                              DropdownMenuItem(
                                value: x['id'] as int,
                                child: Text(
                                  '${x['sku']} • ${x['name']}',
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                          ],
                          onChanged: busy || pending != null
                              ? null
                              : (v) {
                                  if (v != null) update(() => productId = v);
                                },
                        ),
                        Text('Current stock at review: ${p['quantity']}'),
                        const SizedBox(height: 8),
                        for (final f in [
                          ('Invoice reference', invoice, false),
                          ('Paid quantity', quantity, true),
                          ('Free quantity', free, true),
                          ('Unit cost (₹)', cost, true),
                        ])
                          Padding(
                            padding: const EdgeInsets.only(bottom: 8),
                            child: TextField(
                              key: ValueKey(f.$1),
                              controller: f.$2,
                              enabled: !busy && pending == null,
                              keyboardType: f.$3
                                  ? const TextInputType.numberWithOptions(
                                      decimal: true,
                                    )
                                  : TextInputType.text,
                              decoration: InputDecoration(
                                labelText: kpLabel(context, f.$1),
                              ),
                            ),
                          ),
                        if (error != null)
                          Text(
                            error!,
                            style: TextStyle(
                              color: Theme.of(c).colorScheme.error,
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
                actions: [
                  TextButton(
                    onPressed: busy
                        ? null
                        : () async {
                            if (pending != null) {
                              final confirm = await showDialog<bool>(
                                context: c,
                                builder: (inner) => AlertDialog(
                                  title: const Text('Close pending purchase?'),
                                  content: const Text(
                                    'Review purchase history before attempting a new purchase. The same supplier invoice cannot be recorded twice.',
                                  ),
                                  actions: [
                                    TextButton(
                                      onPressed: () =>
                                          Navigator.pop(inner, false),
                                      child: Text(kpLabel(context, 'Keep')),
                                    ),
                                    TextButton(
                                      onPressed: () =>
                                          Navigator.pop(inner, true),
                                      child: const Text('Close and review'),
                                    ),
                                  ],
                                ),
                              );
                              if (confirm != true) return;
                            }
                            if (c.mounted) Navigator.pop(c);
                          },
                    child: Text(
                      pending == null ? 'Cancel' : 'Close and review',
                    ),
                  ),
                  FilledButton(
                    onPressed: busy
                        ? null
                        : () async {
                            try {
                              if (pending == null) {
                                final paid = shop.whole(
                                  quantity.text,
                                  label: 'Paid quantity',
                                  min: 1,
                                );
                                final bonus = shop.whole(
                                  free.text,
                                  label: 'Free quantity',
                                );
                                final unit = shop.paise(cost.text);
                                if (unit <= 0)
                                  throw const FormatException(
                                    'Unit cost must be positive.',
                                  );
                                if (invoice.text.trim().isEmpty)
                                  throw const FormatException(
                                    'Invoice reference is required.',
                                  );
                                pending = {
                                  'supplier_id': supplierId,
                                  'product_id': productId,
                                  'quantity': paid,
                                  'free_qty': bonus,
                                  'unit_paise': unit,
                                  'expected_stock': p['quantity'],
                                  'invoice_ref': invoice.text,
                                  'request': requestId(),
                                  'payment_mode': 'CASH',
                                  'tax_paise': 0,
                                  'discount_paise': 0,
                                };
                              }
                              update(() {
                                busy = true;
                                error = null;
                              });
                              final receipt = shop.row(
                                await widget.api.call('purchase', pending!),
                              );
                              if (c.mounted) {
                                update(() => busy = false);
                                Navigator.pop(c, receipt);
                              }
                            } catch (e) {
                              if (c.mounted)
                                update(() {
                                  busy = false;
                                  error = shop.messageFor(e);
                                });
                            }
                          },
                    child: Text(
                      busy
                          ? 'Recording…'
                          : pending == null
                          ? 'Record purchase'
                          : 'Retry same purchase',
                    ),
                  ),
                ],
              ),
            );
          },
        ),
      );
      if (mounted) {
        refresh();
        if (result != null) await showReceipt(result);
      }
    } finally {
      for (final c in [invoice, quantity, free, cost]) c.dispose();
    }
  }

  Future<void> showReceipt(shop.Row receipt) => showDialog<void>(
    context: context,
    builder: (c) => AlertDialog(
      title: Text(kpText(context, 'purchase_id', {'id': receipt['id']})),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text('${receipt['supplier_name']} • ${receipt['invoice_ref']}'),
            Text('${receipt['sku']} • ${receipt['product_name']}'),
            Text('Paid: ${receipt['quantity']} • Free: ${receipt['free_qty']}'),
            Text('Stock: ${receipt['before_qty']} → ${receipt['after_qty']}'),
            Text(kpText(context, 'unit_cost', {'amount': shop.money(receipt['unit_paise'] as int)})),
            const Divider(),
            Text(
              'Amount paid: ${shop.money(receipt['total_paise'] as int)}',
              style: Theme.of(c).textTheme.titleLarge,
            ),
            Text(
              'Purchase posting: Inventory Dr ${shop.money(receipt['debit_inventory_paise'] as int)} / Cash Cr ${shop.money(receipt['credit_cash_paise'] as int)}',
            ),
            const SizedBox(height: 6),
            const Text(
              'Purchase-specific entry only. No complete cash balance, GST, or general accounting.',
            ),
            if (receipt['valuation_status'] != null)
              Text('Inventory valuation: ${receipt['valuation_status']}'),
            if (receipt['valuation_added_paise'] is int)
              Text(
                'Linked purchase cost: ${shop.money(receipt['valuation_added_paise'] as int)}',
              ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(c),
          child: Text(kpLabel(context, 'Done')),
        ),
      ],
    ),
  );
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.all(12),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                kpLabel(context, 'Purchases'),
                style: Theme.of(context).textTheme.titleLarge,
              ),
            ),
            IconButton(
              tooltip: kpLabel(context, 'Refresh purchases'),
              onPressed: refresh,
              icon: const Icon(Icons.refresh),
            ),
            IconButton(
              tooltip: kpLabel(context, 'Add supplier'),
              onPressed: addSupplier,
              icon: const Icon(Icons.person_add_alt),
            ),
          ],
        ),
        const Text('Cash stock-in • Admin only'),
        Expanded(
          child: FutureBuilder<PurchaseData>(
            future: load,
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
                children: [
                  FilledButton.icon(
                    onPressed: () => newPurchase(data),
                    icon: const Icon(Icons.add_shopping_cart),
                    label: Text(kpLabel(context, 'New purchase')),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'Suppliers (${data.suppliers.length})',
                    style: Theme.of(c).textTheme.titleMedium,
                  ),
                  if (data.suppliers.isEmpty)
                    Text(kpLabel(context, 'No suppliers yet.')),
                  for (final x in data.suppliers)
                    ListTile(
                      title: Text(x['name'] as String),
                      subtitle: Text(
                        '${x['code']}${x['active'] == 1 ? '' : ' • inactive'}',
                      ),
                    ),
                  const Divider(),
                  Text(
                    'Recent purchases',
                    style: Theme.of(c).textTheme.titleMedium,
                  ),
                  if (data.purchases.isEmpty)
                    Text(kpLabel(context, 'No purchases yet.')),
                  for (final x in data.purchases)
                    Card(
                      child: ListTile(
                        title: Text(
                          '${x['supplier_name']} • ${x['invoice_ref']}',
                        ),
                        subtitle: Text(
                          '${x['product_name']} • ${shop.money(x['total_paise'] as int)}',
                        ),
                        onTap: () async {
                          try {
                            final receipt = shop.row(
                              await widget.api.call('purchaseReceipt', {
                                'id': x['id'],
                              }),
                            );
                            if (mounted) await showReceipt(receipt);
                          } catch (e) {
                            toast(e);
                          }
                        },
                      ),
                    ),
                ],
              );
            },
          ),
        ),
      ],
    ),
  );
}
