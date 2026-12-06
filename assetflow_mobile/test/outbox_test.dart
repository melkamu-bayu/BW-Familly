import 'package:assetflow_mobile/core/local_db.dart';
import 'package:assetflow_mobile/core/outbox_repository.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

void main() {
  setUpAll(() {
    sqfliteFfiInit();
    databaseFactory = databaseFactoryFfi;
  });

  setUp(() async {
    final db = await LocalDatabase.instance.database;
    await db.delete('outbox');
  });

  Future<String> enqueue([String type = 'revenue']) => OutboxRepository.instance.enqueue(
        entityType: type,
        payload: {'amount': 10, 'category': 'trip', 'txn_date': '2026-01-01'},
      );

  test('enqueue creates a pending entry with its own idempotency key', () async {
    final id = await enqueue();
    final entry = await OutboxRepository.instance.byId(id);
    expect(entry!.status, 'pending');
    expect(entry.payload['idempotency_key'], entry.idempotencyKey);
    expect(entry.clientCreatedAt, isNotEmpty);
    expect(await OutboxRepository.instance.pendingCount(), 1);
  });

  test('a rejected entry leaves the queue, so the sync loop cannot spin on it', () async {
    final id = await enqueue();
    await OutboxRepository.instance.markRejected(id, 'Account not found');
    expect(await OutboxRepository.instance.pendingEntries(), isEmpty);
    expect(await OutboxRepository.instance.pendingCount(), 0);
    expect(await OutboxRepository.instance.rejectedCount(), 1);
    final rejected = await OutboxRepository.instance.rejectedEntries();
    expect(rejected.single.lastError, 'Account not found');
  });

  test('retry and discard of rejected entries', () async {
    final a = await enqueue();
    final b = await enqueue('expense');
    await OutboxRepository.instance.markRejected(a, 'x');
    await OutboxRepository.instance.markRejected(b, 'y');
    await OutboxRepository.instance.retry(a);
    await OutboxRepository.instance.discard(b);
    expect(await OutboxRepository.instance.pendingCount(), 1);
    expect(await OutboxRepository.instance.rejectedCount(), 0);
  });

  test('synced entries are not re-sent', () async {
    final id = await enqueue();
    await OutboxRepository.instance.markSynced(id);
    expect(await OutboxRepository.instance.pendingEntries(), isEmpty);
  });

  test('legacy "failed" rows from older app versions are drained once', () async {
    final id = await enqueue();
    final db = await LocalDatabase.instance.database;
    await db.update('outbox', {'status': 'failed'}, where: 'id = ?', whereArgs: [id]);
    expect((await OutboxRepository.instance.pendingEntries()).single.id, id);
  });

  test('pendingEntries honours the batch limit and FIFO order', () async {
    final ids = <String>[];
    for (var i = 0; i < 5; i++) {
      ids.add(await enqueue());
      await Future<void>.delayed(const Duration(milliseconds: 2));
    }
    final batch = await OutboxRepository.instance.pendingEntries(limit: 3);
    expect(batch.map((e) => e.id).toList(), ids.take(3).toList());
  });
}
