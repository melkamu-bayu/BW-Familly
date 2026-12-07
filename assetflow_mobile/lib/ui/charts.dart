import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';

import '../core/format.dart';
import '../core/theme.dart';
import 'kit.dart';

/// Two-series line chart (e.g. revenue vs expenses over periods).
class TwoLineChart extends StatelessWidget {
  final List<String> labels;
  final List<double> a, b;
  final String aLabel, bLabel;
  const TwoLineChart({super.key, required this.labels, required this.a, required this.b, required this.aLabel, required this.bLabel});

  @override
  Widget build(BuildContext context) {
    if (labels.isEmpty) return const EmptyState(title: 'No data for this period', icon: Icons.show_chart);
    LineChartBarData line(List<double> v, Color c) => LineChartBarData(
          spots: [for (var i = 0; i < v.length; i++) FlSpot(i.toDouble(), v[i])],
          isCurved: true,
          preventCurveOverShooting: true,
          color: c,
          barWidth: 2.5,
          dotData: FlDotData(show: v.length < 3),
          belowBarData: BarAreaData(show: true, color: c.withValues(alpha: .08)),
        );
    final step = (labels.length / 4).ceil().clamp(1, 99);
    return Column(children: [
      SizedBox(
        height: 190,
        child: LineChart(LineChartData(
          minY: 0,
          gridData: FlGridData(show: true, drawVerticalLine: false, getDrawingHorizontalLine: (_) => const FlLine(color: AppTheme.border, strokeWidth: 1)),
          borderData: FlBorderData(show: false),
          titlesData: FlTitlesData(
            topTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
            rightTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
            leftTitles: AxisTitles(
              sideTitles: SideTitles(
                showTitles: true,
                reservedSize: 42,
                getTitlesWidget: (v, meta) => Text(Fmt.compact(v), style: const TextStyle(fontSize: 10, color: AppTheme.muted)),
              ),
            ),
            bottomTitles: AxisTitles(
              sideTitles: SideTitles(
                showTitles: true,
                interval: 1,
                getTitlesWidget: (v, meta) {
                  final i = v.toInt();
                  if (i < 0 || i >= labels.length || i % step != 0) return const SizedBox.shrink();
                  return Padding(
                    padding: const EdgeInsets.only(top: 4),
                    child: Text(labels[i], style: const TextStyle(fontSize: 9.5, color: AppTheme.muted)),
                  );
                },
              ),
            ),
          ),
          lineBarsData: [line(a, AppTheme.blue), line(b, AppTheme.danger)],
        )),
      ),
      const Gap(8),
      Row(mainAxisAlignment: MainAxisAlignment.center, children: [
        _Legend(color: AppTheme.blue, label: aLabel),
        const Gap(16),
        _Legend(color: AppTheme.danger, label: bLabel),
      ]),
    ]);
  }
}

/// Horizontal comparison bars (label + two values) — readable on phones.
class PairBars extends StatelessWidget {
  final List<({String label, double a, double b})> rows;
  final String aLabel, bLabel;
  const PairBars({super.key, required this.rows, required this.aLabel, required this.bLabel});

  @override
  Widget build(BuildContext context) {
    if (rows.isEmpty) return const EmptyState(title: 'No data yet', icon: Icons.bar_chart);
    final max = rows.fold<double>(1, (m, r) => [m, r.a, r.b].reduce((x, y) => x > y ? x : y));
    Widget bar(double v, Color c) => ClipRRect(
          borderRadius: BorderRadius.circular(4),
          child: LinearProgressIndicator(value: v / max, minHeight: 7, color: c, backgroundColor: AppTheme.background),
        );
    return Column(children: [
      for (final r in rows)
        Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(child: Text(r.label, style: const TextStyle(fontWeight: FontWeight.w600))),
              Text(Fmt.compact(r.a - r.b), style: TextStyle(fontWeight: FontWeight.w700, color: r.a - r.b < 0 ? AppTheme.danger : AppTheme.success)),
            ]),
            const Gap(5),
            bar(r.a, AppTheme.blue),
            const Gap(3),
            bar(r.b, AppTheme.danger.withValues(alpha: .65)),
          ]),
        ),
      Row(mainAxisAlignment: MainAxisAlignment.center, children: [
        _Legend(color: AppTheme.blue, label: aLabel),
        const Gap(16),
        _Legend(color: AppTheme.danger, label: bLabel),
      ]),
    ]);
  }
}

class _Legend extends StatelessWidget {
  final Color color;
  final String label;
  const _Legend({required this.color, required this.label});
  @override
  Widget build(BuildContext context) => Row(mainAxisSize: MainAxisSize.min, children: [
        Container(width: 10, height: 10, decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(3))),
        const Gap(5),
        Text(label, style: const TextStyle(fontSize: 12, color: AppTheme.text2)),
      ]);
}
