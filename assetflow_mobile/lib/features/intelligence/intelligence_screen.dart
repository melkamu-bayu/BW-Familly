import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/api.dart';
import '../../ui/kit.dart';
import '../../ui/perm.dart';

/// BW AI Business Intelligence (admin web: Intelligence.tsx).
/// Every figure is computed by the server from recorded transactions; the app
/// only displays it. No AI keys or provider calls exist in the app.
typedef Json = Map<String, dynamic>;

final biOverviewProvider = FutureProvider.autoDispose<Json>((ref) async => (await Api.get('/intelligence/overview')) as Json);
final biAlertsProvider = FutureProvider.autoDispose<Json>((ref) async => (await Api.get('/intelligence/alerts')) as Json);
final biMarketProvider = FutureProvider.autoDispose<Json>((ref) async => (await Api.get('/intelligence/market')) as Json);
final biForecastProvider = FutureProvider.autoDispose.family<Json, int>(
    (ref, h) async => (await Api.get('/intelligence/forecasts', query: {'horizon': h})) as Json);
final biPlanProvider = FutureProvider.autoDispose.family<Json, String>(
    (ref, h) async => (await Api.get('/intelligence/plans', query: {'horizon': h})) as Json);
final biBaselineProvider = FutureProvider.autoDispose<Json>((ref) async => (await Api.get('/intelligence/simulator/baseline')) as Json);

num _n(Object? v) => v is num ? v : num.tryParse('${v ?? ''}') ?? 0;
List _l(Object? v) => v is List ? v : const [];
String _s(Object? v) => v == null ? '—' : '$v';
String _human(Object? v) {
  final s = '${v ?? ''}'.replaceAll('_', ' ');
  return s.isEmpty ? '—' : s[0].toUpperCase() + s.substring(1);
}

Tone _sevTone(Object? s) => switch (s) { 'critical' || 'high' => Tone.negative, 'medium' => Tone.warning, _ => Tone.info };

class IntelligenceScreen extends ConsumerStatefulWidget {
  const IntelligenceScreen({super.key});
  @override
  ConsumerState<IntelligenceScreen> createState() => _IntelligenceScreenState();
}

class _IntelligenceScreenState extends ConsumerState<IntelligenceScreen> {
  String _tab = 'overview';
  int _horizon = 12;
  String _plan = '90d';

  static const _tabs = [
    ('overview', 'Overview'),
    ('forecast', 'Forecasts'),
    ('risks', 'Risks'),
    ('market', 'Market'),
    ('advisor', 'Advisor'),
    ('plan', 'Growth plan'),
    ('sim', 'What-if'),
  ];

  void _refresh() {
    ref.invalidate(biOverviewProvider);
    ref.invalidate(biAlertsProvider);
    ref.invalidate(biMarketProvider);
    ref.invalidate(biForecastProvider(_horizon));
    ref.invalidate(biPlanProvider(_plan));
    ref.invalidate(biBaselineProvider);
  }

  @override
  Widget build(BuildContext context) {
    if (!ref.can('intelligence', 'read')) {
      return const PageScaffold(
        title: 'Business Intelligence',
        showBack: true,
        children: [EmptyState(title: 'No access', message: 'Only management roles can view Business Intelligence.', icon: Icons.lock_outline)],
      );
    }
    return PageScaffold(
      title: 'BW AI Business Intelligence',
      showBack: true,
      onRefresh: _tab == 'advisor' ? null : () async => _refresh(),
      children: [
        SingleChildScrollView(
          key: const Key('bi-tabs'),
          scrollDirection: Axis.horizontal,
          child: Row(children: [
            for (final t in _tabs)
              Padding(
                padding: const EdgeInsets.only(right: 6),
                child: ChoiceChip(label: Text(t.$2), selected: _tab == t.$1, onSelected: (_) => setState(() => _tab = t.$1)),
              ),
          ]),
        ),
        const Gap(12),
        ...switch (_tab) {
          'forecast' => _forecasts(),
          'risks' => _risks(),
          'market' => _market(),
          'advisor' => [const _Advisor()],
          'plan' => _planner(),
          'sim' => [const _Simulator()],
          _ => _overview(),
        },
      ],
    );
  }

  Widget _coverage(Json cov) {
    final none = _n(cov['revenue_rows']) + _n(cov['expense_rows']) == 0;
    return Container(
      key: const Key('bi-coverage'),
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(color: none ? const Color(0xFFFFF4E5) : const Color(0xFFEAF2FD), borderRadius: BorderRadius.circular(10)),
      child: Text(
        none
            ? 'No revenue or expenses are recorded yet. Figures show 0, and anything that needs history is marked "insufficient data" instead of being estimated.'
            : 'Data: ${cov['revenue_rows']} revenue and ${cov['expense_rows']} expense records, ${Fmt.date(cov['first_date'])} – ${Fmt.date(cov['last_date'])} (${cov['complete_months']} complete months).',
        style: TextStyle(color: none ? const Color(0xFF8A5A00) : AppTheme.navy, fontSize: 13),
      ),
    );
  }

  Widget _bullets(List items) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final t in items)
            Padding(
              padding: const EdgeInsets.only(bottom: 4),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [const Text('•  '), Expanded(child: Text('$t'))]),
            ),
        ],
      );

  Widget _label(String t) => Padding(
        padding: const EdgeInsets.only(top: 8, bottom: 4),
        child: Text(t, style: const TextStyle(fontWeight: FontWeight.w700, color: AppTheme.text2, fontSize: 13)),
      );

  List<Widget> _overview() => [
        AsyncBlock<Json>(
          value: ref.watch(biOverviewProvider),
          onRetry: () => ref.invalidate(biOverviewProvider),
          builder: (d) {
            final l12 = d['last_12_months'] as Json;
            final health = d['health'] as Json;
            final cash = d['cash'] as Json;
            final util = d['utilization'] as Json;
            final sum = d['summary'] as Json;
            final runway = (cash['runway_months'] as Json)['value'];
            return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              _coverage(d['coverage'] as Json),
              SectionCard(
                key: const Key('bi-summary'),
                title: 'Executive summary',
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(_s(sum['headline']), style: const TextStyle(fontWeight: FontWeight.w600)),
                  _label('Needs attention'),
                  _bullets(_l(sum['needs_attention'])),
                  _label('Going well'),
                  _bullets(_l(sum['going_well'])),
                  _label('Deteriorating'),
                  _bullets(_l(sum['deteriorating'])),
                  _label('Priorities'),
                  _bullets(_l(sum['priorities'])),
                ]),
              ),
              const Gap(12),
              KpiGrid(tiles: [
                KpiTile(
                  label: 'Health score',
                  value: health['score'] == null ? 'Insufficient data' : '${health['score']} / 100',
                  sub: health['score'] == null ? null : _human(health['band']),
                ),
                KpiTile(label: 'Revenue (12 months)', value: Fmt.money(_n(l12['revenue']))),
                KpiTile(
                  label: 'Net profit (12 months)',
                  value: Fmt.money(_n(l12['net_profit'])),
                  sub: 'Margin ${Fmt.percent(l12['net_margin_pct'] as num?)}',
                  tone: _n(l12['net_profit']) >= 0 ? Tone.positive : Tone.negative,
                ),
                KpiTile(label: 'Cash & bank', value: Fmt.money(_n((cash['cash_and_bank'] as Json)['value'])), sub: runway == null ? 'Runway: insufficient data' : 'Runway ≈ $runway months'),
                KpiTile(label: 'Gross profit (12 months)', value: Fmt.money(_n(l12['gross_profit']))),
                KpiTile(
                  label: 'Asset utilization',
                  value: util['utilization_pct'] == null ? 'Insufficient data' : Fmt.percent(util['utilization_pct'] as num?),
                  sub: '${util['earning_assets']} of ${util['active_assets']} earning (30 days)',
                ),
              ]),
              const Gap(12),
              SectionCard(
                title: 'Comparisons',
                child: Column(children: [
                  for (final c in _l(d['comparisons']))
                    InfoRow(
                      _s(c['label']),
                      c['status'] == 'ok' ? 'Revenue ${Fmt.percent((c['change'] as Json)['revenue_pct'] as num?)}' : 'insufficient data',
                    ),
                ]),
              ),
              const Gap(12),
              SectionCard(
                title: 'Revenue streams (12 months)',
                child: _l(d['revenue_streams']).isEmpty
                    ? const Text('No revenue recorded in the last 12 months.', style: TextStyle(color: AppTheme.text2))
                    : Column(children: [
                        for (final r in _l(d['revenue_streams']))
                          InfoRow('${_human(r['business_code'])} · ${_human(r['category'])}', '${Fmt.money(_n(r['revenue']))} (${Fmt.percent(r['share_pct'] as num?)})'),
                      ]),
              ),
              const Gap(12),
              SectionCard(
                title: 'Business lines (12 months)',
                child: Column(children: [
                  for (final b in _l(d['business_lines'])) InfoRow(_s(b['name']), Fmt.money(_n(b['net_profit']))),
                ]),
              ),
            ]);
          },
        ),
      ];

  List<Widget> _forecasts() => [
        SegmentedButton<int>(
          showSelectedIcon: false,
          segments: const [
            ButtonSegment(value: 3, label: Text('3 m')),
            ButtonSegment(value: 6, label: Text('6 m')),
            ButtonSegment(value: 12, label: Text('12 m')),
            ButtonSegment(value: 24, label: Text('24 m')),
          ],
          selected: {_horizon},
          onSelectionChanged: (s) => setState(() => _horizon = s.first),
        ),
        const Gap(12),
        AsyncBlock<Json>(
          value: ref.watch(biForecastProvider(_horizon)),
          onRetry: () => ref.invalidate(biForecastProvider(_horizon)),
          builder: (d) {
            final metrics = d['metrics'] as Json;
            return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              _coverage(d['coverage'] as Json),
              for (final e in metrics.entries) ...[
                SectionCard(
                  key: Key('bi-forecast-${e.key}'),
                  title: _s((e.value as Json)['label']),
                  child: _forecastBody(e.value as Json),
                ),
                const Gap(12),
              ],
              SectionCard(title: 'Assumptions', child: _bullets(_l(d['assumptions']))),
            ]);
          },
        ),
      ];

  Widget _forecastBody(Json f) {
    if (f['status'] != 'ok') {
      final prefix = f['status'] == 'not_supported' ? 'Not available yet' : 'Insufficient data';
      return Text('$prefix: ${_s(f['reason'])}', style: const TextStyle(color: AppTheme.text2));
    }
    String fmt(Object? v) => f['unit'] == '%' ? '${_n(v).toStringAsFixed(1)}%' : Fmt.money(_n(v));
    final hist = _l(f['history']);
    final fc = _l(f['forecast']);
    final last = fc.isEmpty ? null : fc.last as Json;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      _ForecastChart(history: hist, forecast: fc),
      const Gap(6),
      Text('${f['method_label']} · ${f['horizon_provided']} months', style: const TextStyle(fontSize: 12, color: AppTheme.text2)),
      if (last != null)
        Text('${last['period']}: ${fmt(last['value'])} (80% range ${fmt(last['lo80'])} – ${fmt(last['hi80'])})',
            style: const TextStyle(fontSize: 12)),
      for (final l in _l(f['limitations'])) Text('⚠ $l', style: const TextStyle(fontSize: 12, color: Color(0xFF8A5A00))),
    ]);
  }

  List<Widget> _risks() => [
        AsyncBlock<Json>(
          value: ref.watch(biAlertsProvider),
          onRetry: () => ref.invalidate(biAlertsProvider),
          builder: (d) {
            final items = _l(d['items']);
            if (items.isEmpty) return const EmptyState(title: 'No alerts');
            return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              for (final a in items) ...[
                SectionCard(
                  key: ValueKey('bi-alert:${a['key']}'),
                  title: _s(a['title']),
                  trailing: StatusPill(_s(a['severity']), tone: _sevTone(a['severity'])),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(_s(a['what_happened'])),
                    _label('Why it matters'),
                    Text(_s(a['why_it_matters'])),
                    if (a['estimated_impact_etb'] != null) ...[
                      _label('Estimated impact'),
                      Text('${Fmt.money(_n(a['estimated_impact_etb']))} (${a['impact_basis']})'),
                    ],
                    _label('Action · ${a['urgency']}'),
                    Text(_s(a['recommended_action'])),
                  ]),
                ),
                const Gap(10),
              ],
            ]);
          },
        ),
      ];

  List<Widget> _market() => [
        AsyncBlock<Json>(
          value: ref.watch(biMarketProvider),
          onRetry: () => ref.invalidate(biMarketProvider),
          builder: (d) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(_s(d['note']), style: const TextStyle(fontSize: 12, color: AppTheme.text2)),
            const Gap(10),
            for (final i in _l(d['items'])) ...[
              SectionCard(
                key: ValueKey('bi-research:${i['slug']}'),
                title: _s(i['title']),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('${i['publisher']} · ${i['published_on'] == null ? 'date not stated' : Fmt.date(i['published_on'])} · ${_human(i['fact_type'])}',
                      style: const TextStyle(fontSize: 12, color: AppTheme.text2)),
                  const Gap(6),
                  _bullets(_l(i['findings'])),
                  if (i['implications'] != null) ...[
                    _label('Interpretation (AI hypothesis, not a fact)'),
                    Text(_s(i['implications'])),
                  ],
                  const Gap(6),
                  Row(children: [
                    Expanded(child: SelectableText('${i['url']}', style: const TextStyle(fontSize: 11, color: AppTheme.blue))),
                    IconButton(
                      tooltip: 'Copy source link',
                      icon: const Icon(Icons.copy, size: 18),
                      onPressed: () {
                        Clipboard.setData(ClipboardData(text: '${i['url']}'));
                        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Source link copied')));
                      },
                    ),
                  ]),
                ]),
              ),
              const Gap(10),
            ],
          ]),
        ),
      ];

  List<Widget> _planner() => [
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(children: [
            for (final h in const [('30d', '30 days'), ('90d', '90 days'), ('6m', '6 months'), ('12m', '12 months'), ('36m', '3 years')])
              Padding(
                padding: const EdgeInsets.only(right: 6),
                child: ChoiceChip(label: Text(h.$2), selected: _plan == h.$1, onSelected: (_) => setState(() => _plan = h.$1)),
              ),
          ]),
        ),
        const Gap(12),
        AsyncBlock<Json>(
          value: ref.watch(biPlanProvider(_plan)),
          onRetry: () => ref.invalidate(biPlanProvider(_plan)),
          builder: (p) {
            final sc = p['scenarios'] as Json;
            return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              SectionCard(title: _s(p['title']), child: _bullets(_l(p['objectives']))),
              const Gap(12),
              KpiGrid(tiles: [
                for (final k in const ['conservative', 'base', 'optimistic'])
                  KpiTile(label: '${_human(k)} (quantified)', value: Fmt.money(_n((sc[k] as Json)['annual_benefit_quantified']))),
              ]),
              Text(_s(p['scenario_note']), style: const TextStyle(fontSize: 12, color: AppTheme.text2)),
              const Gap(12),
              for (final (idx, i) in _l(p['initiatives']).indexed) ...[
                SectionCard(
                  key: ValueKey('bi-initiative:${i['key']}'),
                  title: '#${idx + 1} ${i['title']}',
                  trailing: StatusPill('score ${i['score']}', tone: Tone.info),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(_s(i['objective'])),
                    _label('Actions'),
                    _bullets(_l(i['actions'])),
                    if (i['quantified'] != null) Text('Quantified: ${(i['quantified'] as Json)['basis']}', style: const TextStyle(fontSize: 12))
                    else if (_l(i['inputs_needed']).isNotEmpty)
                      Text('Not quantified – needs: ${_l(i['inputs_needed']).join('; ')}', style: const TextStyle(fontSize: 12, color: Color(0xFF8A5A00))),
                  ]),
                ),
                const Gap(10),
              ],
              Text(_s(p['disclaimer']), style: const TextStyle(fontSize: 12, color: AppTheme.text2)),
            ]);
          },
        ),
      ];
}

/* ---------------- Advisor ---------------- */

class _Advisor extends ConsumerStatefulWidget {
  const _Advisor();
  @override
  ConsumerState<_Advisor> createState() => _AdvisorState();
}

class _AdvisorState extends ConsumerState<_Advisor> {
  final _ctrl = TextEditingController();
  final List<(String, Json?)> _msgs = [];
  String? _conv;
  bool _busy = false;
  String? _error;

  static const _samples = ['How is the business performing?', 'What are the biggest risks?', 'Which assets are underutilized?', 'What happens if fuel prices increase by 20%?'];

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  Future<void> _ask(String q) async {
    if (q.trim().isEmpty || _busy) return;
    setState(() {
      _msgs.add((q, null));
      _busy = true;
      _error = null;
      _ctrl.clear();
    });
    try {
      final r = (await Api.post('/intelligence/advisor', {'question': q, if (_conv != null) 'conversation_id': _conv})) as Json;
      if (!mounted) return;
      setState(() {
        _conv = r['conversation_id'] as String?;
        _msgs.add(('', r));
      });
    } catch (e) {
      if (mounted) setState(() => _error = describeApiError(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Text('Answers come from recorded data, approved market research and the forecasting engine. English and Amharic questions are understood.',
          style: TextStyle(fontSize: 12, color: AppTheme.text2)),
      const Gap(10),
      if (_msgs.isEmpty)
        Wrap(spacing: 6, runSpacing: 6, children: [for (final s in _samples) ActionChip(label: Text(s), onPressed: () => _ask(s))]),
      for (final (idx, m) in _msgs.indexed)
        m.$2 == null
            ? Align(
                alignment: Alignment.centerRight,
                child: Container(
                  margin: const EdgeInsets.only(bottom: 8, left: 40),
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(color: const Color(0xFFEAF2FD), borderRadius: BorderRadius.circular(12)),
                  child: Text(m.$1),
                ),
              )
            : _answer(m.$2!, idx),
      if (_busy) const Padding(padding: EdgeInsets.all(8), child: Text('Analysing…', style: TextStyle(color: AppTheme.text2))),
      if (_error != null) FormErrorBanner(_error!),
      const Gap(8),
      Row(children: [
        Expanded(
          child: TextField(
            key: const Key('bi-ask'),
            controller: _ctrl,
            maxLength: 1000,
            decoration: const InputDecoration(hintText: 'Ask a question (English or አማርኛ)', counterText: ''),
            onSubmitted: _ask,
          ),
        ),
        const Gap(8),
        IconButton.filled(key: const Key('bi-send'), onPressed: _busy ? null : () => _ask(_ctrl.text), icon: const Icon(Icons.send)),
      ]),
    ]);
  }

  Widget _answer(Json r, int idx) {
    final table = r['table'] as Json?;
    return Container(
      key: ValueKey('bi-answer:$idx'),
      margin: const EdgeInsets.only(bottom: 8, right: 16),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(color: const Color(0xFFF3F5F9), borderRadius: BorderRadius.circular(12)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(_s(r['text'])),
        if (table != null && _l(table['rows']).isNotEmpty) ...[
          const Gap(8),
          for (final row in _l(table['rows']).take(6))
            Padding(
              padding: const EdgeInsets.only(bottom: 4),
              child: Text([for (final v in row as List) v is num ? Fmt.number(v) : '$v'].join(' · '), style: const TextStyle(fontSize: 12)),
            ),
        ],
        for (final a in _l(r['actions'])) Text('→ $a', style: const TextStyle(fontSize: 13)),
        if (r['uncertainty'] != null) ...[const Gap(4), Text('Uncertainty: ${r['uncertainty']}', style: const TextStyle(fontSize: 12, color: AppTheme.text2))],
        if (_l(r['sources']).isNotEmpty)
          Text('Sources: ${_l(r['sources']).map((s) => '${s['publisher']} (${s['published_on'] ?? 'n.d.'})').join('; ')}',
              style: const TextStyle(fontSize: 11, color: AppTheme.text2)),
      ]),
    );
  }
}

/* ---------------- Simulator ---------------- */

class _Simulator extends ConsumerStatefulWidget {
  const _Simulator();
  @override
  ConsumerState<_Simulator> createState() => _SimulatorState();
}

class _SimulatorState extends ConsumerState<_Simulator> {
  final _c = {
    for (final k in const [
      'monthly_revenue', 'monthly_direct_costs', 'monthly_operating_costs', 'starting_cash',
      'price_change_pct', 'purchase_cost_change_pct', 'operating_cost_change_pct', 'revenue_growth_pct_per_year',
      'loan_amount', 'loan_interest_rate_pct', 'loan_term_months',
    ])
      k: TextEditingController(),
  };
  Json? _result;
  String? _error;
  bool _busy = false;

  static const _baseFields = [('monthly_revenue', 'Monthly revenue (ETB)'), ('monthly_direct_costs', 'Monthly direct costs (ETB)'), ('monthly_operating_costs', 'Monthly operating costs (ETB)'), ('starting_cash', 'Starting cash (ETB)')];
  static const _assumptionFields = [
    ('price_change_pct', 'Price / rate change %'), ('purchase_cost_change_pct', 'Fuel, parts & purchase cost change %'),
    ('operating_cost_change_pct', 'Other operating cost change %'), ('revenue_growth_pct_per_year', 'Volume growth % per year'),
    ('loan_amount', 'Loan amount (ETB)'), ('loan_interest_rate_pct', 'Loan interest % per year'), ('loan_term_months', 'Loan term (months)'),
  ];

  @override
  void dispose() {
    for (final c in _c.values) {
      c.dispose();
    }
    super.dispose();
  }

  num _v(String k) => num.tryParse(_c[k]!.text.replaceAll(',', '')) ?? 0;

  Future<void> _run(bool fromRecords) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final body = {
        'baseline': fromRecords ? null : {for (final f in _baseFields) f.$1: _v(f.$1)},
        'assumptions': {'months': 12, for (final f in _assumptionFields) f.$1: _v(f.$1)},
      };
      final r = (await Api.post('/intelligence/simulate', body)) as Json;
      if (mounted) setState(() => _result = r);
    } catch (e) {
      if (mounted) setState(() => _error = describeApiError(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _field(String key, String label) => FieldGap(TextField(
        key: Key('sim-$key'),
        controller: _c[key],
        keyboardType: const TextInputType.numberWithOptions(decimal: true, signed: true),
        decoration: InputDecoration(labelText: label),
      ));

  @override
  Widget build(BuildContext context) {
    return AsyncBlock<Json>(
      value: ref.watch(biBaselineProvider),
      onRetry: () => ref.invalidate(biBaselineProvider),
      builder: (b) {
        final fromRecords = b['available'] == true;
        final r = _result;
        final totals = r?['totals'] as Json?;
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Container(
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(color: const Color(0xFFFFF4E5), borderRadius: BorderRadius.circular(10)),
            child: const Text('Simulation only: nothing here is written to revenue, expenses or account balances.', style: TextStyle(color: Color(0xFF8A5A00))),
          ),
          const Gap(12),
          SectionCard(
            title: fromRecords ? 'Baseline from recorded months' : 'Baseline (your assumptions)',
            child: fromRecords
                ? Column(children: [
                    for (final f in _baseFields) InfoRow(f.$2.replaceAll(' (ETB)', ''), Fmt.money(_n((b['baseline'] as Json)[f.$1]))),
                  ])
                : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                    Text(_s(b['reason']), style: const TextStyle(fontSize: 12, color: AppTheme.text2)),
                    const Gap(8),
                    for (final f in _baseFields) _field(f.$1, f.$2),
                  ]),
          ),
          const Gap(12),
          SectionCard(
            title: 'Assumptions',
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              for (final f in _assumptionFields) _field(f.$1, f.$2),
              SubmitButton(label: 'Run simulation', busy: _busy, onPressed: () => _run(fromRecords)),
            ]),
          ),
          if (_error != null) ...[const Gap(8), FormErrorBanner(_error!)],
          if (r != null && totals != null) ...[
            const Gap(12),
            SectionCard(
              key: const Key('bi-sim-result'),
              title: _s(r['label']),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                InfoRow('Net profit (12 months)', Fmt.money(_n(totals['net_profit']))),
                InfoRow('Baseline net profit', Fmt.money(_n(totals['baseline_net_profit']))),
                InfoRow('Change vs baseline', Fmt.money(_n(totals['change_vs_baseline'])),
                    valueColor: _n(totals['change_vs_baseline']) >= 0 ? AppTheme.green : AppTheme.red),
                InfoRow('Ending cash', Fmt.money(_n(totals['ending_cash']))),
                if (r['break_even_monthly_revenue'] != null) InfoRow('Break-even revenue / month', Fmt.money(_n(r['break_even_monthly_revenue']))),
                if (r['loan_monthly_payment'] != null) InfoRow('Loan payment / month', Fmt.money(_n(r['loan_monthly_payment']))),
                for (final w in _l(r['warnings'])) Text('⚠ $w', style: const TextStyle(color: AppTheme.red, fontSize: 13)),
              ]),
            ),
          ],
        ]);
      },
    );
  }
}

/// Actual history, forecast and its 80% range on one chart.
class _ForecastChart extends StatelessWidget {
  final List history, forecast;
  const _ForecastChart({required this.history, required this.forecast});

  @override
  Widget build(BuildContext context) {
    final n = history.length;
    final labels = [for (final h in history) '${h['period']}', for (final p in forecast) '${p['period']}'];
    List<FlSpot> spots(Iterable<double?> v) => [
          for (final (i, y) in v.indexed) y == null ? FlSpot.nullSpot : FlSpot(i.toDouble(), y),
        ];
    final actual = spots([for (final h in history) _n(h['actual']).toDouble(), for (final _ in forecast) null]);
    // The forecast line starts at the last actual point so the two connect.
    final fc = spots([
      for (var i = 0; i < n; i++) i == n - 1 ? _n(history[i]['actual']).toDouble() : null,
      for (final p in forecast) _n(p['value']).toDouble(),
    ]);
    final lo = spots([for (var i = 0; i < n; i++) null, for (final p in forecast) _n(p['lo80']).toDouble()]);
    final hi = spots([for (var i = 0; i < n; i++) null, for (final p in forecast) _n(p['hi80']).toDouble()]);
    final all = [...actual, ...fc, ...lo, ...hi].where((s) => s.isNotNull()).map((s) => s.y);
    final minY = all.isEmpty ? 0.0 : all.reduce((a, b) => a < b ? a : b);
    LineChartBarData line(List<FlSpot> s, Color c, {bool dashed = false, double width = 2.5}) => LineChartBarData(
          spots: s,
          color: c,
          barWidth: width,
          dashArray: dashed ? [5, 4] : null,
          dotData: const FlDotData(show: false),
        );
    final step = (labels.length / 4).ceil().clamp(1, 99);
    return Column(children: [
      SizedBox(
        height: 190,
        child: LineChart(LineChartData(
          minY: minY >= 0 ? 0 : null,
          gridData: FlGridData(show: true, drawVerticalLine: false, getDrawingHorizontalLine: (_) => const FlLine(color: AppTheme.border, strokeWidth: 1)),
          borderData: FlBorderData(show: false),
          lineTouchData: const LineTouchData(enabled: false),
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
                  return Padding(padding: const EdgeInsets.only(top: 4), child: Text(labels[i], style: const TextStyle(fontSize: 9.5, color: AppTheme.muted)));
                },
              ),
            ),
          ),
          lineBarsData: [
            line(lo, AppTheme.blue.withValues(alpha: .35), width: 1),
            line(hi, AppTheme.blue.withValues(alpha: .35), width: 1),
            line(actual, AppTheme.ink),
            line(fc, AppTheme.blue, dashed: true),
          ],
        )),
      ),
      const Gap(6),
      const Text('Solid: actual · dashed: forecast · thin lines: 80% range', style: TextStyle(fontSize: 11, color: AppTheme.muted)),
    ]);
  }
}
