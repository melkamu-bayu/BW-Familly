import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/outbox_repository.dart';
import '../../core/sync_service.dart';
import '../../core/validation/validators.dart';
import '../../data/entities.dart';
import '../../data/providers.dart';
import '../../ui/kit.dart';
import '../../ui/select.dart';

/// Same category lists as the admin web (Transactions.tsx).
const revenueCategories = ['trip_income', 'rental_income', 'monthly_rent', 'product_sales', 'gold_sales', 'service_income', 'other'];
const expenseCategories = ['fuel', 'maintenance', 'salary', 'spare_parts', 'insurance', 'tax', 'utilities', 'rent', 'transport', 'other'];

/// Opens the revenue/expense form. Returns true when an entry was saved.
Future<bool> openTransactionForm(BuildContext context, WidgetRef ref, {required String kind, String? unitId}) async {
  final saved = await showFormSheet<bool>(
    context,
    title: kind == 'revenue' ? 'Record revenue' : 'Record expense',
    child: TransactionForm(kind: kind, initialUnitId: unitId),
  );
  if (saved == true) {
    ref.invalidate(summaryProvider);
    ref.invalidate(accountsProvider);
    ref.invalidate(txnsProvider);
  }
  return saved == true;
}

/// Offline-first entry form: the entry is written to the local outbox, then
/// pushed immediately when online (SyncService retries later otherwise).
/// The outbox gives each entry an idempotency key, so a retried push can
/// never post twice.
class TransactionForm extends ConsumerStatefulWidget {
  final String kind;
  final String? initialUnitId;
  const TransactionForm({super.key, required this.kind, this.initialUnitId});

  @override
  ConsumerState<TransactionForm> createState() => _TransactionFormState();
}

class _TransactionFormState extends ConsumerState<TransactionForm> {
  final _form = GlobalKey<FormState>();
  final _amount = TextEditingController();
  final _description = TextEditingController();
  final _reference = TextEditingController();
  String? _unitId;
  String? _accountId;
  String? _category;
  String _date = Fmt.today();
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _unitId = widget.initialUnitId;
  }

  @override
  void dispose() {
    _amount.dispose();
    _description.dispose();
    _reference.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_form.currentState!.validate() || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    final isRevenue = widget.kind == 'revenue';
    final payload = <String, dynamic>{
      'business_unit_id': _unitId,
      'account_id': _accountId,
      'category': _category,
      'amount': _amount.text.trim().replaceAll(',', ''),
      'currency': 'ETB',
      'txn_date': _date,
      // Settled cash movement: the API adds every entry to the account balance.
      'payment_status': isRevenue ? 'received' : 'paid',
      if (_description.text.trim().isNotEmpty) 'description': _description.text.trim(),
      if (_reference.text.trim().isNotEmpty) (isRevenue ? 'reference_number' : 'invoice_number'): _reference.text.trim(),
    };
    try {
      final id = await OutboxRepository.instance.enqueue(entityType: widget.kind, payload: payload);
      await SyncService.instance.pushOutbox();
      final entry = await OutboxRepository.instance.byId(id);
      if (!mounted) return;
      if (entry?.status == 'rejected') {
        setState(() {
          _busy = false;
          _error = 'Not accepted by the server: ${entry?.lastError ?? 'rejected'}';
        });
        return;
      }
      showSnack(
        context,
        entry?.status == 'synced'
            ? '${isRevenue ? 'Revenue' : 'Expense'} recorded'
            : 'Saved on this phone — it will sync when you are back online',
      );
      Navigator.of(context).pop(true);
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
    final units = ref.watch(businessUnitsProvider);
    final accounts = ref.watch(accountsProvider);
    final categories = widget.kind == 'revenue' ? revenueCategories : expenseCategories;

    return Form(
      key: _form,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        FormErrorBanner(_error),
        FieldGap(AsyncBlock<List<BusinessUnit>>(
          value: units,
          loadingHeight: 56,
          onRetry: () => ref.invalidate(businessUnitsProvider),
          builder: (list) => AppSelect<String>(
            label: 'Business unit',
            initialValue: list.any((u) => u.id == _unitId) ? _unitId : null,
            items: [for (final u in list) SelectItem(u.id, u.name, detail: u.categoryName)],
            onChanged: (v) => setState(() => _unitId = v),
            validator: (v) => v == null ? 'Choose a business unit' : null,
          ),
        )),
        FieldGap(AsyncBlock<List<Account>>(
          value: accounts,
          loadingHeight: 56,
          onRetry: () => ref.invalidate(accountsProvider),
          builder: (list) => AppSelect<String>(
            label: widget.kind == 'revenue' ? 'Deposit to account' : 'Paid from account',
            initialValue: _accountId,
            items: [
              for (final a in list.where((a) => a.active))
                SelectItem(a.id, a.name, detail: 'Balance ${Fmt.money(a.balance, a.currency)}'),
            ],
            onChanged: (v) => setState(() => _accountId = v),
            validator: (v) => v == null ? 'Choose an account' : null,
          ),
        )),
        FieldGap(AppSelect<String>(
          label: 'Category',
          initialValue: _category,
          items: [for (final c in categories) SelectItem(c, Fmt.humanize(c))],
          onChanged: (v) => setState(() => _category = v),
          validator: (v) => v == null ? 'Choose a category' : null,
        )),
        FieldGap(TextFormField(
          controller: _amount,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: const InputDecoration(labelText: 'Amount (ETB)', hintText: '0.00'),
          validator: Validators.amount,
        )),
        DateField(label: 'Date', value: _date, onChanged: (v) => setState(() => _date = v)),
        FieldGap(TextFormField(
          controller: _reference,
          maxLength: 60,
          decoration: InputDecoration(labelText: widget.kind == 'revenue' ? 'Reference number (optional)' : 'Invoice number (optional)', counterText: ''),
        )),
        FieldGap(TextFormField(
          controller: _description,
          maxLines: 2,
          decoration: const InputDecoration(labelText: 'Description (optional)'),
        )),
        SubmitButton(label: 'Save', busy: _busy, onPressed: _save),
      ]),
    );
  }
}
