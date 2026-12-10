import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/api.dart';
import '../../data/entities.dart';
import '../../data/providers.dart';
import '../../ui/kit.dart';
import '../../ui/perm.dart';
import '../../ui/select.dart';

const ventureStatuses = ['planning', 'active', 'suspended', 'closed'];

/// Only super admins change ventures (`ventures:manage`); the API enforces it.
extension VenturePerm on WidgetRef {
  bool get canManageVentures => can('ventures', 'manage');
}

/// Refreshes every venture view after a change.
void invalidateVentures(WidgetRef ref) {
  ref.invalidate(venturesProvider);
  ref.invalidate(ventureTypesProvider);
  ref.invalidate(ventureDetailProvider);
  ref.invalidate(availableAssetsProvider);
}

/// Business Ventures (admin web: Ventures.tsx).
class VenturesScreen extends ConsumerStatefulWidget {
  const VenturesScreen({super.key});
  @override
  ConsumerState<VenturesScreen> createState() => _VenturesScreenState();
}

class _VenturesScreenState extends ConsumerState<VenturesScreen> {
  VentureQuery _q = const VentureQuery();

  @override
  Widget build(BuildContext context) {
    final ventures = ref.watch(venturesProvider(_q));
    final types = ref.watch(ventureTypesProvider).valueOrNull ?? const <BusinessType>[];
    final canManage = ref.canManageVentures;
    return PageScaffold(
      title: 'Business Ventures',
      showBack: true,
      actions: [
        IconButton(
          tooltip: 'Business types',
          icon: const Icon(Icons.category_outlined),
          onPressed: () => context.push('/ventures/types'),
        ),
      ],
      onRefresh: () async => invalidateVentures(ref),
      floatingActionButton: canManage
          ? FloatingActionButton.extended(
              onPressed: () async {
                final id = await openVentureForm(context, types: types);
                if (id != null && context.mounted) {
                  invalidateVentures(ref);
                  GoRouter.maybeOf(context)?.push('/ventures/$id');
                }
              },
              icon: const Icon(Icons.add),
              label: const Text('Add business'),
            )
          : null,
      children: [
        SearchField(hint: 'Search name, location or person…', onChanged: (v) => setState(() => _q = VentureQuery(search: v.trim(), typeId: _q.typeId, status: _q.status))),
        Row(children: [
          Expanded(
            child: AppSelect<String?>(
              label: 'Type',
              initialValue: _q.typeId,
              items: [const SelectItem<String?>(null, 'All types'), for (final t in types) SelectItem<String?>(t.id, t.active ? t.name : '${t.name} (inactive)')],
              onChanged: (v) => setState(() => _q = VentureQuery(search: _q.search, typeId: v, status: _q.status)),
            ),
          ),
          const Gap(10),
          Expanded(
            child: AppSelect<String?>(
              label: 'Status',
              initialValue: _q.status,
              items: [const SelectItem<String?>(null, 'All'), for (final s in ventureStatuses) SelectItem<String?>(s, Fmt.humanize(s))],
              onChanged: (v) => setState(() => _q = VentureQuery(search: _q.search, typeId: _q.typeId, status: v)),
            ),
          ),
        ]),
        const Gap(12),
        AsyncBlock<List<VentureSummary>>(
          value: ventures,
          onRetry: () => ref.invalidate(venturesProvider(_q)),
          builder: (list) {
            final capital = list.fold<double>(0, (a, v) => a + (v.initialCapital ?? 0));
            final valuation = list.fold<double>(0, (a, v) => a + (v.currentValuation ?? 0));
            return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              KpiGrid(tiles: [
                KpiTile(label: 'Businesses', value: '${list.length}', sub: '${list.where((v) => v.status == 'active').length} active'),
                KpiTile(label: 'Current valuation', value: Fmt.compact(valuation), sub: 'Capital ${Fmt.compact(capital)}'),
              ]),
              SectionCard(
                padding: EdgeInsets.zero,
                child: list.isEmpty
                    ? EmptyState(title: 'No businesses match', message: canManage ? 'Use “Add business” to register one.' : null, icon: Icons.business_center_outlined)
                    : Column(children: [
                        for (final v in list)
                          ListTile(
                            key: ValueKey('venture-${v.id}'),
                            leading: const CircleAvatar(backgroundColor: AppTheme.brand50, child: Icon(Icons.business_center_outlined, color: AppTheme.purple)),
                            title: Text(v.name, style: const TextStyle(fontWeight: FontWeight.w700)),
                            subtitle: Text([v.businessType ?? '—', if (v.location != null) v.location!, '${v.assetCount} assets'].join(' · ')),
                            trailing: StatusPill(v.status),
                            onTap: () => context.push('/ventures/${v.id}'),
                          ),
                      ]),
              ),
            ]);
          },
        ),
      ],
    );
  }
}

/// Opens the add/edit form; returns the saved business id.
Future<String?> openVentureForm(BuildContext context, {required List<BusinessType> types, VentureDetail? venture}) =>
    showFormSheet<String>(context, title: venture == null ? 'Add business' : 'Edit ${venture.name}', child: _VentureForm(types: types, venture: venture));

class _VentureForm extends ConsumerStatefulWidget {
  final List<BusinessType> types;
  final VentureDetail? venture;
  const _VentureForm({required this.types, this.venture});
  @override
  ConsumerState<_VentureForm> createState() => _VentureFormState();
}

class _VentureFormState extends ConsumerState<_VentureForm> {
  final _form = GlobalKey<FormState>();
  late final _name = TextEditingController(text: widget.venture?.name ?? '');
  late final _location = TextEditingController(text: widget.venture?.location ?? '');
  late final _person = TextEditingController(text: widget.venture?.responsiblePerson ?? '');
  late final _capital = TextEditingController(text: _amountText(widget.venture?.initialCapital));
  late final _valuation = TextEditingController(text: _amountText(widget.venture?.currentValuation));
  late final _description = TextEditingController(text: widget.venture?.description ?? '');
  late final _notes = TextEditingController(text: widget.venture?.notes ?? '');
  late String? _typeId = widget.venture?.businessTypeId ?? _firstActive();
  late String _status = widget.venture?.status ?? 'active';
  late String? _start = widget.venture?.startDate;
  bool _busy = false;
  String? _error;

  static String _amountText(double? v) => v == null ? '' : (v == v.roundToDouble() ? v.toStringAsFixed(0) : v.toStringAsFixed(2));

  String? _firstActive() {
    for (final t in widget.types) {
      if (t.active) return t.id;
    }
    return null;
  }

  @override
  void dispose() {
    for (final c in [_name, _location, _person, _capital, _valuation, _description, _notes]) {
      c.dispose();
    }
    super.dispose();
  }

  static String? _amount(String? v) {
    final t = (v ?? '').trim().replaceAll(',', '');
    if (t.isEmpty) return null;
    return RegExp(r'^\d+(\.\d{1,2})?$').hasMatch(t) ? null : 'Enter a positive amount (at most 2 decimals)';
  }

  String? _clean(TextEditingController c) => c.text.trim().isEmpty ? null : c.text.trim();

  Future<void> _save() async {
    if (!_form.currentState!.validate() || _busy) return;
    if (_typeId == null) return setState(() => _error = 'Choose a business type');
    setState(() {
      _busy = true;
      _error = null;
    });
    final body = <String, dynamic>{
      'name': _name.text.trim(),
      'business_type_id': _typeId,
      'location': _clean(_location),
      'responsible_person': _clean(_person),
      'start_date': _start,
      'initial_capital': _clean(_capital)?.replaceAll(',', ''),
      'current_valuation': _clean(_valuation)?.replaceAll(',', ''),
      'status': _status,
      'description': _clean(_description),
      'notes': _clean(_notes),
    };
    try {
      final v = widget.venture;
      final res = v == null ? await Api.post('/ventures', body) : await Api.patch('/ventures/${v.id}', body);
      if (mounted) {
        showSnack(context, v == null ? 'Business added' : 'Business updated');
        Navigator.pop(context, (res as Map)['id'] as String);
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
    final choosable = widget.types.where((t) => t.active || t.id == widget.venture?.businessTypeId).toList();
    return Form(
      key: _form,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        FormErrorBanner(_error),
        FieldGap(TextFormField(
          controller: _name,
          maxLength: 150,
          decoration: const InputDecoration(labelText: 'Business name', counterText: ''),
          validator: (v) => (v ?? '').trim().length < 2 ? 'Business name is required' : null,
        )),
        FieldGap(AppSelect<String?>(
          label: 'Business type',
          initialValue: _typeId,
          items: [for (final t in choosable) SelectItem<String?>(t.id, t.active ? t.name : '${t.name} (inactive)')],
          onChanged: (v) => setState(() => _typeId = v),
        )),
        FieldGap(TextFormField(controller: _location, maxLength: 200, decoration: const InputDecoration(labelText: 'Location', counterText: ''))),
        FieldGap(TextFormField(controller: _person, maxLength: 150, decoration: const InputDecoration(labelText: 'Responsible person', counterText: ''))),
        DateField(label: 'Start date', value: _start, allowFuture: true, onChanged: (d) => setState(() => _start = d)),
        FieldGap(AppSelect<String>(
          label: 'Status',
          initialValue: _status,
          items: [for (final s in ventureStatuses) SelectItem(s, Fmt.humanize(s))],
          onChanged: (v) => setState(() => _status = v ?? _status),
        )),
        FieldGap(TextFormField(controller: _capital, keyboardType: const TextInputType.numberWithOptions(decimal: true), decoration: const InputDecoration(labelText: 'Initial capital (ETB)'), validator: _amount)),
        FieldGap(TextFormField(controller: _valuation, keyboardType: const TextInputType.numberWithOptions(decimal: true), decoration: const InputDecoration(labelText: 'Current valuation (ETB)'), validator: _amount)),
        FieldGap(TextFormField(controller: _description, maxLines: 3, maxLength: 5000, decoration: const InputDecoration(labelText: 'Description', counterText: ''))),
        FieldGap(TextFormField(controller: _notes, maxLines: 2, maxLength: 5000, decoration: const InputDecoration(labelText: 'Notes', counterText: ''))),
        SubmitButton(label: 'Save', busy: _busy, onPressed: _save),
      ]),
    );
  }
}

/// Business types: data, not code. Super admins add, rename and (de)activate.
class VentureTypesScreen extends ConsumerWidget {
  const VentureTypesScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final types = ref.watch(ventureTypesProvider);
    final canManage = ref.canManageVentures;
    return PageScaffold(
      title: 'Business types',
      showBack: true,
      onRefresh: () async => ref.invalidate(ventureTypesProvider),
      floatingActionButton: canManage
          ? FloatingActionButton.extended(
              onPressed: () async {
                final ok = await showFormSheet<bool>(context, title: 'Add business type', child: const _TypeForm());
                if (ok == true) invalidateVentures(ref);
              },
              icon: const Icon(Icons.add),
              label: const Text('Add type'),
            )
          : null,
      children: [
        const Padding(
          padding: EdgeInsets.only(bottom: 10),
          child: Text('Deactivated types stay on existing businesses but cannot be chosen for new ones.', style: TextStyle(color: AppTheme.text2)),
        ),
        AsyncBlock<List<BusinessType>>(
          value: types,
          onRetry: () => ref.invalidate(ventureTypesProvider),
          builder: (list) => SectionCard(
            padding: EdgeInsets.zero,
            child: Column(children: [
              for (final t in list)
                ListTile(
                  key: ValueKey('type-${t.id}'),
                  title: Text(t.name, style: const TextStyle(fontWeight: FontWeight.w700)),
                  subtitle: Text([if (t.description != null && t.description!.isNotEmpty) t.description!, '${t.ventureCount} businesses'].join(' · ')),
                  trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                    StatusPill(t.active ? 'active' : 'inactive'),
                    if (canManage)
                      PopupMenuButton<String>(
                        tooltip: 'Type actions',
                        onSelected: (a) async {
                          if (a == 'edit') {
                            final ok = await showFormSheet<bool>(context, title: 'Edit ${t.name}', child: _TypeForm(type: t));
                            if (ok == true) invalidateVentures(ref);
                            return;
                          }
                          try {
                            await Api.patch('/ventures/types/${t.id}', {'active': !t.active});
                            if (context.mounted) showSnack(context, t.active ? 'Type deactivated' : 'Type activated');
                          } catch (e) {
                            if (context.mounted) showSnack(context, describeApiError(e), error: true);
                          }
                          invalidateVentures(ref);
                        },
                        itemBuilder: (_) => [
                          const PopupMenuItem(value: 'edit', child: Text('Edit')),
                          PopupMenuItem(value: 'toggle', child: Text(t.active ? 'Deactivate' : 'Activate')),
                        ],
                      ),
                  ]),
                ),
            ]),
          ),
        ),
      ],
    );
  }
}

class _TypeForm extends ConsumerStatefulWidget {
  final BusinessType? type;
  const _TypeForm({this.type});
  @override
  ConsumerState<_TypeForm> createState() => _TypeFormState();
}

class _TypeFormState extends ConsumerState<_TypeForm> {
  final _form = GlobalKey<FormState>();
  late final _name = TextEditingController(text: widget.type?.name ?? '');
  late final _description = TextEditingController(text: widget.type?.description ?? '');
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _name.dispose();
    _description.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_form.currentState!.validate() || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    final body = {'name': _name.text.trim(), 'description': _description.text.trim().isEmpty ? null : _description.text.trim()};
    try {
      final t = widget.type;
      if (t == null) {
        await Api.post('/ventures/types', body);
      } else {
        await Api.patch('/ventures/types/${t.id}', body);
      }
      if (mounted) {
        showSnack(context, t == null ? 'Business type added' : 'Business type updated');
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
  Widget build(BuildContext context) => Form(
        key: _form,
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          FormErrorBanner(_error),
          FieldGap(TextFormField(
            controller: _name,
            maxLength: 100,
            decoration: const InputDecoration(labelText: 'Type name', counterText: ''),
            validator: (v) => (v ?? '').trim().length < 2 ? 'Name must have at least 2 characters' : null,
          )),
          FieldGap(TextFormField(controller: _description, maxLines: 3, maxLength: 2000, decoration: const InputDecoration(labelText: 'Description', counterText: ''))),
          SubmitButton(label: 'Save', busy: _busy, onPressed: _save),
        ]),
      );
}
