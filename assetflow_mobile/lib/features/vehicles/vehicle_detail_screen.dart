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
import '../transactions/transaction_form.dart';
import 'vehicle_form.dart';

class VehicleDetailScreen extends ConsumerWidget {
  final String vehicleId;
  final Vehicle? initial;
  const VehicleDetailScreen({super.key, required this.vehicleId, this.initial});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final v = _find(ref.watch(vehiclesProvider).valueOrNull);
    final profit = ref.watch(vehicleProfitProvider(vehicleId));
    final maint = ref.watch(maintenanceProvider(vehicleId));

    if (v == null) {
      return const PageScaffold(title: 'Asset', showBack: true, children: [LoadingBlock()]);
    }

    return PageScaffold(
      title: v.name,
      showBack: true,
      onRefresh: () async {
        ref.invalidate(vehiclesProvider);
        ref.invalidate(vehicleProfitProvider(vehicleId));
        ref.invalidate(maintenanceProvider(vehicleId));
      },
      actions: [
        if (ref.can('vehicles', 'update'))
          IconButton(
            tooltip: 'Edit',
            icon: const Icon(Icons.edit_outlined),
            onPressed: () async {
              if (await openVehicleForm(context, vehicle: v)) ref.invalidate(vehiclesProvider);
            },
          ),
      ],
      children: [
        SectionCard(
          child: Column(children: [
            InfoRow('Category', v.categoryName),
            Row(children: [const SizedBox(width: 130, child: Text('Status', style: TextStyle(color: AppTheme.text2))), StatusPill(v.status)]),
            InfoRow('Plate', v.plateNumber ?? '—'),
            InfoRow('Make / model', [v.manufacturer, v.model, v.year?.toString()].whereType<String>().join(' ').ifEmpty('—')),
            InfoRow('Driver / operator', v.driverName ?? '—'),
            InfoRow('Insurance expiry', Fmt.date(v.insuranceExpiry), valueColor: v.documentsDueSoon ? AppTheme.danger : null),
            InfoRow('Registration expiry', Fmt.date(v.registrationExpiry)),
            InfoRow('Current value', Fmt.money(v.currentValue)),
          ]),
        ),
        AsyncBlock<VehicleProfitability>(
          value: profit,
          onRetry: () => ref.invalidate(vehicleProfitProvider(vehicleId)),
          builder: (p) => KpiGrid(tiles: [
            KpiTile(label: 'Revenue', value: Fmt.money(p.revenue)),
            KpiTile(label: 'Expenses', value: Fmt.money(p.expenses)),
            KpiTile(label: 'Profit', value: Fmt.money(p.profit), tone: p.profit >= 0 ? Tone.positive : Tone.negative),
            KpiTile(label: 'Cost per km', value: p.costPerKm == null ? '—' : Fmt.money(p.costPerKm), sub: 'Mileage ${Fmt.number(p.mileage)} km'),
          ]),
        ),
        if (ref.can('revenue', 'create') || ref.can('expense', 'create'))
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Row(children: [
              if (ref.can('revenue', 'create'))
                Expanded(child: OutlinedButton.icon(onPressed: () => _record(context, ref, 'revenue', v), icon: const Icon(Icons.add), label: const Text('Revenue'))),
              if (ref.can('revenue', 'create') && ref.can('expense', 'create')) const Gap(8),
              if (ref.can('expense', 'create'))
                Expanded(child: OutlinedButton.icon(onPressed: () => _record(context, ref, 'expense', v), icon: const Icon(Icons.remove), label: const Text('Expense'))),
            ]),
          ),
        SectionCard(
          title: 'Maintenance history',
          trailing: ref.can('vehicles', 'update')
              ? TextButton.icon(
                  onPressed: () async {
                    final saved = await showFormSheet<bool>(context, title: 'Log maintenance', child: _MaintenanceForm(vehicleId: vehicleId));
                    if (saved == true) ref.invalidate(maintenanceProvider(vehicleId));
                  },
                  icon: const Icon(Icons.add, size: 18),
                  label: const Text('Add'),
                )
              : null,
          child: AsyncBlock<List<MaintenanceRecord>>(
            value: maint,
            onRetry: () => ref.invalidate(maintenanceProvider(vehicleId)),
            builder: (rows) => rows.isEmpty
                ? const EmptyState(title: 'No maintenance recorded', icon: Icons.build_outlined)
                : Column(children: [
                    for (final r in rows)
                      ListTile(
                        contentPadding: EdgeInsets.zero,
                        leading: const Icon(Icons.build_circle_outlined, color: AppTheme.blue),
                        title: Text(r.description ?? 'Maintenance'),
                        subtitle: Text('${Fmt.date(r.performedAt)}${r.nextDue != null ? ' · next ${Fmt.date(r.nextDue)}' : ''}'),
                        trailing: Text(Fmt.money(r.cost), style: const TextStyle(fontWeight: FontWeight.w700)),
                      ),
                  ]),
          ),
        ),
      ],
    );
  }

  Vehicle? _find(List<Vehicle>? all) {
    for (final x in all ?? const <Vehicle>[]) {
      if (x.id == vehicleId) return x;
    }
    return initial;
  }

  Future<void> _record(BuildContext context, WidgetRef ref, String kind, Vehicle v) async {
    if (await openTransactionForm(context, ref, kind: kind, unitId: v.businessUnitId)) {
      ref.invalidate(vehicleProfitProvider(vehicleId));
    }
  }
}

extension on String {
  String ifEmpty(String fallback) => isEmpty ? fallback : this;
}

class _MaintenanceForm extends StatefulWidget {
  final String vehicleId;
  const _MaintenanceForm({required this.vehicleId});
  @override
  State<_MaintenanceForm> createState() => _MaintenanceFormState();
}

class _MaintenanceFormState extends State<_MaintenanceForm> {
  final _form = GlobalKey<FormState>();
  final _desc = TextEditingController();
  final _cost = TextEditingController();
  String _date = Fmt.today();
  String? _next;
  bool _busy = false;
  String? _error;

  Future<void> _save() async {
    if (!_form.currentState!.validate() || _busy) return;
    if (_next != null && _next!.compareTo(_date) < 0) return setState(() => _error = 'Next due date must be after the service date');
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await Api.post('/vehicles/${widget.vehicleId}/maintenance', {
        'description': _desc.text.trim(),
        'cost': double.tryParse(_cost.text.trim().replaceAll(',', '')) ?? 0,
        'performed_at': _date,
        'next_due': _next,
      });
      if (mounted) {
        showSnack(context, 'Maintenance recorded');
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
        FieldGap(TextFormField(controller: _desc, decoration: const InputDecoration(labelText: 'Work done'), validator: (v) => Validators.requiredText(v, field: 'Work done'))),
        FieldGap(TextFormField(
          controller: _cost,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: const InputDecoration(labelText: 'Cost (ETB)', helperText: 'Record the payment itself as an expense'),
          validator: (v) => (v ?? '').trim().isEmpty ? null : Validators.amount(v),
        )),
        DateField(label: 'Service date', value: _date, onChanged: (d) => setState(() => _date = d)),
        DateField(label: 'Next service due (optional)', value: _next, allowFuture: true, onChanged: (d) => setState(() => _next = d)),
        SubmitButton(label: 'Add maintenance', busy: _busy, onPressed: _save),
      ]),
    );
  }
}
