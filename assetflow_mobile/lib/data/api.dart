import 'package:dio/dio.dart';
import 'package:uuid/uuid.dart';

import '../core/api_client.dart';

/// Thin JSON helpers over the shared [ApiClient] (auth, refresh and
/// retry logic live there). Every write that moves money sends a fresh
/// idempotency key; callers keep the same key across retries of one action.
class Api {
  Api._();

  static Dio get _dio => ApiClient.instance.dio;
  static const _uuid = Uuid();

  static String newKey() => _uuid.v4();

  static Map<String, dynamic> _clean(Map<String, dynamic>? q) {
    final out = <String, dynamic>{};
    q?.forEach((k, v) {
      if (v != null && v.toString().isNotEmpty) out[k] = v;
    });
    return out;
  }

  static Future<dynamic> get(String path, {Map<String, dynamic>? query}) async {
    final r = await ApiClient.instance.requestWithRetry(() => _dio.get(path, queryParameters: _clean(query)));
    return r.data;
  }

  static Future<List<Map<String, dynamic>>> list(String path, {Map<String, dynamic>? query}) async {
    final data = await get(path, query: query);
    final items = data is Map && data['items'] is List ? data['items'] as List : data as List;
    return items.cast<Map<String, dynamic>>();
  }

  static Future<dynamic> post(String path, [Object? body]) async => (await _dio.post(path, data: body ?? {})).data;

  static Future<dynamic> patch(String path, [Object? body]) async => (await _dio.patch(path, data: body ?? {})).data;

  static Future<void> delete(String path) async => _dio.delete(path);
}
