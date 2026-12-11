import 'dart:async';
import 'dart:math';

import 'package:connectivity_plus/connectivity_plus.dart';
import 'package:dio/dio.dart';
import 'package:sqflite/sqflite.dart';

import 'api_client.dart';
import 'local_db.dart';
import 'outbox_repository.dart';

enum SyncStatus { idle, syncing, error }

/// Drains the outbox against POST /sync/push whenever connectivity returns.
///
/// Guarantees:
///  * only one push runs at a time (connectivity events, manual saves and
///    retries can no longer overlap and double-send);
///  * an item the server *rejects* (validation, permission) is parked as
///    `rejected` and never re-sent automatically -- previously it stayed
///    "pending", so the drain loop re-pushed it forever in a tight loop;
///  * transient failures (offline, 5xx) back off exponentially.
class SyncService {
  SyncService._();
  static final SyncService instance = SyncService._();

  /// Matches the server's SyncPushRequest max_length (200); kept smaller to
  /// bound request size on slow mobile networks.
  static const batchSize = 50;
  static const maxBackoffAttempts = 6;

  StreamSubscription<List<ConnectivityResult>>? _connectivitySub;
  final _statusController = StreamController<SyncStatus>.broadcast();
  Stream<SyncStatus> get statusStream => _statusController.stream;

  bool _running = false;
  Timer? _retryTimer;

  /// The signed-in user; queued records of another user are not uploaded.
  String? currentUserId;

  void start({String? userId}) {
    currentUserId = userId;
    _connectivitySub ??= Connectivity().onConnectivityChanged.listen((results) {
      final isOnline = results.any((r) => r != ConnectivityResult.none);
      if (isOnline) pushOutbox();
    });
    pushOutbox();
  }

  Future<void> stop() async {
    currentUserId = null;
    _retryTimer?.cancel();
    _retryTimer = null;
    await _connectivitySub?.cancel();
    _connectivitySub = null;
  }

  /// Pushes pending entries. Safe to call from anywhere, any number of times.
  Future<void> pushOutbox({int attempt = 0}) async {
    if (_running) return;
    _running = true;
    _retryTimer?.cancel();
    try {
      await _drain();
      _statusController.add(SyncStatus.idle);
    } on DioException catch (e) {
      _statusController.add(SyncStatus.error);
      final status = e.response?.statusCode;
      final transient = status == null || status >= 500 || status == 408 || status == 429;
      if (transient && attempt < maxBackoffAttempts) {
        final delaySeconds = min(60, pow(2, attempt).toInt());
        _retryTimer = Timer(Duration(seconds: delaySeconds), () => pushOutbox(attempt: attempt + 1));
      }
    } catch (_) {
      _statusController.add(SyncStatus.error);
    } finally {
      _running = false;
    }
  }

  Future<void> _drain() async {
    final owner = await LocalDatabase.instance.getMeta('outbox_owner');
    if (owner != null && owner.isNotEmpty && owner != currentUserId) {
      return;   // recorded by another user: kept until they sign in again
    }
    while (true) {
      final batch = await OutboxRepository.instance.pendingEntries(limit: batchSize);
      if (batch.isEmpty) break;
      _statusController.add(SyncStatus.syncing);

      final items = batch
          .map((entry) => {
                'entity_type': entry.entityType,
                // When the user recorded it, not when it happened to sync.
                'client_created_at': entry.clientCreatedAt,
                'payload': entry.payload,
              })
          .toList();

      final response = await ApiClient.instance.dio.post('/sync/push', data: {'items': items}, options: ApiClient.backgroundOptions);
      final results = (response.data['results'] as List).cast<Map<String, dynamic>>();
      final byKey = {for (final r in results) r['idempotency_key'].toString(): r};

      for (final entry in batch) {
        final result = byKey[entry.idempotencyKey];
        final status = result?['status'] as String?;
        if (status == 'applied' || status == 'duplicate') {
          await OutboxRepository.instance.markSynced(entry.id);
        } else {
          await OutboxRepository.instance
              .markRejected(entry.id, result?['error']?.toString() ?? 'Rejected by server');
        }
      }
    }
    await pullSince();
  }

  /// Pulls server-authoritative changes since the last watermark and stores
  /// the new server_time as the next watermark -- never the device clock,
  /// so device/server time drift can't cause missed records.
  Future<void> pullSince() async {
    final lastSync = await LocalDatabase.instance.getMeta('last_sync_watermark') ??
        DateTime.now().toUtc().subtract(const Duration(days: 30)).toIso8601String();

    try {
      final response = await ApiClient.instance.dio.get('/sync/pull', queryParameters: {'since': lastSync}, options: ApiClient.backgroundOptions);
      final data = response.data as Map<String, dynamic>;

      final db = await LocalDatabase.instance.database;
      await db.transaction((txn) async {
        for (final row in (data['revenue'] as List).cast<Map<String, dynamic>>()) {
          await txn.insert('cached_revenue', _cacheRow(row), conflictAlgorithm: ConflictAlgorithm.replace);
        }
        for (final row in (data['expenses'] as List).cast<Map<String, dynamic>>()) {
          await txn.insert('cached_expense', _cacheRow(row), conflictAlgorithm: ConflictAlgorithm.replace);
        }
      });

      await LocalDatabase.instance.setMeta('last_sync_watermark', data['server_time'] as String);
    } catch (_) {
      // Pull failures are non-fatal -- the push side already succeeded, and
      // the watermark is unchanged so the next pull catches up.
    }
  }

  static Map<String, Object?> _cacheRow(Map<String, dynamic> row) => {
        'id': row['id'],
        'transaction_code': row['transaction_code'],
        'business_unit_id': row['business_unit_id'],
        'category': row['category'],
        'amount': row['amount'],
        'txn_date': row['txn_date'],
        'synced': 1,
      };
}
