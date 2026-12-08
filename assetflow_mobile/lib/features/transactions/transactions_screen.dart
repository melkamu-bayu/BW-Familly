import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/api.dart';
import '../../data/entities.dart';
import '../../data/providers.dart';
import '../../ui/kit.dart';
import '../../ui/select.dart';
import '../../ui/perm.dart';
import 'transaction_form.dart';

/// Revenue & expense ledger (admin web: Transactions.tsx).
class TransactionsScreen extends ConsumerStatefulWidget {
  const TransactionsScreen({super.key});

  @override
  ConsumerState<TransactionsScreen> createState() => _TransactionsScreenState();
}

class _TransactionsScreenState extends ConsumerState<TransactionsScreen> {
  TxnQuery _q = const TxnQuery(kind: 'revenue');

  void _set(TxnQuery q) => setState(() => _q = q.copyWith(page: 1));

  @override
  Widget build(BuildContext context) {
    final rows = ref.watch(txnsProvider(_q));
    final units = ref.watch(businessUnitsProvider).valueOrNull ?? const <BusinessUnit>[];
    final accounts = ref.watch(accountsProvider).valueOrNull ?? const <Account>[];
    final unitName = {for (final u in units) u.id: u.name};
    final accountName = {for (final a in accounts) a.id: a.name};
    final canCreate = ref.can(_q.kind, 'create');
    final categories = _q.kind == 'revenue' ? revenueCategories : [...expenseCategories, 'inventory_purchase', 'project_expense'];
    final filtersOn = _q.unitId != null || _q.category != null || _q.dateFrom != null;

    return PageScaffold(
      title: 'Revenue & Expenses',
      onRefresh: () async {
        ref.invalidate(txnsProvider(_q));
        try {
          await ref.read(txnsProvider(_q).future);
        } catch (_) {}
      },
      floatingActionButton: canCreate
          ? FloatingActionButton.extended(
              onPressed: () => openTransactionForm(context, ref, kind: _q.kind, unitId: _q.unitId),
              icon: const Icon(Icons.add),
              label: Text(_q.kind == 'revenue' ? 'Revenue' : 'Expense'),
            )
          : null,
      children: [
        SegmentedButton<String>(
          segments: const [
            ButtonSegment(value: 'revenue', label: Text('Revenue'), icon: Icon(Icons.trending_up)),
            ButtonSegment(value: 'expense', label: Text('Expenses'), icon: Icon(Icons.trending_down)),
          ],
          selected: {_q.kind},
          onSelectionChanged: (s) => setState(() => _q = TxnQuery(kind: s.first, unitId: _q.unitId, dateFrom: _q.dateFrom, dateTo: _q.dateTo)),
        ),
        const Gap(10),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: Row(children: [
            _FilterChip(
              label: _q.unitId == null ? 'All units' : (unitName[_q.unitId] ?? 'Unit'),
              active: _q.unitId != null,
              onTap: () async {
                final v = await _pick(context, 'Business unit', {for (final u in units) u.id: '${u.name} · ${u.categoryName}'}, _q.unitId);
                if (v != null) _set(v.isEmpty ? _q.copyWith(clearUnit: true) : _q.copyWith(unitId: v));
              },
            ),
            _FilterChip(
              label: _q.category == null ? 'All categories' : Fmt.humanize(_q.category),
              active: _q.category != null,
              onTap: () async {
                final v = await _pick(context, 'Category', {for (final c in categories) c: Fmt.humanize(c)}, _q.category);
                if (v != null) _set(v.isEmpty ? _q.copyWith(clearCategory: true) : _q.copyWith(category: v));
              },
            ),
            _FilterChip(
              label: _q.dateFrom == null ? 'Any date' : '${Fmt.date(_q.dateFrom)} – ${Fmt.date(_q.dateTo)}',
              active: _q.dateFrom != null,
              onTap: () async {
                final now = DateTime.now();
                final r = await showDateRangePicker(
                  context: context,
                  firstDate: DateTime(2000),
                  lastDate: now,
                  initialDateRange: _q.dateFrom == null ? null : DateTimeRange(start: DateTime.parse(_q.dateFrom!), end: DateTime.parse(_q.dateTo ?? _q.dateFrom!)),
                );
                if (r != null) _set(_q.copyWith(dateFrom: Fmt.isoDate(r.start), dateTo: Fmt.isoDate(r.end)));
              },
            ),
            if (filtersOn)
              TextButton(onPressed: () => setState(() => _q = TxnQuery(kind: _q.kind)), child: const Text('Clear')),
          ]),
        ),
        const Gap(8),
        AsyncBlock<List<Txn>>(
          value: rows,
          onRetry: () => ref.invalidate(txnsProvider(_q)),
          builder: (list) {
            if (list.isEmpty) {
              return EmptyState(
                title: filtersOn ? 'Nothing matches these filters' : 'No ${_q.kind == 'revenue' ? 'revenue' : 'expenses'} recorded yet',
                icon: Icons.receipt_long_outlined,
              );
            }
            final total = list.fold<double>(0, (s, t) => s + t.amount);
            return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Padding(
                padding: const EdgeInsets.only(bottom: 6),
                child: Text('${list.length} ${list.length == 1 ? 'entry' : 'entries'} on this page · ${Fmt.money(total)}', style: const TextStyle(color: AppTheme.text2)),
              ),
              Card(
                child: Column(children: [
                  for (final t in list) ...[
                    ListTile(
                      title: Text(Fmt.humanize(t.category), style: const TextStyle(fontWeight: FontWeight.w600)),
                      subtitle: Text('${unitName[t.businessUnitId] ?? '—'} · ${Fmt.date(t.date)}', maxLines: 1, overflow: TextOverflow.ellipsis),
                      trailing: Text(
                        '${_q.kind == 'revenue' ? '+' : '−'}${Fmt.money(t.amount, t.currency)}',
                        style: TextStyle(fontWeight: FontWeight.w800, color: _q.kind == 'revenue' ? AppTheme.success : AppTheme.danger),
                      ),
                      onTap: () => _detail(context, t, unitName[t.businessUnitId], accountName[t.accountId]),
                    ),
                    if (t != list.last) const Divider(height: 1, indent: 16, endIndent: 16),
                  ],
                ]),
              ),
              const Gap(8),
              Row(children: [
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: _q.page > 1 ? () => setState(() => _q = _q.copyWith(page: _q.page - 1)) : null,
                    icon: const Icon(Icons.chevron_left),
                    label: const Text('Previous', maxLines: 1, overflow: TextOverflow.ellipsis),
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 10),
                  child: Text('Page ${_q.page}', style: const TextStyle(color: AppTheme.text2)),
                ),
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: list.length == txnPageSize ? () => setState(() => _q = _q.copyWith(page: _q.page + 1)) : null,
                    icon: const Icon(Icons.chevron_right),
                    iconAlignment: IconAlignment.end,
                    label: const Text('Next', maxLines: 1, overflow: TextOverflow.ellipsis),
                  ),
                ),
              ]),
            ]);
          },
        ),
      ],
    );
  }

  /// Filter picker: same searchable sheet as the form selects, with an
  /// "All" choice ('' = no filter) and the current filter ticked.
  Future<String?> _pick(BuildContext context, String title, Map<String, String> options, String? current) async {
    final picked = await showSelectSheet<String>(
      context,
      title: title,
      items: [const SelectItem('', 'All'), for (final e in options.entries) SelectItem(e.key, e.value)],
      selected: current ?? '',
    );
    return picked?.value;
  }

  Future<void> _detail(BuildContext context, Txn t, String? unit, String? account) async {
    final canDelete = ref.can(_q.kind, 'delete');
    await showFormSheet<void>(
      context,
      title: t.code.isEmpty ? Fmt.humanize(t.category) : t.code,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        InfoRow('Amount', Fmt.money(t.amount, t.currency)),
        InfoRow('Category', Fmt.humanize(t.category)),
        InfoRow('Business unit', unit ?? '—'),
        InfoRow('Account', account ?? '—'),
        InfoRow('Date', Fmt.date(t.date)),
        InfoRow('Status', Fmt.humanize(t.paymentStatus)),
        if (t.description != null) InfoRow('Description', t.description!),
        if (canDelete) ...[
          const Gap(16),
          OutlinedButton.icon(
            style: OutlinedButton.styleFrom(foregroundColor: AppTheme.danger),
            icon: const Icon(Icons.delete_outline),
            label: const Text('Delete entry'),
            onPressed: () async {
              final ok = await confirmAction(
                context,
                title: 'Delete ${t.code}?',
                message: 'This removes ${Fmt.money(t.amount, t.currency)} from reports and recalculates the account balance. '
                    'The entry stays in the audit trail.',
                confirmLabel: 'Delete',
                danger: true,
              );
              if (!ok || !context.mounted) return;
              try {
                await Api.delete('${_q.path}/${t.id}');
                ref.invalidate(txnsProvider);
                ref.invalidate(summaryProvider);
                ref.invalidate(accountsProvider);
                if (context.mounted) {
                  Navigator.pop(context);
                  showSnack(context, 'Entry deleted');
                }
              } catch (e) {
                if (context.mounted) showSnack(context, describeApiError(e), error: true);
              }
            },
          ),
        ],
      ]),
    );
  }
}

class _FilterChip extends StatelessWidget {
  final String label;
  final bool active;
  final VoidCallback onTap;
  const _FilterChip({required this.label, required this.active, required this.onTap});

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(right: 8),
        child: FilterChip(
          label: Text(label, overflow: TextOverflow.ellipsis),
          selected: active,
          onSelected: (_) => onTap(),
          avatar: const Icon(Icons.filter_list, size: 16),
          showCheckmark: false,
        ),
      );
}
