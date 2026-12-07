import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/theme.dart';
import '../../core/validation/validators.dart';
import '../../data/api.dart';
import '../../data/entities.dart';
import '../../data/providers.dart';
import '../../ui/kit.dart';
import '../../ui/perm.dart';

const productUnits = ['piece', 'bag', 'ton', 'kg', 'meter', 'cubic_meter', 'liter', 'box'];

/// Construction-material shop (admin web: Shop.tsx).
class ShopScreen extends ConsumerStatefulWidget {
  const ShopScreen({super.key});
  @override
  ConsumerState<ShopScreen> createState() => _ShopScreenState();
}

class _ShopScreenState extends ConsumerState<ShopScreen> {
  String _tab = 'products';
  String _search = '';
  bool _lowOnly = false;

  void _refreshAll() {
    ref.invalidate(shopDashboardProvider);
    ref.invalidate(productsProvider);
    ref.invalidate(salesProvider);
    ref.invalidate(purchasesProvider);
    ref.invalidate(suppliersProvider);
    ref.invalidate(customersProvider);
  }

  Future<void> _openOrder(bool isSale) async {
    final saved = await showFormSheet<bool>(context, title: isSale ? 'Record sale' : 'Record purchase', child: OrderForm(isSale: isSale));
    if (saved == true) {
      _refreshAll();
      ref.invalidate(summaryProvider);
      ref.invalidate(accountsProvider);
    }
  }

  @override
  Widget build(BuildContext context) {
    final canCreate = ref.can('shop', 'create');
    final dash = ref.watch(shopDashboardProvider);
    return PageScaffold(
      title: 'Shop',
      subtitle: 'Construction materials',
      showBack: true,
      onRefresh: () async => _refreshAll(),
      floatingActionButton: canCreate
          ? FloatingActionButton.extended(onPressed: () => _openOrder(true), icon: const Icon(Icons.point_of_sale), label: const Text('New sale'))
          : null,
      children: [
        AsyncBlock<ShopDashboard>(
          value: dash,
          onRetry: () => ref.invalidate(shopDashboardProvider),
          builder: (d) => KpiGrid(tiles: [
            KpiTile(label: 'Sales revenue', value: Fmt.money(d.revenue)),
            KpiTile(label: 'Gross profit', value: Fmt.money(d.grossProfit), tone: d.grossProfit >= 0 ? Tone.positive : Tone.negative),
            KpiTile(label: 'Net profit', value: Fmt.money(d.netProfit), tone: d.netProfit >= 0 ? Tone.positive : Tone.negative),
            KpiTile(label: 'Low-stock items', value: '${d.lowStockCount}', tone: d.lowStockCount > 0 ? Tone.warning : Tone.neutral),
          ]),
        ),
        if (canCreate)
          Row(children: [
            Expanded(child: OutlinedButton.icon(onPressed: () => _openOrder(false), icon: const Icon(Icons.local_shipping_outlined), label: const Text('Purchase'))),
            const Gap(8),
            Expanded(
              child: OutlinedButton.icon(
                onPressed: () async {
                  if (await openProductForm(context)) ref.invalidate(productsProvider);
                },
                icon: const Icon(Icons.add_box_outlined),
                label: const Text('Product'),
              ),
            ),
          ]),
        const Gap(10),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(children: [
            for (final t in const [('products', 'Products'), ('sales', 'Sales'), ('purchases', 'Purchases'), ('suppliers', 'Suppliers'), ('customers', 'Customers')])
              Padding(
                padding: const EdgeInsets.only(right: 6),
                child: ChoiceChip(label: Text(t.$2), selected: _tab == t.$1, onSelected: (_) => setState(() => _tab = t.$1)),
              ),
          ]),
        ),
        const Gap(10),
        ..._tabBody(canCreate),
      ],
    );
  }

  List<Widget> _tabBody(bool canCreate) {
    switch (_tab) {
      case 'sales':
        return [_orders(ref.watch(salesProvider), () => ref.invalidate(salesProvider), true)];
      case 'purchases':
        return [_orders(ref.watch(purchasesProvider), () => ref.invalidate(purchasesProvider), false)];
      case 'suppliers':
        return _parties(ref.watch(suppliersProvider), () => ref.invalidate(suppliersProvider), 'supplier', canCreate);
      case 'customers':
        return _parties(ref.watch(customersProvider), () => ref.invalidate(customersProvider), 'customer', canCreate);
      default:
        return _products(canCreate);
    }
  }

  List<Widget> _products(bool canCreate) {
    final canEdit = ref.can('shop', 'update');
    return [
      SearchField(hint: 'Search name or SKU', onChanged: (v) => setState(() => _search = v.trim().toLowerCase())),
      const Gap(6),
      Align(
        alignment: Alignment.centerLeft,
        child: FilterChip(label: const Text('Low stock only'), selected: _lowOnly, onSelected: (v) => setState(() => _lowOnly = v)),
      ),
      const Gap(6),
      AsyncBlock<List<Product>>(
        value: ref.watch(productsProvider),
        onRetry: () => ref.invalidate(productsProvider),
        builder: (all) {
          final list = all.where((p) {
            if (_lowOnly && !p.lowStock) return false;
            if (_search.isEmpty) return true;
            return p.name.toLowerCase().contains(_search) || (p.sku ?? '').toLowerCase().contains(_search);
          }).toList();
          if (list.isEmpty) return const EmptyState(title: 'No products match', icon: Icons.inventory_2_outlined);
          return Card(
            child: Column(children: [
              for (final p in list) ...[
                ListTile(
                  title: Text(p.name, style: const TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: Text('${p.sku ?? 'No SKU'} · Sell ${p.sellingPrice == null ? '—' : Fmt.money(p.sellingPrice!)} · Value ${Fmt.money(p.stockValue)}'),
                  trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
                    Text('${Fmt.number(p.quantity)} ${p.unit}', style: TextStyle(fontWeight: FontWeight.w700, color: p.lowStock ? AppTheme.danger : AppTheme.navy)),
                    if (p.lowStock) const Text('LOW', style: TextStyle(fontSize: 11, color: AppTheme.danger, fontWeight: FontWeight.w700)),
                  ]),
                  onTap: canEdit
                      ? () async {
                          if (await openProductForm(context, product: p)) ref.invalidate(productsProvider);
                        }
                      : null,
                ),
                if (p != list.last) const Divider(height: 1),
              ],
            ]),
          );
        },
      ),
    ];
  }

  Widget _orders(AsyncValue<List<ShopOrder>> value, VoidCallback retry, bool isSale) {
    return AsyncBlock<List<ShopOrder>>(
      value: value,
      onRetry: retry,
      builder: (list) => list.isEmpty
          ? EmptyState(title: isSale ? 'No sales yet' : 'No purchases yet', icon: Icons.receipt_long_outlined)
          : Card(
              child: Column(children: [
                for (final o in list)
                  ListTile(
                    title: Text(o.invoiceNumber, style: const TextStyle(fontWeight: FontWeight.w600)),
                    subtitle: Text('${Fmt.date(o.date)}${o.discount > 0 ? ' · discount ${Fmt.money(o.discount)}' : ''}'),
                    trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
                      Text(Fmt.money(o.total), style: const TextStyle(fontWeight: FontWeight.w700)),
                      StatusPill(o.paymentStatus),
                    ]),
                  ),
              ]),
            ),
    );
  }

  List<Widget> _parties(AsyncValue<List<Party>> value, VoidCallback retry, String kind, bool canCreate) {
    final isSupplier = kind == 'supplier';
    return [
      AsyncBlock<List<Party>>(
        value: value,
        onRetry: retry,
        builder: (list) => list.isEmpty
            ? EmptyState(title: isSupplier ? 'No suppliers yet' : 'No customers yet', icon: Icons.people_outline)
            : Card(
                child: Column(children: [
                  for (final p in list)
                    ListTile(
                      leading: const Icon(Icons.storefront_outlined),
                      title: Text(p.name),
                      subtitle: Text([p.phone, p.email].whereType<String>().where((s) => s.isNotEmpty).join(' · ').ifBlank('No contact details')),
                      trailing: p.outstanding > 0
                          ? Text(Fmt.money(p.outstanding), style: TextStyle(fontWeight: FontWeight.w700, color: isSupplier ? AppTheme.danger : AppTheme.warning))
                          : null,
                    ),
                ]),
              ),
      ),
      if (canCreate)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: OutlinedButton.icon(
            onPressed: () async {
              final saved = await showFormSheet<bool>(context, title: isSupplier ? 'Add supplier' : 'Add customer', child: _PartyForm(isSupplier: isSupplier));
              if (saved == true) retry();
            },
            icon: const Icon(Icons.person_add_alt),
            label: Text(isSupplier ? 'Add supplier' : 'Add customer'),
          ),
        ),
    ];
  }
}

extension on String {
  String ifBlank(String other) => trim().isEmpty ? other : this;
}

Future<bool> openProductForm(BuildContext context, {Product? product}) async {
  final saved = await showFormSheet<bool>(context, title: product == null ? 'Add product' : 'Edit ${product.name}', child: _ProductForm(product: product));
  return saved == true;
}

class _ProductForm extends StatefulWidget {
  final Product? product;
  const _ProductForm({this.product});
  @override
  State<_ProductForm> createState() => _ProductFormState();
}

class _ProductFormState extends State<_ProductForm> {
  final _form = GlobalKey<FormState>();
  late final Product? p = widget.product;
  late final _name = TextEditingController(text: p?.name);
  late final _sku = TextEditingController(text: p?.sku);
  late final _buy = TextEditingController(text: p?.purchasePrice?.toStringAsFixed(2) ?? '');
  late final _sell = TextEditingController(text: p?.sellingPrice?.toStringAsFixed(2) ?? '');
  late final _min = TextEditingController(text: p == null ? '0' : Fmt.number(p!.minStock).replaceAll(',', ''));
  late final _loc = TextEditingController(text: p?.warehouseLocation);
  late String _unit = p?.unit ?? 'piece';
  bool _busy = false;
  String? _error;

  String? _nonNegative(String? v) {
    final d = double.tryParse((v ?? '').trim().replaceAll(',', ''));
    if (d == null) return 'Enter a number';
    if (d < 0) return 'Cannot be negative';
    return null;
  }

  double _n(TextEditingController c) => double.parse(c.text.trim().replaceAll(',', ''));

  Future<void> _save() async {
    if (!_form.currentState!.validate() || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    final body = <String, dynamic>{
      'name': _name.text.trim(),
      'purchase_price': _n(_buy),
      'selling_price': _n(_sell),
      'min_stock_level': _n(_min),
      'warehouse_location': _loc.text.trim().isEmpty ? null : _loc.text.trim(),
    };
    try {
      if (p == null) {
        await Api.post('/shop/products', {...body, 'sku': _sku.text.trim().isEmpty ? null : _sku.text.trim(), 'unit': _unit});
      } else {
        await Api.patch('/shop/products/${p!.id}', body);
      }
      if (mounted) {
        showSnack(context, p == null ? 'Product added' : 'Product updated');
        Navigator.pop(context, true);
      }
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = describeApiError(e);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    const numKb = TextInputType.numberWithOptions(decimal: true);
    return Form(
      key: _form,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        FormErrorBanner(_error),
        FieldGap(TextFormField(controller: _name, maxLength: 150, decoration: const InputDecoration(labelText: 'Name', counterText: ''), validator: (v) => Validators.requiredText(v, field: 'Name'))),
        if (p == null) ...[
          FieldGap(TextFormField(controller: _sku, decoration: const InputDecoration(labelText: 'SKU (optional)'))),
          FieldGap(DropdownButtonFormField<String>(
            initialValue: _unit,
            decoration: const InputDecoration(labelText: 'Unit'),
            items: [for (final u in productUnits) DropdownMenuItem(value: u, child: Text(Fmt.humanize(u)))],
            onChanged: (v) => setState(() => _unit = v!),
          )),
        ],
        FieldGap(TextFormField(controller: _buy, keyboardType: numKb, decoration: const InputDecoration(labelText: 'Purchase price'), validator: _nonNegative)),
        FieldGap(TextFormField(controller: _sell, keyboardType: numKb, decoration: const InputDecoration(labelText: 'Selling price'), validator: _nonNegative)),
        FieldGap(TextFormField(controller: _min, keyboardType: numKb, decoration: const InputDecoration(labelText: 'Low-stock alert level'), validator: _nonNegative)),
        FieldGap(TextFormField(controller: _loc, decoration: const InputDecoration(labelText: 'Warehouse location (optional)'))),
        if (p != null) const Padding(padding: EdgeInsets.only(bottom: 10), child: Text('Stock quantity changes only through purchases and sales.', style: TextStyle(color: AppTheme.text2, fontSize: 12))),
        SubmitButton(label: 'Save', busy: _busy, onPressed: _save),
      ]),
    );
  }
}

class _PartyForm extends StatefulWidget {
  final bool isSupplier;
  const _PartyForm({required this.isSupplier});
  @override
  State<_PartyForm> createState() => _PartyFormState();
}

class _PartyFormState extends State<_PartyForm> {
  final _form = GlobalKey<FormState>();
  final _name = TextEditingController();
  final _phone = TextEditingController();
  final _email = TextEditingController();
  final _address = TextEditingController();
  bool _busy = false;
  String? _error;

  String? _opt(TextEditingController c) => c.text.trim().isEmpty ? null : c.text.trim();

  Future<void> _save() async {
    if (!_form.currentState!.validate() || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await Api.post(widget.isSupplier ? '/shop/suppliers' : '/shop/customers', {
        'name': _name.text.trim(),
        'phone': _opt(_phone),
        'email': _opt(_email),
        'address': _opt(_address),
      });
      if (mounted) {
        showSnack(context, widget.isSupplier ? 'Supplier added' : 'Customer added');
        Navigator.pop(context, true);
      }
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = describeApiError(e);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Form(
      key: _form,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        FormErrorBanner(_error),
        FieldGap(TextFormField(controller: _name, maxLength: 150, decoration: const InputDecoration(labelText: 'Name', counterText: ''), validator: (v) => Validators.requiredText(v, field: 'Name'))),
        FieldGap(TextFormField(controller: _phone, keyboardType: TextInputType.phone, decoration: const InputDecoration(labelText: 'Phone (optional)'))),
        FieldGap(TextFormField(
          controller: _email,
          keyboardType: TextInputType.emailAddress,
          decoration: const InputDecoration(labelText: 'Email (optional)'),
          validator: (v) => (v ?? '').trim().isEmpty || RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]+$').hasMatch(v!.trim()) ? null : 'Enter a valid email',
        )),
        FieldGap(TextFormField(controller: _address, decoration: const InputDecoration(labelText: 'Address (optional)'))),
        SubmitButton(label: 'Save', busy: _busy, onPressed: _save),
      ]),
    );
  }
}

class _Line {
  String? productId;
  final qty = TextEditingController();
  final price = TextEditingController();
}

/// Multi-line sale / purchase form with the same checks as the admin web:
/// stock availability is totalled per product, discount ≤ subtotal, an unpaid
/// purchase needs a supplier, a paid order needs an account.
class OrderForm extends ConsumerStatefulWidget {
  final bool isSale;
  const OrderForm({super.key, required this.isSale});
  @override
  ConsumerState<OrderForm> createState() => _OrderFormState();
}

class _OrderFormState extends ConsumerState<OrderForm> {
  final _invoice = TextEditingController();
  final _discount = TextEditingController(text: '0');
  final _lines = <_Line>[_Line()];
  late String _status = widget.isSale ? 'paid' : 'pending';
  String? _partyId;
  String? _accountId;
  String _date = Fmt.today();
  final _key = Api.newKey();
  bool _busy = false;
  String? _error;

  double _d(TextEditingController c) => double.tryParse(c.text.trim().replaceAll(',', '')) ?? 0;
  double get _subtotal => _lines.fold(0, (s, l) => s + _d(l.qty) * _d(l.price));

  Future<void> _save(Map<String, Product> byId) async {
    if (_busy) return;
    String? err;
    if (_invoice.text.trim().isEmpty) {
      err = 'Invoice number is required';
    } else if (_status == 'paid' && _accountId == null) {
      err = 'Choose the account for this payment';
    } else if (!widget.isSale && _status != 'paid' && _partyId == null) {
      err = 'Choose the supplier you owe for an unpaid purchase';
    }
    final needed = <String, double>{};
    if (err == null) {
      for (var i = 0; i < _lines.length; i++) {
        final l = _lines[i];
        final price = double.tryParse(l.price.text.trim().replaceAll(',', ''));
        if (l.productId == null) {
          err = 'Line ${i + 1}: choose a product';
        } else if (!(_d(l.qty) > 0)) {
          err = 'Line ${i + 1}: quantity must be greater than zero';
        } else if (price == null || price < 0) {
          err = 'Line ${i + 1}: enter a valid unit price';
        }
        if (err != null) break;
        needed[l.productId!] = (needed[l.productId!] ?? 0) + _d(l.qty);
      }
    }
    if (err == null && widget.isSale) {
      for (final e in needed.entries) {
        final p = byId[e.key];
        if (p != null && e.value > p.quantity) {
          err = 'Only ${Fmt.number(p.quantity)} ${p.unit} of ${p.name} in stock';
          break;
        }
      }
      if (err == null && _d(_discount) > _subtotal) err = 'Discount cannot exceed the subtotal';
    }
    if (err != null) return setState(() => _error = err);

    final accounts = ref.read(accountsProvider).valueOrNull ?? const <Account>[];
    final accountId = _accountId ?? (accounts.isNotEmpty ? accounts.first.id : null);
    if (accountId == null) return setState(() => _error = 'Create an account first');
    setState(() {
      _busy = true;
      _error = null;
    });
    final body = <String, dynamic>{
      'invoice_number': _invoice.text.trim(),
      'account_id': accountId,
      'items': [
        for (final l in _lines) {'product_id': l.productId, 'quantity': _d(l.qty), 'unit_price': _d(l.price)},
      ],
      'payment_status': _status,
      'idempotency_key': _key,
      if (widget.isSale) ...{'customer_id': _partyId, 'discount': _d(_discount), 'sale_date': _date},
      if (!widget.isSale) ...{'supplier_id': _partyId, 'purchase_date': _date},
    };
    try {
      await Api.post(widget.isSale ? '/shop/sales' : '/shop/purchases', body);
      if (mounted) {
        showSnack(context, widget.isSale ? 'Sale recorded' : 'Purchase recorded');
        Navigator.pop(context, true);
      }
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = describeApiError(e);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final isSale = widget.isSale;
    final products = ref.watch(productsProvider).valueOrNull ?? const <Product>[];
    final byId = {for (final p in products) p.id: p};
    final parties = ref.watch(isSale ? customersProvider : suppliersProvider).valueOrNull ?? const <Party>[];
    final accounts = (ref.watch(accountsProvider).valueOrNull ?? const <Account>[]).where((a) => a.active).toList();
    final total = isSale ? _subtotal - _d(_discount) : _subtotal;
    const numKb = TextInputType.numberWithOptions(decimal: true);

    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      FormErrorBanner(_error),
      FieldGap(TextField(controller: _invoice, maxLength: 60, decoration: const InputDecoration(labelText: 'Invoice number', counterText: ''))),
      FieldGap(DropdownButtonFormField<String?>(
        initialValue: _partyId,
        isExpanded: true,
        decoration: InputDecoration(labelText: isSale ? 'Customer (optional)' : 'Supplier'),
        items: [
          const DropdownMenuItem<String?>(value: null, child: Text('—')),
          for (final p in parties) DropdownMenuItem<String?>(value: p.id, child: Text(p.name)),
        ],
        onChanged: (v) => setState(() => _partyId = v),
      )),
      FieldGap(DropdownButtonFormField<String>(
        initialValue: _status,
        decoration: const InputDecoration(labelText: 'Payment'),
        items: const [
          DropdownMenuItem(value: 'paid', child: Text('Paid now')),
          DropdownMenuItem(value: 'pending', child: Text('On credit (unpaid)')),
        ],
        onChanged: (v) => setState(() => _status = v!),
      )),
      if (_status == 'paid')
        FieldGap(DropdownButtonFormField<String>(
          initialValue: _accountId,
          isExpanded: true,
          decoration: InputDecoration(labelText: isSale ? 'Received into' : 'Paid from'),
          items: [for (final a in accounts) DropdownMenuItem(value: a.id, child: Text(a.name))],
          onChanged: (v) => setState(() => _accountId = v),
        )),
      DateField(label: isSale ? 'Sale date' : 'Purchase date', value: _date, onChanged: (d) => setState(() => _date = d)),
      const Text('Items', style: TextStyle(fontWeight: FontWeight.w700)),
      const Gap(6),
      for (var i = 0; i < _lines.length; i++)
        Card(
          margin: const EdgeInsets.only(bottom: 8),
          child: Padding(
            padding: const EdgeInsets.all(10),
            child: Column(children: [
              Row(children: [
                Expanded(
                  child: DropdownButtonFormField<String>(
                    key: ObjectKey(_lines[i]),
                    initialValue: _lines[i].productId,
                    isExpanded: true,
                    decoration: InputDecoration(labelText: 'Product ${i + 1}', isDense: true),
                    items: [
                      for (final p in products)
                        DropdownMenuItem(value: p.id, child: Text(isSale ? '${p.name} (${Fmt.number(p.quantity)} ${p.unit})' : p.name, overflow: TextOverflow.ellipsis)),
                    ],
                    onChanged: (v) => setState(() {
                      _lines[i].productId = v;
                      final p = byId[v];
                      final price = p == null ? null : (isSale ? p.sellingPrice : p.purchasePrice);
                      _lines[i].price.text = price == null ? '' : price.toStringAsFixed(2);
                    }),
                  ),
                ),
                if (_lines.length > 1)
                  IconButton(tooltip: 'Remove line', icon: const Icon(Icons.close), onPressed: () => setState(() => _lines.removeAt(i))),
              ]),
              const Gap(8),
              Row(children: [
                Expanded(child: TextField(controller: _lines[i].qty, keyboardType: numKb, onChanged: (_) => setState(() {}), decoration: const InputDecoration(labelText: 'Quantity', isDense: true))),
                const Gap(8),
                Expanded(child: TextField(controller: _lines[i].price, keyboardType: numKb, onChanged: (_) => setState(() {}), decoration: const InputDecoration(labelText: 'Unit price', isDense: true))),
              ]),
            ]),
          ),
        ),
      Align(
        alignment: Alignment.centerLeft,
        child: TextButton.icon(onPressed: () => setState(() => _lines.add(_Line())), icon: const Icon(Icons.add), label: const Text('Add line')),
      ),
      if (isSale) FieldGap(TextField(controller: _discount, keyboardType: numKb, onChanged: (_) => setState(() {}), decoration: const InputDecoration(labelText: 'Discount'))),
      Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Row(children: [
          const Text('Total', style: TextStyle(color: AppTheme.text2)),
          const Spacer(),
          Text(Fmt.money(total), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 18)),
        ]),
      ),
      SubmitButton(label: isSale ? 'Record sale' : 'Record purchase', busy: _busy, onPressed: () => _save(byId)),
    ]);
  }
}
