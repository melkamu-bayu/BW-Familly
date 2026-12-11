import 'dart:convert';

import 'package:uuid/uuid.dart';

import 'local_db.dart';
import 'sync_service.dart';

class OutboxEntry {
  final String id;
  final String entityType;
  final Map<String, dynamic> payload;
  final String idempotencyKey;
  final String status;
  final int attemptCount;
  final String clientCreatedAt;
  final String? lastError;

  OutboxEntry({
    required this.id,
    required this.entityType,
    required this.payload,
    required this.idempotencyKey,
    required this.status,
    required this.attemptCount,
    required this.clientCreatedAt,
    this.lastError,
  });

  factory OutboxEntry.fromRow(Map<String, dynamic> row) => OutboxEntry(
        id: row['id'] as String,
        entityType: row['entity_type'] as String,
        payload: jsonDecode(row['payload_json'] as String) as Map<String, dynamic>,
        idempotencyKey: row['idempotency_key'] as String,
        status: row['status'] as String,
        attemptCount: row['attempt_count'] as int,
        clientCreatedAt: row['client_created_at'] as String,
        lastError: row['last_error'] as String?,
      );
}

/// Queues a revenue/expense write locally and (if online) attempts to push
/// it immediately; if offline, it just sits in the outbox until SyncService
/// runs on the next connectivity change. Every write generates its own
/// idempotency key client-side, matching the server's dedup contract.
class OutboxRepository {
  OutboxRepository._();
  static final OutboxRepository instance = OutboxRepository._();

  final _uuid = const Uuid();

  Future<String> enqueue({
    required String entityType, // 'revenue' | 'expense'
    required Map<String, dynamic> payload,
  }) async {
    final db = await LocalDatabase.instance.database;
    final idempotencyKey = _uuid.v4();
    final id = _uuid.v4();

    final enrichedPayload = {...payload, 'idempotency_key': idempotencyKey};

    // Queued records belong to the person who recorded them: they upload only
    // when that user is signed in, never under someone else's account.
    final owner = SyncService.instance.currentUserId;
    if (owner != null && await pendingCount() == 0) {
      await LocalDatabase.instance.setMeta('outbox_owner', owner);
    }

    await db.insert('outbox', {
      'id': id,
      'entity_type': entityType,
      'payload_json': jsonEncode(enrichedPayload),
      'idempotency_key': idempotencyKey,
      'status': 'pending',
      'attempt_count': 0,
      'client_created_at': DateTime.now().toIso8601String(),
    });

    return id;
  }

  /// Entries waiting to be sent. `failed` is a legacy status from older app
  /// versions (it meant the same as pending) and is still drained once.
  Future<List<OutboxEntry>> pendingEntries({int? limit}) async {
    final db = await LocalDatabase.instance.database;
    final rows = await db.query(
      'outbox',
      where: "status IN ('pending', 'failed')",
      orderBy: 'client_created_at ASC',
      limit: limit,
    );
    return rows.map(OutboxEntry.fromRow).toList();
  }

  /// Entries the server refused (validation/permission). They are kept for
  /// the user to review and are never re-sent automatically.
  Future<List<OutboxEntry>> rejectedEntries() async {
    final db = await LocalDatabase.instance.database;
    final rows = await db.query('outbox', where: "status = 'rejected'", orderBy: 'client_created_at DESC');
    return rows.map(OutboxEntry.fromRow).toList();
  }

  Future<void> markSynced(String outboxId) async {
    final db = await LocalDatabase.instance.database;
    await db.update('outbox', {'status': 'synced', 'last_error': null}, where: 'id = ?', whereArgs: [outboxId]);
  }

  Future<void> markRejected(String outboxId, String error) async {
    final db = await LocalDatabase.instance.database;
    await db.rawUpdate(
      "UPDATE outbox SET status = 'rejected', attempt_count = attempt_count + 1, last_error = ? WHERE id = ?",
      [error, outboxId],
    );
  }

  /// Puts a rejected entry back in the queue (e.g. after an admin fixed the
  /// missing account or granted a permission).
  Future<void> retry(String outboxId) async {
    final db = await LocalDatabase.instance.database;
    await db.update('outbox', {'status': 'pending'}, where: 'id = ?', whereArgs: [outboxId]);
  }

  Future<void> discard(String outboxId) async {
    final db = await LocalDatabase.instance.database;
    await db.delete('outbox', where: "id = ? AND status = 'rejected'", whereArgs: [outboxId]);
  }

  Future<OutboxEntry?> byId(String outboxId) async {
    final db = await LocalDatabase.instance.database;
    final rows = await db.query('outbox', where: 'id = ?', whereArgs: [outboxId], limit: 1);
    return rows.isEmpty ? null : OutboxEntry.fromRow(rows.first);
  }

  Future<int> pendingCount() => _count("status IN ('pending', 'failed')");

  Future<int> rejectedCount() => _count("status = 'rejected'");

  Future<int> _count(String where) async {
    final db = await LocalDatabase.instance.database;
    final result = await db.rawQuery('SELECT COUNT(*) as c FROM outbox WHERE $where');
    if (result.isEmpty) return 0;
    final value = result.first['c'];
    return value is int ? value : int.tryParse(value.toString()) ?? 0;
  }
}
