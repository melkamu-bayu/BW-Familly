import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/entities.dart';
import '../../data/providers.dart';
import '../../ui/kit.dart';
import '../../ui/perm.dart';

const auditEntities = [
  'revenue_transaction', 'expense_transaction', 'account', 'account_transfer', 'vehicle', 'maintenance_record', 'property', 'tenant', 'rental_transaction',
  'product', 'purchase', 'sale', 'project', 'project_transaction', 'user',
];
const auditActions = ['create', 'update', 'delete', 'password_change', 'password_reset', 'lockout', 'unlock', 'token_replay'];

/// Read-only audit trail (admin web: Admin → Audit trail). Requires audit:read.
class AuditScreen extends ConsumerStatefulWidget {
  const AuditScreen({super.key});
  @override
  ConsumerState<AuditScreen> createState() => _AuditScreenState();
}

class _AuditScreenState extends ConsumerState<AuditScreen> {
  AuditQuery _q = (entityType: null, action: null, page: 1);
  static const _perPage = 30;

  @override
  Widget build(BuildContext context) {
    if (!ref.can('audit', 'read')) {
      return const PageScaffold(title: 'Audit trail', showBack: true, children: [EmptyState(title: 'No access', message: 'Your role cannot view the audit trail.', icon: Icons.lock_outline)]);
    }
    final data = ref.watch(auditProvider(_q));
    return PageScaffold(
      title: 'Audit trail',
      showBack: true,
      onRefresh: () async => ref.invalidate(auditProvider(_q)),
      children: [
        Row(children: [
          Expanded(
            child: DropdownButtonFormField<String?>(
              initialValue: _q.entityType,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Entity', isDense: true),
              items: [
                const DropdownMenuItem<String?>(value: null, child: Text('All')),
                for (final e in auditEntities) DropdownMenuItem<String?>(value: e, child: Text(Fmt.humanize(e))),
              ],
              onChanged: (v) => setState(() => _q = (entityType: v, action: _q.action, page: 1)),
            ),
          ),
          const Gap(8),
          Expanded(
            child: DropdownButtonFormField<String?>(
              initialValue: _q.action,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Action', isDense: true),
              items: [
                const DropdownMenuItem<String?>(value: null, child: Text('All')),
                for (final a in auditActions) DropdownMenuItem<String?>(value: a, child: Text(Fmt.humanize(a))),
              ],
              onChanged: (v) => setState(() => _q = (entityType: _q.entityType, action: v, page: 1)),
            ),
          ),
        ]),
        const Gap(10),
        AsyncBlock<({List<AuditEntry> items, int total})>(
          value: data,
          onRetry: () => ref.invalidate(auditProvider(_q)),
          builder: (r) {
            if (r.items.isEmpty) return const EmptyState(title: 'No audit entries', icon: Icons.history);
            final pages = (r.total / _perPage).ceil();
            return Column(children: [
              Card(
                child: Column(children: [
                  for (final a in r.items)
                    ListTile(
                      dense: true,
                      title: Text('${Fmt.humanize(a.entityType)} · ${Fmt.humanize(a.action)}', style: const TextStyle(fontWeight: FontWeight.w600)),
                      subtitle: Text('${a.userEmail ?? 'System'} · ${Fmt.dateTime(a.createdAt)}'),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () => _showEntry(a),
                    ),
                ]),
              ),
              Row(mainAxisAlignment: MainAxisAlignment.center, children: [
                IconButton(
                  tooltip: 'Previous page',
                  onPressed: _q.page > 1 ? () => setState(() => _q = (entityType: _q.entityType, action: _q.action, page: _q.page - 1)) : null,
                  icon: const Icon(Icons.chevron_left),
                ),
                Flexible(
                  child: Text(
                    'Page ${_q.page} of ${pages < 1 ? 1 : pages} · ${r.total} ${r.total == 1 ? 'entry' : 'entries'}',
                    textAlign: TextAlign.center,
                    style: const TextStyle(color: AppTheme.text2),
                  ),
                ),
                IconButton(
                  tooltip: 'Next page',
                  onPressed: _q.page < pages ? () => setState(() => _q = (entityType: _q.entityType, action: _q.action, page: _q.page + 1)) : null,
                  icon: const Icon(Icons.chevron_right),
                ),
              ]),
            ]);
          },
        ),
      ],
    );
  }

  void _showEntry(AuditEntry a) {
    const enc = JsonEncoder.withIndent('  ');
    Widget block(String label, Map<String, dynamic>? v) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(label, style: const TextStyle(fontWeight: FontWeight.w700)),
          const Gap(4),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(color: AppTheme.background, borderRadius: BorderRadius.circular(8)),
            child: SelectableText(v == null ? '—' : enc.convert(v), style: const TextStyle(fontFamily: 'monospace', fontSize: 12)),
          ),
          const Gap(12),
        ]);
    showFormSheet<void>(
      context,
      title: '${Fmt.humanize(a.entityType)} · ${Fmt.humanize(a.action)}',
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        InfoRow('When', Fmt.dateTime(a.createdAt)),
        InfoRow('By', a.userEmail ?? 'System'),
        InfoRow('Record', a.entityId),
        const Gap(8),
        block('Before', a.previous),
        block('After', a.next),
      ]),
    );
  }
}
