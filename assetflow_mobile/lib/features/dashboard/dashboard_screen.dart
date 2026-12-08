import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/config.dart';
import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/providers.dart';
import '../../state/auth_provider.dart';
import '../../ui/charts.dart';
import '../../ui/kit.dart';
import '../../ui/perm.dart';
import '../transactions/transaction_form.dart';

class DashboardScreen extends ConsumerWidget {
  const DashboardScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final user = ref.watch(authProvider).user;
    final summary = ref.watch(summaryProvider);
    final trend = ref.watch(weeklyTrendProvider);
    final perf = ref.watch(categoryPerformanceProvider);
    final insights = ref.watch(insightsProvider);
    final canShop = ref.can('shop', 'read');
    final lowStock = canShop ? ref.watch(productsProvider) : null;

    Future<void> refresh() async {
      ref.invalidate(summaryProvider);
      ref.invalidate(weeklyTrendProvider);
      ref.invalidate(categoryPerformanceProvider);
      ref.invalidate(insightsProvider);
      ref.invalidate(unreadCountProvider);
      if (canShop) ref.invalidate(productsProvider);
      try {
        await ref.read(summaryProvider.future);
      } catch (_) {
        // The error is shown in the KPI block; nothing else to do here.
      }
    }

    final firstName = (user?.fullName ?? '').split(' ').first;

    return PageScaffold(
      title: AppConfig.appName,
      onRefresh: refresh,
      headerHeight: BrandHeader.heightFor(context),
      header: BrandHeader(
        greeting: firstName.isEmpty ? null : 'Welcome back, $firstName.',
        unread: ref.watch(unreadCountProvider).valueOrNull ?? 0,
        onNotifications: () => context.push('/notifications'),
      ),
      children: [
        AsyncBlock(
          value: summary,
          onRetry: () => ref.invalidate(summaryProvider),
          builder: (s) => KpiGrid(tiles: [
            KpiTile(label: 'Cash & bank balance', value: Fmt.money(s.cashAndBank, s.currency), sub: 'Across all accounts', icon: Icons.account_balance_wallet_outlined),
            KpiTile(label: 'Revenue this month', value: Fmt.money(s.month.revenue, s.currency), sub: 'Today ${Fmt.money(s.today.revenue, s.currency)}', icon: Icons.trending_up),
            KpiTile(label: 'Expenses this month', value: Fmt.money(s.month.expense, s.currency), sub: 'Today ${Fmt.money(s.today.expense, s.currency)}', icon: Icons.trending_down),
            KpiTile(
              label: 'Net profit this month',
              value: Fmt.money(s.month.profit, s.currency),
              tone: s.month.profit >= 0 ? Tone.positive : Tone.negative,
              sub: 'All time ${Fmt.money(s.allTime.profit, s.currency)}',
              icon: Icons.insights_outlined,
            ),
          ]),
        ),
        if (ref.can('revenue', 'create') || ref.can('expense', 'create'))
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Row(children: [
              if (ref.can('revenue', 'create'))
                Expanded(
                  child: FilledButton.icon(
                    onPressed: () => openTransactionForm(context, ref, kind: 'revenue'),
                    icon: const Icon(Icons.add),
                    label: const Text('Revenue'),
                  ),
                ),
              if (ref.can('revenue', 'create') && ref.can('expense', 'create')) const Gap(8),
              if (ref.can('expense', 'create'))
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: () => openTransactionForm(context, ref, kind: 'expense'),
                    icon: const Icon(Icons.remove),
                    label: const Text('Expense'),
                  ),
                ),
            ]),
          ),
        SectionCard(
          title: 'Last 12 weeks',
          child: AsyncBlock(
            value: trend,
            onRetry: () => ref.invalidate(weeklyTrendProvider),
            loadingHeight: 190,
            builder: (pts) => TwoLineChart(
              labels: [for (final p in pts) p.label],
              a: [for (final p in pts) p.revenue],
              b: [for (final p in pts) p.expense],
              aLabel: 'Revenue',
              bLabel: 'Expenses',
            ),
          ),
        ),
        SectionCard(
          title: 'By business category',
          trailing: TextButton(onPressed: () => context.go('/reports'), child: const Text('Reports')),
          child: AsyncBlock(
            value: perf,
            onRetry: () => ref.invalidate(categoryPerformanceProvider),
            builder: (rows) => PairBars(
              rows: [for (final r in rows) (label: r.category, a: r.revenue, b: r.expense)],
              aLabel: 'Revenue',
              bLabel: 'Expenses',
            ),
          ),
        ),
        SectionCard(
          title: 'Insights',
          child: AsyncBlock(
            value: insights,
            onRetry: () => ref.invalidate(insightsProvider),
            builder: (items) => items.isEmpty
                ? const Text('No insights yet — record some transactions first.', style: TextStyle(color: AppTheme.muted))
                : Column(children: [
                    for (final i in items)
                      Padding(
                        padding: const EdgeInsets.symmetric(vertical: 4),
                        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Icon(i.severity == 'warning' ? Icons.warning_amber_rounded : Icons.lightbulb_outline,
                              size: 18, color: i.severity == 'warning' ? AppTheme.warning : AppTheme.blue),
                          const Gap(8),
                          Expanded(child: Text(i.text)),
                        ]),
                      ),
                  ]),
          ),
        ),
        if (lowStock != null)
          SectionCard(
            title: 'Low stock',
            trailing: TextButton(onPressed: () => context.push('/shop'), child: const Text('Shop')),
            child: AsyncBlock(
              value: lowStock,
              builder: (products) {
                final low = products.where((p) => p.lowStock).toList();
                if (low.isEmpty) return const Text('All products are above their minimum level.', style: TextStyle(color: AppTheme.muted));
                return Column(children: [
                  for (final p in low.take(6))
                    InfoRow(p.name, '${Fmt.number(p.quantity)} ${p.unit} (min ${Fmt.number(p.minStock)})', valueColor: AppTheme.danger),
                ]);
              },
            ),
          ),
      ],
    );
  }
}

/// Home-page header: the BW Familly logo, the product name and the
/// greeting, with the notification bell aligned to the logo.
class BrandHeader extends StatelessWidget {
  final String? greeting;
  final int unread;
  final VoidCallback onNotifications;
  const BrandHeader({super.key, this.greeting, required this.unread, required this.onNotifications});

  /// App-bar height that fits the logo, the one-line title and the
  /// greeting at the current text size.
  static double heightFor(BuildContext context) {
    final scaler = MediaQuery.textScalerOf(context);
    final text = scaler.scale(20) * 1.2 + scaler.scale(14) * 1.35 + 2;
    return (text + 20).clamp(68.0, 120.0);
  }

  @override
  Widget build(BuildContext context) {
    final width = MediaQuery.sizeOf(context).width;
    final logo = width < 360 ? 40.0 : (width < 600 ? 46.0 : 56.0);
    return Row(crossAxisAlignment: CrossAxisAlignment.center, children: [
      Semantics(
        label: 'BW Familly logo',
        image: true,
        child: Image.asset('assets/bw_logo.png', width: logo, height: logo, fit: BoxFit.contain, cacheWidth: 168),
      ),
      const SizedBox(width: 10),
      Expanded(
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          // Always one line: scales down slightly on narrow phones rather
          // than wrapping or being cut off.
          FittedBox(
            fit: BoxFit.scaleDown,
            alignment: Alignment.centerLeft,
            child: Text(
              AppConfig.appName,
              maxLines: 1,
              softWrap: false,
              style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: AppTheme.navy, height: 1.2, letterSpacing: -0.2),
            ),
          ),
          if (greeting != null) ...[
            const SizedBox(height: 2),
            Text(greeting!, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(color: AppTheme.text2, fontSize: 14, fontWeight: FontWeight.w400)),
          ],
        ]),
      ),
      IconButton(
        tooltip: unread > 0 ? 'Notifications, $unread unread' : 'Notifications',
        onPressed: onNotifications,
        icon: Badge(
          isLabelVisible: unread > 0,
          label: Text(unread > 99 ? '99+' : '$unread'),
          child: const Icon(Icons.notifications_outlined, color: AppTheme.navy),
        ),
      ),
    ]);
  }
}
