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
import 'properties_screen.dart';

class PropertyDetailScreen extends ConsumerStatefulWidget {
  final String propertyId;
  final Property? initial;
  const PropertyDetailScreen({super.key, required this.propertyId, this.initial});
  @override
  ConsumerState<PropertyDetailScreen> createState() => _PropertyDetailScreenState();
}

class _PropertyDetailScreenState extends ConsumerState<PropertyDetailScreen> {
  String _tab = 'rent';

  Property? _find(List<Property>? all) {
    for (final x in all ?? const <Property>[]) {
      if (x.id == widget.propertyId) return x;
    }
    return widget.initial;
  }

  void _refresh() {
    ref.invalidate(propertiesProvider);
    ref.invalidate(propertyDashboardProvider(widget.propertyId));
    ref.invalidate(rentHistoryProvider(widget.propertyId));
    ref.invalidate(tenantsProvider(widget.propertyId));
  }

  @override
  Widget build(BuildContext context) {
    final id = widget.propertyId;
    final p = _find(ref.watch(propertiesProvider).valueOrNull);
    final dash = ref.watch(propertyDashboardProvider(id));
    final rent = ref.watch(rentHistoryProvider(id));
    final tenants = ref.watch(tenantsProvider(id));
    final canUpdate = ref.can('properties', 'update');
    if (p == null) return const PageScaffold(title: 'Property', showBack: true, children: [LoadingBlock()]);

    return PageScaffold(
      title: p.name,
      showBack: true,
      onRefresh: () async => _refresh(),
      actions: [
        if (canUpdate)
          IconButton(
            tooltip: 'Edit',
            icon: const Icon(Icons.edit_outlined),
            onPressed: () async {
              if (await openPropertyForm(context, property: p)) _refresh();
            },
          ),
      ],
      floatingActionButton: canUpdate
          ? FloatingActionButton.extended(
              onPressed: () async {
                final saved = await showFormSheet<bool>(context, title: 'Record rent payment', child: _RentForm(property: p, tenants: tenants.valueOrNull ?? const []));
                if (saved == true) {
                  _refresh();
                  ref.invalidate(summaryProvider);
                  ref.invalidate(accountsProvider);
                }
              },
              icon: const Icon(Icons.payments_outlined),
              label: const Text('Record rent'),
            )
          : null,
      children: [
        AsyncBlock<PropertyDashboard>(
          value: dash,
          onRetry: () => ref.invalidate(propertyDashboardProvider(id)),
          builder: (d) => KpiGrid(tiles: [
            KpiTile(label: 'Collected rent', value: Fmt.money(d.collected)),
            KpiTile(label: 'Outstanding', value: Fmt.money(d.outstanding), tone: d.outstanding > 0 ? Tone.negative : Tone.neutral),
            KpiTile(label: 'Expenses', value: Fmt.money(d.expenses)),
            KpiTile(label: 'Net rental profit', value: Fmt.money(d.netProfit), tone: d.netProfit >= 0 ? Tone.positive : Tone.negative),
          ]),
        ),
        SectionCard(
          child: Column(children: [
            InfoRow('Monthly rent', Fmt.money(p.monthlyRent)),
            Row(children: [const SizedBox(width: 130, child: Text('Occupancy', style: TextStyle(color: AppTheme.text2))), StatusPill(p.status)]),
            InfoRow('Address', p.address ?? '—'),
            InfoRow('Type / rooms', '${p.propertyType ?? '—'} · ${p.rooms ?? '—'} rooms'),
          ]),
        ),
        SegmentedButton<String>(
          segments: const [
            ButtonSegment(value: 'rent', label: Text('Rent history'), icon: Icon(Icons.receipt_long_outlined)),
            ButtonSegment(value: 'tenants', label: Text('Tenants'), icon: Icon(Icons.people_outline)),
          ],
          selected: {_tab},
          onSelectionChanged: (s) => setState(() => _tab = s.first),
        ),
        const Gap(10),
        if (_tab == 'rent')
          AsyncBlock<List<RentalTxn>>(
            value: rent,
            onRetry: () => ref.invalidate(rentHistoryProvider(id)),
            builder: (rows) => rows.isEmpty
                ? const EmptyState(title: 'No rent recorded yet', icon: Icons.receipt_long_outlined)
                : Card(
                    child: Column(children: [
                      for (final r in rows)
                        ListTile(
                          title: Text(r.periodMonth.length >= 7 ? r.periodMonth.substring(0, 7) : r.periodMonth, style: const TextStyle(fontWeight: FontWeight.w600)),
                          subtitle: Text('Paid ${Fmt.money(r.amountPaid)} of ${Fmt.money(r.amountDue)}${r.balance > 0 ? ' · ${Fmt.money(r.balance)} due' : ''}'),
                          trailing: StatusPill(r.status),
                        ),
                    ]),
                  ),
          )
        else
          AsyncBlock<List<Tenant>>(
            value: tenants,
            onRetry: () => ref.invalidate(tenantsProvider(id)),
            builder: (rows) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              if (rows.isEmpty) const EmptyState(title: 'No tenants', icon: Icons.people_outline),
              if (rows.isNotEmpty)
                Card(
                  child: Column(children: [
                    for (final t in rows)
                      ListTile(
                        leading: const Icon(Icons.person_outline),
                        title: Text(t.name),
                        subtitle: Text('${t.phone ?? 'No phone'} · ${Fmt.date(t.contractStart)} – ${Fmt.date(t.contractEnd)}'),
                        trailing: StatusPill(t.active ? 'active' : 'inactive'),
                      ),
                  ]),
                ),
              if (canUpdate)
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: OutlinedButton.icon(
                    onPressed: () async {
                      final saved = await showFormSheet<bool>(context, title: 'Add tenant', child: _TenantForm(propertyId: id));
                      if (saved == true) ref.invalidate(tenantsProvider(id));
                    },
                    icon: const Icon(Icons.person_add_alt),
                    label: const Text('Add tenant'),
                  ),
                ),
            ]),
          ),
      ],
    );
  }
}

class _RentForm extends ConsumerStatefulWidget {
  final Property property;
  final List<Tenant> tenants;
  const _RentForm({required this.property, required this.tenants});
  @override
  ConsumerState<_RentForm> createState() => _RentFormState();
}

class _RentFormState extends ConsumerState<_RentForm> {
  final _form = GlobalKey<FormState>();
  late final _due = TextEditingController(text: widget.property.monthlyRent.toStringAsFixed(2));
  final _paid = TextEditingController();
  late DateTime _month = DateTime(DateTime.now().year, DateTime.now().month);
  String? _accountId;
  String? _tenantId;
  final _key = Api.newKey();
  bool _busy = false;
  String? _error;

  Future<void> _save() async {
    if (!_form.currentState!.validate() || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await Api.post('/properties/${widget.property.id}/rent', {
        'period_month': Fmt.isoDate(_month),
        'amount_due': double.parse(_due.text.trim().replaceAll(',', '')),
        'amount_paid': double.parse(_paid.text.trim().replaceAll(',', '')),
        'account_id': _accountId,
        'tenant_id': _tenantId,
        'idempotency_key': _key,
      });
      if (mounted) {
        showSnack(context, 'Rent payment recorded');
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
    final accounts = ref.watch(accountsProvider);
    final months = [for (var i = -6; i <= 1; i++) DateTime(DateTime.now().year, DateTime.now().month + i)];
    return Form(
      key: _form,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        FormErrorBanner(_error),
        FieldGap(DropdownButtonFormField<DateTime>(
          initialValue: _month,
          decoration: const InputDecoration(labelText: 'Billing month'),
          items: [for (final m in months) DropdownMenuItem(value: m, child: Text(Fmt.isoDate(m).substring(0, 7)))],
          onChanged: (v) => setState(() => _month = v!),
        )),
        if (widget.tenants.any((t) => t.active))
          FieldGap(DropdownButtonFormField<String?>(
            initialValue: _tenantId,
            decoration: const InputDecoration(labelText: 'Tenant (optional)'),
            items: [
              const DropdownMenuItem<String?>(value: null, child: Text('—')),
              for (final t in widget.tenants.where((t) => t.active)) DropdownMenuItem<String?>(value: t.id, child: Text(t.name)),
            ],
            onChanged: (v) => setState(() => _tenantId = v),
          )),
        FieldGap(TextFormField(controller: _due, keyboardType: const TextInputType.numberWithOptions(decimal: true), decoration: const InputDecoration(labelText: 'Amount due for the month'), validator: Validators.amount)),
        FieldGap(TextFormField(
          controller: _paid,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: const InputDecoration(labelText: 'Amount paid now', helperText: 'Partial or advance payments are allowed'),
          validator: Validators.amount,
        )),
        FieldGap(AsyncBlock<List<Account>>(
          value: accounts,
          loadingHeight: 56,
          builder: (list) => DropdownButtonFormField<String>(
            initialValue: _accountId,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Received into'),
            items: [for (final a in list.where((a) => a.active)) DropdownMenuItem(value: a.id, child: Text(a.name))],
            onChanged: (v) => setState(() => _accountId = v),
            validator: (v) => v == null ? 'Choose the account that received the money' : null,
          ),
        )),
        SubmitButton(label: 'Record payment', busy: _busy, onPressed: _save),
      ]),
    );
  }
}

class _TenantForm extends StatefulWidget {
  final String propertyId;
  const _TenantForm({required this.propertyId});
  @override
  State<_TenantForm> createState() => _TenantFormState();
}

class _TenantFormState extends State<_TenantForm> {
  final _form = GlobalKey<FormState>();
  final _name = TextEditingController();
  final _phone = TextEditingController();
  String _start = Fmt.today();
  String? _end;
  bool _busy = false;
  String? _error;

  Future<void> _save() async {
    if (!_form.currentState!.validate() || _busy) return;
    if (_end != null && _end!.compareTo(_start) < 0) return setState(() => _error = 'Contract end must be after the start');
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await Api.post('/properties/${widget.propertyId}/tenants', {
        'name': _name.text.trim(),
        'phone': _phone.text.trim().isEmpty ? null : _phone.text.trim(),
        'contract_start': _start,
        'contract_end': _end,
      });
      if (mounted) {
        showSnack(context, 'Tenant added');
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
        FieldGap(TextFormField(controller: _name, maxLength: 150, decoration: const InputDecoration(labelText: 'Tenant name', counterText: ''), validator: (v) => Validators.requiredText(v, field: 'Name'))),
        FieldGap(TextFormField(controller: _phone, maxLength: 30, keyboardType: TextInputType.phone, decoration: const InputDecoration(labelText: 'Phone (optional)', counterText: ''))),
        DateField(label: 'Contract start', value: _start, allowFuture: true, onChanged: (d) => setState(() => _start = d)),
        DateField(label: 'Contract end (optional)', value: _end, allowFuture: true, onChanged: (d) => setState(() => _end = d)),
        SubmitButton(label: 'Add tenant', busy: _busy, onPressed: _save),
      ]),
    );
  }
}
