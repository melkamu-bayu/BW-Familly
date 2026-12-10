import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/entities.dart';
import '../../data/providers.dart';
import '../../ui/kit.dart';
import '../../ui/perm.dart';
import 'vehicle_form.dart';

/// Vehicles, machines and equipment (admin web: Vehicles.tsx). The Equipment
/// segment shows equipment, electronics, furniture and other assets.
class VehiclesScreen extends ConsumerStatefulWidget {
  const VehiclesScreen({super.key});
  @override
  ConsumerState<VehiclesScreen> createState() => _VehiclesScreenState();
}

class _VehiclesScreenState extends ConsumerState<VehiclesScreen> {
  String _cat = 'ALL';
  String _search = '';

  @override
  Widget build(BuildContext context) {
    final vehicles = ref.watch(vehiclesProvider);
    return PageScaffold(
      title: 'Vehicles & Machines',
      showBack: true,
      onRefresh: () async => ref.invalidate(vehiclesProvider),
      floatingActionButton: ref.can('vehicles', 'create')
          ? FloatingActionButton.extended(
              onPressed: () async {
                if (await openVehicleForm(context)) ref.invalidate(vehiclesProvider);
              },
              icon: const Icon(Icons.add),
              label: const Text('Register'),
            )
          : null,
      children: [
        SegmentedButton<String>(
          segments: const [
            ButtonSegment(value: 'ALL', label: Text('All')),
            ButtonSegment(value: 'VEHICLES', label: Text('Vehicles')),
            ButtonSegment(value: 'MACHINES', label: Text('Machines')),
            ButtonSegment(value: 'OTHER', label: Text('Equipment')),
          ],
          selected: {_cat},
          onSelectionChanged: (s) => setState(() => _cat = s.first),
        ),
        const Gap(10),
        SearchField(hint: 'Search name, plate, driver…', onChanged: (v) => setState(() => _search = v.trim().toLowerCase())),
        AsyncBlock<List<Vehicle>>(
          value: vehicles,
          onRetry: () => ref.invalidate(vehiclesProvider),
          builder: (all) {
            final list = all.where((v) {
              if (_cat == 'OTHER' && (v.categoryCode == 'VEHICLES' || v.categoryCode == 'MACHINES')) return false;
              if (_cat != 'ALL' && _cat != 'OTHER' && v.categoryCode != _cat) return false;
              if (_search.isEmpty) return true;
              return [v.name, v.plateNumber, v.driverName, v.model].any((x) => (x ?? '').toLowerCase().contains(_search));
            }).toList();
            if (list.isEmpty) return const EmptyState(title: 'No assets match', icon: Icons.local_shipping_outlined);
            return Card(
              child: Column(children: [
                for (final v in list) ...[
                  ListTile(
                    leading: CircleAvatar(
                      backgroundColor: AppTheme.brand50,
                      child: Icon(v.isMachine ? Icons.construction : Icons.local_shipping_outlined, color: AppTheme.blue),
                    ),
                    title: Text(v.name, style: const TextStyle(fontWeight: FontWeight.w600)),
                    subtitle: Text(
                      [v.plateNumber, v.driverName, '${Fmt.number(v.mileage)} km'].whereType<String>().join(' · '),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                    trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
                      StatusPill(v.status),
                      if (v.documentsDueSoon) const Padding(padding: EdgeInsets.only(top: 4), child: Icon(Icons.event_busy, size: 16, color: AppTheme.danger)),
                    ]),
                    onTap: () => context.push('/vehicles/${v.id}', extra: v),
                  ),
                  if (v != list.last) const Divider(height: 1, indent: 72),
                ],
              ]),
            );
          },
        ),
      ],
    );
  }
}
