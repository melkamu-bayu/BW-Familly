import 'package:flutter/material.dart';

import '../core/outbox_repository.dart';
import '../core/sync_service.dart';

/// Shows how many offline entries are waiting or were refused by the server,
/// and lets the user retry or discard refused ones.
class SyncStatusTile extends StatefulWidget {
  const SyncStatusTile({super.key});

  @override
  State<SyncStatusTile> createState() => _SyncStatusTileState();
}

class _SyncStatusTileState extends State<SyncStatusTile> {
  int _pending = 0;
  int _rejected = 0;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final pending = await OutboxRepository.instance.pendingCount();
    final rejected = await OutboxRepository.instance.rejectedCount();
    if (!mounted) return;
    setState(() {
      _pending = pending;
      _rejected = rejected;
    });
  }

  Future<void> _syncNow() async {
    setState(() => _busy = true);
    await SyncService.instance.pushOutbox();
    await _load();
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _review() async {
    final entries = await OutboxRepository.instance.rejectedEntries();
    if (!mounted) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (context) => SafeArea(
        child: ConstrainedBox(
          constraints: BoxConstraints(maxHeight: MediaQuery.of(context).size.height * 0.7),
          child: ListView(
            shrinkWrap: true,
            children: [
              const ListTile(title: Text('Entries not accepted by the server')),
              for (final e in entries)
                ListTile(
                  title: Text('${e.entityType == 'revenue' ? 'Revenue' : 'Expense'} · '
                      '${e.payload['amount']} ${e.payload['currency'] ?? 'ETB'}'),
                  subtitle: Text(e.lastError ?? 'Rejected'),
                  trailing: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      IconButton(
                        tooltip: 'Retry',
                        icon: const Icon(Icons.refresh),
                        onPressed: () async {
                          await OutboxRepository.instance.retry(e.id);
                          if (context.mounted) Navigator.pop(context);
                        },
                      ),
                      IconButton(
                        tooltip: 'Discard',
                        icon: const Icon(Icons.delete_outline),
                        onPressed: () async {
                          await OutboxRepository.instance.discard(e.id);
                          if (context.mounted) Navigator.pop(context);
                        },
                      ),
                    ],
                  ),
                ),
            ],
          ),
        ),
      ),
    );
    await _syncNow();
  }

  @override
  Widget build(BuildContext context) {
    final String subtitle;
    if (_rejected > 0) {
      subtitle = '$_rejected entr${_rejected == 1 ? 'y' : 'ies'} need attention'
          '${_pending > 0 ? ' · $_pending waiting' : ''}';
    } else if (_pending > 0) {
      subtitle = '$_pending transaction(s) waiting to sync';
    } else {
      subtitle = 'All transactions synced';
    }
    return ListTile(
      leading: Icon(_rejected > 0 ? Icons.sync_problem_outlined : Icons.sync_outlined),
      title: const Text('Sync status'),
      subtitle: Text(subtitle),
      onTap: _rejected > 0 ? _review : null,
      trailing: _busy
          ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
          : IconButton(tooltip: 'Sync now', icon: const Icon(Icons.refresh), onPressed: _syncNow),
    );
  }
}
