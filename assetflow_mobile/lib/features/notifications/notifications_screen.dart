import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/api.dart';
import '../../data/entities.dart';
import '../../data/providers.dart';
import '../../ui/kit.dart';
import '../../ui/perm.dart';

IconData _iconFor(String type) {
  if (type.contains('rent')) return Icons.home_work_outlined;
  if (type.contains('maintenance') || type.contains('vehicle') || type.contains('document')) return Icons.local_shipping_outlined;
  if (type.contains('stock') || type.contains('inventory')) return Icons.inventory_2_outlined;
  if (type.contains('expense')) return Icons.trending_down;
  if (type.contains('summary')) return Icons.summarize_outlined;
  return Icons.notifications_outlined;
}

class NotificationsScreen extends ConsumerStatefulWidget {
  const NotificationsScreen({super.key});
  @override
  ConsumerState<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends ConsumerState<NotificationsScreen> {
  bool _unreadOnly = false;
  bool _running = false;

  void _refresh() {
    ref.invalidate(notificationsProvider(true));
    ref.invalidate(notificationsProvider(false));
    ref.invalidate(unreadCountProvider);
  }

  Future<void> _markRead(AppNotification n) async {
    try {
      await Api.patch('/notifications/${n.id}/read');
      _refresh();
    } catch (e) {
      if (mounted) showSnack(context, describeApiError(e), error: true);
    }
  }

  Future<void> _runChecks() async {
    setState(() => _running = true);
    try {
      final r = await Api.post('/notifications/generate');
      final count = (r is Map ? r['created_count'] as num? : null)?.toInt() ?? 0;
      if (mounted) showSnack(context, count == 0 ? 'Checks complete — nothing new' : '$count new alert${count == 1 ? '' : 's'}');
      _refresh();
    } catch (e) {
      if (mounted) showSnack(context, describeApiError(e), error: true);
    } finally {
      if (mounted) setState(() => _running = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final list = ref.watch(notificationsProvider(_unreadOnly));
    return PageScaffold(
      title: 'Notifications',
      showBack: true,
      onRefresh: () async => _refresh(),
      actions: [
        if (ref.can('notifications', 'generate'))
          IconButton(
            tooltip: 'Run checks now',
            onPressed: _running ? null : _runChecks,
            icon: _running ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.playlist_add_check),
          ),
      ],
      children: [
        Row(children: [
          ChoiceChip(label: const Text('All'), selected: !_unreadOnly, onSelected: (_) => setState(() => _unreadOnly = false)),
          const Gap(6),
          ChoiceChip(label: const Text('Unread'), selected: _unreadOnly, onSelected: (_) => setState(() => _unreadOnly = true)),
        ]),
        const Gap(10),
        AsyncBlock<List<AppNotification>>(
          value: list,
          onRetry: _refresh,
          builder: (rows) => rows.isEmpty
              ? EmptyState(title: _unreadOnly ? 'All caught up' : 'No notifications', icon: Icons.notifications_none)
              : Card(
                  child: Column(children: [
                    for (final n in rows) ...[
                      ListTile(
                        leading: CircleAvatar(
                          backgroundColor: n.isRead ? AppTheme.background : AppTheme.brand50,
                          child: Icon(_iconFor(n.type), color: n.isRead ? AppTheme.text2 : AppTheme.blue),
                        ),
                        title: Text(n.title ?? Fmt.humanize(n.type), style: TextStyle(fontWeight: n.isRead ? FontWeight.w500 : FontWeight.w700)),
                        subtitle: Text([if (n.body != null) n.body!, Fmt.dateTime(n.createdAt)].join('\n')),
                        isThreeLine: n.body != null,
                        trailing: n.isRead ? null : IconButton(tooltip: 'Mark as read', icon: const Icon(Icons.done), onPressed: () => _markRead(n)),
                      ),
                      if (n != rows.last) const Divider(height: 1),
                    ],
                  ]),
                ),
        ),
      ],
    );
  }
}
