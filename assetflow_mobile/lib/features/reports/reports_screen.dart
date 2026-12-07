import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/entities.dart';
import '../../data/providers.dart';
import '../../ui/charts.dart';
import '../../ui/kit.dart';
import '../../ui/perm.dart';

/// Financial reports (admin web: Reports.tsx). Read-only.
class ReportsScreen extends ConsumerStatefulWidget {
  const ReportsScreen({super.key});
  @override
  ConsumerState<ReportsScreen> createState() => _ReportsScreenState();
}

class _ReportsScreenState extends ConsumerState<ReportsScreen> {
  String _preset = 'month';
  late DateRange _range = _presetRange('month');
  String _tab = 'pl';

  static DateRange _presetRange(String preset) {
    final now = DateTime.now();
    final to = Fmt.isoDate(now);
    switch (preset) {
      case '30d':
        return (from: Fmt.isoDate(now.subtract(const Duration(days: 29))), to: to);
      case 'quarter':
        return (from: Fmt.isoDate(DateTime(now.year, ((now.month - 1) ~/ 3) * 3 + 1)), to: to);
      case 'year':
        return (from: Fmt.isoDate(DateTime(now.year)), to: to);
      default:
        return (from: Fmt.isoDate(DateTime(now.year, now.month)), to: to);
    }
  }

  Future<void> _pickCustom() async {
    final now = DateTime.now();
    final picked = await showDateRangePicker(
      context: context,
      firstDate: DateTime(2015),
      lastDate: now,
      initialDateRange: DateTimeRange(start: DateTime.parse(_range.from), end: DateTime.parse(_range.to)),
    );
    if (picked != null) {
      setState(() {
        _preset = 'custom';
        _range = (from: Fmt.isoDate(picked.start), to: Fmt.isoDate(picked.end));
      });
    }
  }

  void _refresh() {
    ref.invalidate(plProvider(_range));
    ref.invalidate(plByAssetProvider(_range));
    ref.invalidate(cashFlowProvider(_range));
    ref.invalidate(receivablesProvider);
    ref.invalidate(payablesProvider);
  }

  @override
  Widget build(BuildContext context) {
    if (!ref.can('reports', 'read')) {
      return const PageScaffold(title: 'Reports', children: [EmptyState(title: 'No access', message: 'Your role cannot view reports.', icon: Icons.lock_outline)]);
    }
    return PageScaffold(
      title: 'Reports',
      subtitle: '${Fmt.date(_range.from)} – ${Fmt.date(_range.to)}',
      onRefresh: () async => _refresh(),
      children: [
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(children: [
            for (final p in const [('month', 'This month'), ('30d', 'Last 30 days'), ('quarter', 'This quarter'), ('year', 'This year')])
              Padding(
                padding: const EdgeInsets.only(right: 6),
                child: ChoiceChip(
                  label: Text(p.$2),
                  selected: _preset == p.$1,
                  onSelected: (_) => setState(() {
                    _preset = p.$1;
                    _range = _presetRange(p.$1);
                  }),
                ),
              ),
            ActionChip(avatar: const Icon(Icons.date_range, size: 18), label: Text(_preset == 'custom' ? 'Custom ✓' : 'Custom'), onPressed: _pickCustom),
          ]),
        ),
        const Gap(10),
        SegmentedButton<String>(
          showSelectedIcon: false,
          segments: const [
            ButtonSegment(value: 'pl', label: Text('P&L')),
            ButtonSegment(value: 'asset', label: Text('By asset')),
            ButtonSegment(value: 'cash', label: Text('Cash')),
            ButtonSegment(value: 'owed', label: Text('Owed')),
          ],
          selected: {_tab},
          onSelectionChanged: (s) => setState(() => _tab = s.first),
        ),
        const Gap(12),
        ..._body(),
      ],
    );
  }

  List<Widget> _body() {
    switch (_tab) {
      case 'asset':
        return [
          AsyncBlock<List<PLLine>>(
            value: ref.watch(plByAssetProvider(_range)),
            onRetry: () => ref.invalidate(plByAssetProvider(_range)),
            builder: (rows) => rows.isEmpty ? const EmptyState(title: 'No asset activity in this period') : _plTable(rows),
          ),
        ];
      case 'cash':
        return [
          AsyncBlock<CashFlow>(
            value: ref.watch(cashFlowProvider(_range)),
            onRetry: () => ref.invalidate(cashFlowProvider(_range)),
            builder: (c) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              KpiGrid(tiles: [
                KpiTile(label: 'Cash in', value: Fmt.money(c.inflow), tone: Tone.positive),
                KpiTile(label: 'Cash out', value: Fmt.money(c.outflow), tone: Tone.negative),
                KpiTile(label: 'Net cash flow', value: Fmt.money(c.net), tone: c.net >= 0 ? Tone.positive : Tone.negative),
              ]),
              if (c.points.isNotEmpty)
                SectionCard(
                  title: 'Weekly cash flow',
                  child: TwoLineChart(
                    labels: [for (final p in c.points) p.label],
                    a: [for (final p in c.points) p.inflow],
                    b: [for (final p in c.points) p.outflow],
                    aLabel: 'In',
                    bLabel: 'Out',
                  ),
                ),
            ]),
          ),
        ];
      case 'owed':
        return [
          SectionCard(
            title: 'Receivables — customers owe us',
            child: AsyncBlock<List<Outstanding>>(
              value: ref.watch(receivablesProvider),
              onRetry: () => ref.invalidate(receivablesProvider),
              builder: (rows) => _owed(rows, AppTheme.warning),
            ),
          ),
          SectionCard(
            title: 'Payables — we owe suppliers',
            child: AsyncBlock<List<Outstanding>>(
              value: ref.watch(payablesProvider),
              onRetry: () => ref.invalidate(payablesProvider),
              builder: (rows) => _owed(rows, AppTheme.danger),
            ),
          ),
        ];
      default:
        return [
          AsyncBlock<PLReport>(
            value: ref.watch(plProvider(_range)),
            onRetry: () => ref.invalidate(plProvider(_range)),
            builder: (r) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              KpiGrid(tiles: [
                KpiTile(label: 'Revenue', value: Fmt.money(r.consolidated.revenue), tone: Tone.positive),
                KpiTile(label: 'Expenses', value: Fmt.money(r.consolidated.expenses), tone: Tone.negative),
                KpiTile(label: 'Net profit', value: Fmt.money(r.consolidated.profit), tone: r.consolidated.profit >= 0 ? Tone.positive : Tone.negative),
              ]),
              if (r.byCategory.isNotEmpty) ...[
                const Gap(4),
                const Text('By business category', style: TextStyle(fontWeight: FontWeight.w700)),
                const Gap(6),
                _plTable(r.byCategory),
              ],
            ]),
          ),
        ];
    }
  }

  Widget _plTable(List<PLLine> rows) => Card(
        child: Column(children: [
          for (final l in rows) ...[
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
              child: Row(children: [
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(l.label, style: const TextStyle(fontWeight: FontWeight.w600)),
                    Text('In ${Fmt.money(l.revenue)} · Out ${Fmt.money(l.expenses)}', style: const TextStyle(color: AppTheme.text2, fontSize: 12)),
                  ]),
                ),
                Text(Fmt.money(l.profit), style: TextStyle(fontWeight: FontWeight.w700, color: toneColor(l.profit >= 0 ? Tone.positive : Tone.negative))),
              ]),
            ),
            if (l != rows.last) const Divider(height: 1),
          ],
        ]),
      );

  Widget _owed(List<Outstanding> rows, Color color) {
    if (rows.isEmpty) return const Padding(padding: EdgeInsets.all(8), child: Text('Nothing outstanding', style: TextStyle(color: AppTheme.text2)));
    final total = rows.fold<double>(0, (s, r) => s + r.amount);
    return Column(children: [
      for (final r in rows) InfoRow(r.name, Fmt.money(r.amount), valueColor: color),
      const Divider(),
      InfoRow('Total', Fmt.money(total), valueColor: color),
    ]);
  }
}
