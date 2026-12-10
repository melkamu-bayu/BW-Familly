import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/entities.dart';
import '../../data/providers.dart';
import '../../ui/kit.dart';
import '../../ui/perm.dart';

/// Assets tab: one card per business line, each showing live headline
/// numbers and opening the full module.
class AssetsScreen extends ConsumerWidget {
  const AssetsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final cards = <Widget>[];
    if (ref.can('vehicles', 'read')) {
      final v = ref.watch(vehiclesProvider);
      cards.add(_ModuleCard(
        icon: Icons.local_shipping_outlined,
        color: AppTheme.blue,
        title: 'Vehicles & machines',
        line: v.whenOrNull(data: (l) {
          final machines = l.where((x) => x.isMachine).length;
          final vehicles = l.where((x) => x.categoryCode == 'VEHICLES' || x.categoryCode.isEmpty).length;
          final other = l.length - machines - vehicles;
          final due = l.where((x) => x.documentsDueSoon).length;
          return '$vehicles vehicles · $machines machines${other > 0 ? ' · $other equipment' : ''}${due > 0 ? ' · $due documents due' : ''}';
        }),
        warn: (v.valueOrNull ?? const <Vehicle>[]).any((x) => x.documentsDueSoon),
        onTap: () => context.push('/vehicles'),
      ));
    }
    if (ref.can('properties', 'read')) {
      final p = ref.watch(propertiesProvider);
      cards.add(_ModuleCard(
        icon: Icons.home_work_outlined,
        color: AppTheme.success,
        title: 'Rental houses',
        line: p.whenOrNull(data: (l) {
          final occupied = l.where((x) => x.status == 'occupied').length;
          final rent = l.fold<double>(0, (s, x) => s + x.monthlyRent);
          return '$occupied of ${l.length} occupied · ${Fmt.compact(rent)} / month';
        }),
        onTap: () => context.push('/properties'),
      ));
    }
    if (ref.can('shop', 'read')) {
      final s = ref.watch(shopDashboardProvider);
      cards.add(_ModuleCard(
        icon: Icons.storefront_outlined,
        color: AppTheme.warning,
        title: 'Construction shop',
        line: s.whenOrNull(data: (d) => 'Revenue ${Fmt.compact(d.revenue)} · ${d.lowStockCount} low-stock'),
        warn: (s.valueOrNull?.lowStockCount ?? 0) > 0,
        onTap: () => context.push('/shop'),
      ));
    }
    if (ref.can('ventures', 'read')) {
      final b = ref.watch(venturesProvider(const VentureQuery()));
      cards.add(_ModuleCard(
        icon: Icons.business_center_outlined,
        color: AppTheme.purple,
        title: 'Business ventures',
        line: b.whenOrNull(data: (l) {
          final active = l.where((x) => x.status == 'active').length;
          final value = l.fold<double>(0, (s, x) => s + (x.currentValuation ?? 0));
          return '${l.length} businesses · $active active · ${Fmt.compact(value)} value';
        }),
        onTap: () => context.push('/ventures'),
      ));
    } else if (ref.can('projects', 'read')) {
      // roles without Business Ventures access keep the gold-mining project
      final g = ref.watch(projectDashboardProvider);
      cards.add(_ModuleCard(
        icon: Icons.diamond_outlined,
        color: AppTheme.purple,
        title: 'Gold mining project',
        line: g.whenOrNull(data: (d) => '${Fmt.humanize(d.status)} · net ${Fmt.compact(d.netProfit)}'),
        onTap: () => context.push('/project'),
      ));
    }
    return PageScaffold(
      title: 'Assets',
      subtitle: 'Every business line in one place',
      onRefresh: () async {
        ref.invalidate(vehiclesProvider);
        ref.invalidate(propertiesProvider);
        ref.invalidate(shopDashboardProvider);
        ref.invalidate(projectDashboardProvider);
        ref.invalidate(venturesProvider);
      },
      children: cards.isEmpty ? const [EmptyState(title: 'No asset modules for your role', icon: Icons.lock_outline)] : cards,
    );
  }
}

class _ModuleCard extends StatelessWidget {
  final IconData icon;
  final Color color;
  final String title;
  final String? line;
  final bool warn;
  final VoidCallback onTap;
  const _ModuleCard({required this.icon, required this.color, required this.title, required this.line, required this.onTap, this.warn = false});

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: const EdgeInsets.only(bottom: 10),
      child: InkWell(
        borderRadius: BorderRadius.circular(14),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(children: [
            Container(
              width: 48,
              height: 48,
              decoration: BoxDecoration(color: color.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(12)),
              child: Icon(icon, color: color),
            ),
            const Gap(14),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(title, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
                const SizedBox(height: 3),
                Text(line ?? 'Loading…', style: TextStyle(color: warn ? AppTheme.warning : AppTheme.text2)),
              ]),
            ),
            const Icon(Icons.chevron_right, color: AppTheme.text2),
          ]),
        ),
      ),
    );
  }
}
