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
import '../../ui/select.dart';
import '../../ui/perm.dart';

const projectCategories = ['equipment', 'fuel', 'labor', 'transportation', 'materials', 'licensing', 'security', 'gold_sale', 'other'];
const projectStatuses = ['planning', 'active', 'suspended', 'completed', 'closed'];

/// Gold-mining project (admin web: Project.tsx).
class ProjectScreen extends ConsumerWidget {
  const ProjectScreen({super.key});

  void _refresh(WidgetRef ref) {
    ref.invalidate(projectDashboardProvider);
    ref.invalidate(projectTxnsProvider);
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final dash = ref.watch(projectDashboardProvider);
    final txns = ref.watch(projectTxnsProvider);
    final canUpdate = ref.can('projects', 'update');
    return PageScaffold(
      title: 'Gold Mining Project',
      showBack: true,
      onRefresh: () async => _refresh(ref),
      floatingActionButton: ref.can('projects', 'create')
          ? FloatingActionButton.extended(
              onPressed: () async {
                final saved = await showFormSheet<bool>(context, title: 'Add project entry', child: const _EntryForm());
                if (saved == true) {
                  _refresh(ref);
                  ref.invalidate(summaryProvider);
                  ref.invalidate(accountsProvider);
                }
              },
              icon: const Icon(Icons.add),
              label: const Text('Add entry'),
            )
          : null,
      children: [
        AsyncBlock<ProjectDashboard>(
          value: dash,
          onRetry: () => ref.invalidate(projectDashboardProvider),
          builder: (d) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            SectionCard(
              title: d.name,
              trailing: StatusPill(d.status),
              child: canUpdate
                  ? Align(
                      alignment: Alignment.centerLeft,
                      child: PopupMenuButton<String>(
                        tooltip: 'Change status',
                        // open just below the trigger instead of covering it
                        position: PopupMenuPosition.under,
                        offset: const Offset(0, kMenuGap),
                        color: Colors.white,
                        surfaceTintColor: Colors.transparent,
                        elevation: 6,
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: const BorderSide(color: AppTheme.border)),
                        constraints: const BoxConstraints(minWidth: 200),
                        itemBuilder: (_) => [
                          for (final s in projectStatuses)
                            if (s != d.status) PopupMenuItem(value: s, child: Text(Fmt.humanize(s))),
                        ],
                        onSelected: (s) async {
                          final ok = await confirmAction(context,
                              title: 'Change project status?',
                              message: 'Set the project status to ${Fmt.humanize(s)}? The change is recorded in the audit trail.',
                              confirmLabel: 'Change');
                          if (!ok) return;
                          try {
                            await Api.patch('/projects/gold-mining/status', {'status': s});
                            if (context.mounted) showSnack(context, 'Project status updated');
                          } catch (e) {
                            if (context.mounted) showSnack(context, describeApiError(e), error: true);
                          }
                          ref.invalidate(projectDashboardProvider);
                        },
                        child: const Padding(
                          padding: EdgeInsets.symmetric(vertical: 6),
                          child: Row(mainAxisSize: MainAxisSize.min, children: [
                            Icon(Icons.swap_horiz, size: 18, color: AppTheme.blue),
                            SizedBox(width: 6),
                            Text('Change status', style: TextStyle(color: AppTheme.blue, fontWeight: FontWeight.w600)),
                          ]),
                        ),
                      ),
                    )
                  : Text('Status: ${Fmt.humanize(d.status)}'),
            ),
            KpiGrid(tiles: [
              KpiTile(label: 'Total investment', value: Fmt.money(d.investment)),
              KpiTile(label: 'Expenses', value: Fmt.money(d.expenses)),
              KpiTile(label: 'Revenue', value: Fmt.money(d.revenue)),
              KpiTile(label: 'Net profit', value: Fmt.money(d.netProfit), tone: d.netProfit >= 0 ? Tone.positive : Tone.negative),
              KpiTile(label: 'ROI', value: d.roi == null ? '—' : Fmt.percent(d.roi!), tone: (d.roi ?? 0) >= 0 ? Tone.positive : Tone.negative),
            ]),
          ]),
        ),
        SectionCard(
          title: 'Entries',
          padding: EdgeInsets.zero,
          child: AsyncBlock<List<ProjectTxn>>(
            value: txns,
            onRetry: () => ref.invalidate(projectTxnsProvider),
            builder: (list) => list.isEmpty
                ? const EmptyState(title: 'No entries yet', icon: Icons.receipt_long_outlined)
                : Column(children: [
                    for (final t in list)
                      ListTile(
                        title: Text(Fmt.humanize(t.category ?? t.type)),
                        subtitle: Text('${Fmt.humanize(t.type)} · ${Fmt.date(t.date)}'),
                        trailing: Text(Fmt.money(t.amount), style: TextStyle(fontWeight: FontWeight.w700, color: toneColor(t.type == 'revenue' ? Tone.positive : t.type == 'expense' ? Tone.negative : Tone.info))),
                      ),
                  ]),
          ),
        ),
      ],
    );
  }
}

class _EntryForm extends ConsumerStatefulWidget {
  const _EntryForm();
  @override
  ConsumerState<_EntryForm> createState() => _EntryFormState();
}

class _EntryFormState extends ConsumerState<_EntryForm> {
  final _form = GlobalKey<FormState>();
  final _amount = TextEditingController();
  String _type = 'expense';
  String _category = 'fuel';
  String _date = Fmt.today();
  String? _accountId;
  final _key = Api.newKey();
  bool _busy = false;
  String? _error;

  Future<void> _save() async {
    if (!_form.currentState!.validate() || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await Api.post('/projects/gold-mining/transactions', {
        'txn_type': _type,
        'category': _category,
        'amount': double.parse(_amount.text.trim().replaceAll(',', '')),
        'txn_date': _date,
        'account_id': _accountId,
        'idempotency_key': _key,
      });
      if (mounted) {
        showSnack(context, 'Entry recorded');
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
    final accounts = (ref.watch(accountsProvider).valueOrNull ?? const <Account>[]).where((a) => a.active).toList();
    return Form(
      key: _form,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        FormErrorBanner(_error),
        FieldGap(AppSelect<String>(
          label: 'Type',
          initialValue: _type,
          items: const [
            SelectItem('investment', 'Investment'),
            SelectItem('expense', 'Expense'),
            SelectItem('revenue', 'Revenue'),
          ],
          onChanged: (v) => setState(() => _type = v!),
        )),
        FieldGap(AppSelect<String>(
          label: 'Category',
          initialValue: _category,
          items: [for (final c in projectCategories) SelectItem(c, Fmt.humanize(c))],
          onChanged: (v) => setState(() => _category = v!),
        )),
        FieldGap(TextFormField(controller: _amount, keyboardType: const TextInputType.numberWithOptions(decimal: true), decoration: const InputDecoration(labelText: 'Amount (ETB)'), validator: Validators.amount)),
        DateField(label: 'Date', value: _date, onChanged: (d) => setState(() => _date = d)),
        FieldGap(AppSelect<String?>(
          label: 'Account (optional)',
          helperText: 'Choose one if cash actually moved',
          initialValue: _accountId,
          items: [
            const SelectItem<String?>(null, 'No account (no cash moved)'),
            for (final a in accounts) SelectItem<String?>(a.id, a.name, detail: 'Balance ${Fmt.money(a.balance, a.currency)}'),
          ],
          onChanged: (v) => setState(() => _accountId = v),
        )),
        SubmitButton(label: 'Save entry', busy: _busy, onPressed: _save),
      ]),
    );
  }
}
