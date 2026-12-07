import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/theme.dart';
import '../../core/validation/validators.dart';
import '../../data/api.dart';
import '../../data/entities.dart';
import '../../data/providers.dart';
import '../../ui/kit.dart';
import '../../ui/perm.dart';

/// Rental houses (admin web: Properties.tsx).
class PropertiesScreen extends ConsumerWidget {
  const PropertiesScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final props = ref.watch(propertiesProvider);
    return PageScaffold(
      title: 'Rental Houses',
      showBack: true,
      onRefresh: () async => ref.invalidate(propertiesProvider),
      floatingActionButton: ref.can('properties', 'create')
          ? FloatingActionButton.extended(
              onPressed: () async {
                if (await openPropertyForm(context)) ref.invalidate(propertiesProvider);
              },
              icon: const Icon(Icons.add_home_outlined),
              label: const Text('Add house'),
            )
          : null,
      children: [
        AsyncBlock<List<Property>>(
          value: props,
          onRetry: () => ref.invalidate(propertiesProvider),
          builder: (list) {
            if (list.isEmpty) return const EmptyState(title: 'No rental houses yet', icon: Icons.home_work_outlined);
            final occupied = list.where((p) => p.status == 'occupied').length;
            final monthly = list.fold<double>(0, (s, p) => s + p.monthlyRent);
            return Column(children: [
              KpiGrid(tiles: [
                KpiTile(label: 'Occupied', value: '$occupied / ${list.length}', icon: Icons.home_outlined),
                KpiTile(label: 'Scheduled monthly rent', value: Fmt.money(monthly), icon: Icons.calendar_month_outlined),
              ]),
              Card(
                child: Column(children: [
                  for (final p in list) ...[
                    ListTile(
                      leading: const CircleAvatar(backgroundColor: AppTheme.brand50, child: Icon(Icons.home_work_outlined, color: AppTheme.blue)),
                      title: Text(p.name, style: const TextStyle(fontWeight: FontWeight.w600)),
                      subtitle: Text('${Fmt.money(p.monthlyRent)} / month${p.address != null ? ' · ${p.address}' : ''}', maxLines: 1, overflow: TextOverflow.ellipsis),
                      trailing: StatusPill(p.status),
                      onTap: () => context.push('/properties/${p.id}', extra: p),
                    ),
                    if (p != list.last) const Divider(height: 1, indent: 72),
                  ],
                ]),
              ),
            ]);
          },
        ),
      ],
    );
  }
}

Future<bool> openPropertyForm(BuildContext context, {Property? property}) async {
  final saved = await showFormSheet<bool>(context, title: property == null ? 'Add rental house' : 'Edit ${property.name}', child: _PropertyForm(property: property));
  return saved == true;
}

class _PropertyForm extends StatefulWidget {
  final Property? property;
  const _PropertyForm({this.property});
  @override
  State<_PropertyForm> createState() => _PropertyFormState();
}

class _PropertyFormState extends State<_PropertyForm> {
  final _form = GlobalKey<FormState>();
  late final Property? p = widget.property;
  late final _name = TextEditingController(text: p?.name);
  late final _rent = TextEditingController(text: p?.monthlyRent.toStringAsFixed(2));
  late final _address = TextEditingController(text: p?.address);
  late final _type = TextEditingController(text: p?.propertyType);
  late final _rooms = TextEditingController(text: p?.rooms?.toString());
  late final _deposit = TextEditingController(text: p?.securityDeposit?.toStringAsFixed(2));
  late String _status = p?.status ?? 'vacant';
  bool _busy = false;
  String? _error;

  Future<void> _save() async {
    if (!_form.currentState!.validate() || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    final body = <String, dynamic>{
      'address': _address.text.trim().isEmpty ? null : _address.text.trim(),
      'property_type': _type.text.trim().isEmpty ? null : _type.text.trim(),
      'rooms': _rooms.text.trim().isEmpty ? null : int.parse(_rooms.text.trim()),
      'monthly_rent': double.parse(_rent.text.trim().replaceAll(',', '')),
      'security_deposit': _deposit.text.trim().isEmpty ? null : double.parse(_deposit.text.trim().replaceAll(',', '')),
    };
    try {
      if (p == null) {
        await Api.post('/properties', {...body, 'name': _name.text.trim()});
      } else {
        await Api.patch('/properties/${p!.id}', {...body, 'status': _status});
      }
      if (mounted) {
        showSnack(context, p == null ? 'Property added' : 'Property updated');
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
        if (p == null) FieldGap(TextFormField(controller: _name, maxLength: 150, decoration: const InputDecoration(labelText: 'Name', counterText: ''), validator: (v) => Validators.requiredText(v, field: 'Name'))),
        FieldGap(TextFormField(controller: _rent, keyboardType: const TextInputType.numberWithOptions(decimal: true), decoration: const InputDecoration(labelText: 'Monthly rent (ETB)'), validator: Validators.amount)),
        FieldGap(TextFormField(controller: _address, decoration: const InputDecoration(labelText: 'Address (optional)'))),
        FieldGap(TextFormField(controller: _type, maxLength: 50, decoration: const InputDecoration(labelText: 'Type, e.g. villa, apartment (optional)', counterText: ''))),
        FieldGap(TextFormField(
          controller: _rooms,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(labelText: 'Rooms (optional)'),
          validator: (v) => (v ?? '').trim().isEmpty || int.tryParse(v!.trim()) != null ? null : 'Whole number',
        )),
        FieldGap(TextFormField(
          controller: _deposit,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: const InputDecoration(labelText: 'Security deposit (optional)'),
          validator: (v) => (v ?? '').trim().isEmpty ? null : Validators.amount(v),
        )),
        if (p != null)
          FieldGap(DropdownButtonFormField<String>(
            initialValue: _status,
            decoration: const InputDecoration(labelText: 'Occupancy'),
            items: const [
              DropdownMenuItem(value: 'vacant', child: Text('Vacant')),
              DropdownMenuItem(value: 'occupied', child: Text('Occupied')),
              DropdownMenuItem(value: 'maintenance', child: Text('Maintenance')),
            ],
            onChanged: (v) => setState(() => _status = v!),
          )),
        SubmitButton(label: 'Save', busy: _busy, onPressed: _save),
      ]),
    );
  }
}
