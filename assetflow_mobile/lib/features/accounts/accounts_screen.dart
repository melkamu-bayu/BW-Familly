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
import '../../ui/perm.dart';

/// Cash, bank and mobile-money accounts + transfers (admin web: Accounts.tsx).
class AccountsScreen extends ConsumerWidget {
  const AccountsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final accounts = ref.watch(accountsProvider);
    final transfers = ref.watch(transfersProvider);
    final names = {for (final a in accounts.valueOrNull ?? const <Account>[]) a.id: a.name};
    final canTransfer = ref.can('accounts', 'update');

    return PageScaffold(
      title: 'Accounts',
      showBack: true,
      subtitle: 'Balances are recalculated by the server from every transaction.',
      onRefresh: () async {
        ref.invalidate(accountsProvider);
        ref.invalidate(transfersProvider);
      },
      actions: [
        if (ref.can('accounts', 'create'))
          IconButton(tooltip: 'New account', icon: const Icon(Icons.add_card), onPressed: () => _accountForm(context, ref)),
      ],
      floatingActionButton: canTransfer && (accounts.valueOrNull?.where((a) => a.active).length ?? 0) >= 2
          ? FloatingActionButton.extended(
              onPressed: () => _transferForm(context, ref, accounts.value!),
              icon: const Icon(Icons.swap_horiz),
              label: const Text('Transfer'),
            )
          : null,
      children: [
        AsyncBlock<List<Account>>(
          value: accounts,
          onRetry: () => ref.invalidate(accountsProvider),
          builder: (list) {
            if (list.isEmpty) return const EmptyState(title: 'No accounts yet', icon: Icons.account_balance_outlined);
            final total = list.where((a) => a.currency == 'ETB').fold<double>(0, (s, a) => s + a.balance);
            return Column(children: [
              KpiGrid(tiles: [
                KpiTile(label: 'Total (ETB accounts)', value: Fmt.money(total), icon: Icons.account_balance_wallet_outlined),
                KpiTile(label: 'Active accounts', value: '${list.where((a) => a.active).length}', icon: Icons.credit_card),
              ]),
              Card(
                child: Column(children: [
                  for (final a in list) ...[
                    ListTile(
                      leading: CircleAvatar(
                        backgroundColor: AppTheme.brand50,
                        child: Icon(
                          switch (a.accountType) { 'cash' => Icons.payments_outlined, 'mobile_money' => Icons.phone_android, _ => Icons.account_balance },
                          color: AppTheme.blue,
                        ),
                      ),
                      title: Text(a.name, style: const TextStyle(fontWeight: FontWeight.w600)),
                      subtitle: Text('${Fmt.humanize(a.accountType)}${a.active ? '' : ' · inactive'}'),
                      trailing: Text(Fmt.money(a.balance, a.currency), style: const TextStyle(fontWeight: FontWeight.w800)),
                      onTap: ref.can('accounts', 'update') ? () => _accountForm(context, ref, account: a) : null,
                    ),
                    if (a != list.last) const Divider(height: 1, indent: 72),
                  ],
                ]),
              ),
            ]);
          },
        ),
        const Gap(12),
        SectionCard(
          title: 'Transfer history',
          child: AsyncBlock<List<Transfer>>(
            value: transfers,
            onRetry: () => ref.invalidate(transfersProvider),
            builder: (list) => list.isEmpty
                ? const EmptyState(title: 'No transfers yet', icon: Icons.swap_horiz)
                : Column(children: [
                    for (final t in list)
                      ListTile(
                        contentPadding: EdgeInsets.zero,
                        title: Text('${names[t.fromAccountId] ?? '—'} → ${names[t.toAccountId] ?? '—'}'),
                        subtitle: Text(Fmt.date(t.date)),
                        trailing: Text(Fmt.money(t.amount), style: const TextStyle(fontWeight: FontWeight.w700)),
                      ),
                  ]),
          ),
        ),
      ],
    );
  }

  Future<void> _accountForm(BuildContext context, WidgetRef ref, {Account? account}) async {
    final saved = await showFormSheet<bool>(context, title: account == null ? 'New account' : 'Edit ${account.name}', child: _AccountForm(account: account));
    if (saved == true) ref.invalidate(accountsProvider);
  }

  Future<void> _transferForm(BuildContext context, WidgetRef ref, List<Account> accounts) async {
    final saved = await showFormSheet<bool>(context, title: 'Transfer between accounts', child: _TransferForm(accounts: accounts.where((a) => a.active).toList()));
    if (saved == true) {
      ref.invalidate(accountsProvider);
      ref.invalidate(transfersProvider);
      ref.invalidate(summaryProvider);
    }
  }
}

class _AccountForm extends StatefulWidget {
  final Account? account;
  const _AccountForm({this.account});
  @override
  State<_AccountForm> createState() => _AccountFormState();
}

class _AccountFormState extends State<_AccountForm> {
  final _form = GlobalKey<FormState>();
  late final _name = TextEditingController(text: widget.account?.name);
  late final _number = TextEditingController(text: widget.account?.accountNumber);
  late final _opening = TextEditingController(text: (widget.account?.openingBalance ?? 0).toStringAsFixed(2));
  late String _type = widget.account?.accountType ?? 'bank';
  late String _status = widget.account?.status ?? 'active';
  String _currency = 'ETB';
  bool _busy = false;
  String? _error;

  Future<void> _save() async {
    if (!_form.currentState!.validate() || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final a = widget.account;
      if (a == null) {
        await Api.post('/accounts', {
          'name': _name.text.trim(),
          'account_type': _type,
          'account_number': _number.text.trim().isEmpty ? null : _number.text.trim(),
          'opening_balance': _opening.text.trim().replaceAll(',', ''),
          'currency': _currency,
        });
      } else {
        await Api.patch('/accounts/${a.id}', {
          'name': _name.text.trim(),
          'account_number': _number.text.trim().isEmpty ? null : _number.text.trim(),
          'opening_balance': _opening.text.trim().replaceAll(',', ''),
          'status': _status,
        });
      }
      if (mounted) {
        showSnack(context, a == null ? 'Account created' : 'Account updated');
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
    final editing = widget.account != null;
    return Form(
      key: _form,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        FormErrorBanner(_error),
        FieldGap(TextFormField(controller: _name, maxLength: 100, decoration: const InputDecoration(labelText: 'Name', counterText: ''), validator: (v) => Validators.requiredText(v, field: 'Name'))),
        if (!editing)
          FieldGap(DropdownButtonFormField<String>(
            initialValue: _type,
            decoration: const InputDecoration(labelText: 'Type'),
            items: [for (final t in ['cash', 'bank', 'mobile_money', 'other']) DropdownMenuItem(value: t, child: Text(Fmt.humanize(t)))],
            onChanged: (v) => setState(() => _type = v!),
          )),
        FieldGap(TextFormField(controller: _number, maxLength: 60, decoration: const InputDecoration(labelText: 'Account number (optional)', counterText: ''))),
        FieldGap(TextFormField(
          controller: _opening,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: InputDecoration(labelText: 'Opening balance', helperText: editing ? 'Changing it recalculates the current balance' : null),
          validator: (v) {
            final t = (v ?? '').trim().replaceAll(',', '');
            if (t == '0' || t == '0.0' || t == '0.00') return null;
            return Validators.amount(v);
          },
        )),
        if (!editing)
          FieldGap(DropdownButtonFormField<String>(
            initialValue: _currency,
            decoration: const InputDecoration(labelText: 'Currency'),
            items: const [DropdownMenuItem(value: 'ETB', child: Text('ETB')), DropdownMenuItem(value: 'USD', child: Text('USD')), DropdownMenuItem(value: 'EUR', child: Text('EUR'))],
            onChanged: (v) => setState(() => _currency = v!),
          )),
        if (editing)
          FieldGap(DropdownButtonFormField<String>(
            initialValue: _status,
            decoration: const InputDecoration(labelText: 'Status'),
            items: const [DropdownMenuItem(value: 'active', child: Text('Active')), DropdownMenuItem(value: 'inactive', child: Text('Inactive'))],
            onChanged: (v) => setState(() => _status = v!),
          )),
        SubmitButton(label: 'Save', busy: _busy, onPressed: _save),
      ]),
    );
  }
}

class _TransferForm extends StatefulWidget {
  final List<Account> accounts;
  const _TransferForm({required this.accounts});
  @override
  State<_TransferForm> createState() => _TransferFormState();
}

class _TransferFormState extends State<_TransferForm> {
  final _form = GlobalKey<FormState>();
  final _amount = TextEditingController();
  late String _from = widget.accounts.first.id;
  late String _to = widget.accounts[1].id;
  String _date = Fmt.today();
  final _key = Api.newKey(); // one key per transfer, reused on retry
  bool _busy = false;
  String? _error;

  Future<void> _save() async {
    if (!_form.currentState!.validate() || _busy) return;
    if (_from == _to) return setState(() => _error = 'Choose two different accounts.');
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await Api.post('/accounts/transfer', {
        'from_account_id': _from,
        'to_account_id': _to,
        'amount': _amount.text.trim().replaceAll(',', ''),
        'transfer_date': _date,
        'idempotency_key': _key,
      });
      if (mounted) {
        showSnack(context, 'Transfer recorded');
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
    final from = widget.accounts.firstWhere((a) => a.id == _from);
    DropdownButtonFormField<String> picker(String label, String value, ValueChanged<String> set) => DropdownButtonFormField<String>(
          initialValue: value,
          isExpanded: true,
          decoration: InputDecoration(labelText: label),
          items: [for (final a in widget.accounts) DropdownMenuItem(value: a.id, child: Text(a.name))],
          onChanged: (v) => setState(() => set(v!)),
        );
    return Form(
      key: _form,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        FormErrorBanner(_error),
        FieldGap(picker('From', _from, (v) => _from = v)),
        FieldGap(picker('To', _to, (v) => _to = v)),
        FieldGap(TextFormField(
          controller: _amount,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: InputDecoration(labelText: 'Amount', helperText: 'Available: ${Fmt.money(from.balance, from.currency)}'),
          validator: Validators.amount,
        )),
        DateField(label: 'Date', value: _date, onChanged: (v) => setState(() => _date = v)),
        SubmitButton(label: 'Transfer', busy: _busy, onPressed: _save),
      ]),
    );
  }
}
