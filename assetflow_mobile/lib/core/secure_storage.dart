import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Thin wrapper around Keychain (iOS) / Keystore (Android) so tokens never
/// touch SQLite or shared_preferences in plaintext.
class TokenStorage {
  TokenStorage._();
  static final TokenStorage instance = TokenStorage._();

  final _storage = const FlutterSecureStorage(
    aOptions: AndroidOptions(encryptedSharedPreferences: true),
  );

  static const _accessKey = 'assetflow_access_token';
  static const _refreshKey = 'assetflow_refresh_token';
  static const _userKey = 'assetflow_cached_user';
  static const _activityKey = 'assetflow_last_activity';

  /// Time of the user's last interaction, so reopening the app cannot revive a
  /// session that went idle (also when offline, where the server cannot say so).
  Future<void> saveLastActivity(DateTime at) => _storage.write(key: _activityKey, value: at.toUtc().toIso8601String());

  Future<DateTime?> getLastActivity() async {
    final raw = await _storage.read(key: _activityKey);
    return raw == null ? null : DateTime.tryParse(raw);
  }

  Future<void> saveTokens({required String accessToken, required String refreshToken}) async {
    await _storage.write(key: _accessKey, value: accessToken);
    await _storage.write(key: _refreshKey, value: refreshToken);
  }

  Future<String?> getAccessToken() => _storage.read(key: _accessKey);
  Future<String?> getRefreshToken() => _storage.read(key: _refreshKey);

  /// Last successfully loaded /auth/me payload, so the app can open offline
  /// with a still-valid session instead of forcing a sign-in.
  Future<void> saveCachedUser(Map<String, dynamic> json) =>
      _storage.write(key: _userKey, value: jsonEncode(json));

  Future<Map<String, dynamic>?> getCachedUser() async {
    final raw = await _storage.read(key: _userKey);
    if (raw == null) return null;
    try {
      return jsonDecode(raw) as Map<String, dynamic>;
    } catch (_) {
      return null;
    }
  }

  Future<void> clear() async {
    await _storage.delete(key: _accessKey);
    await _storage.delete(key: _refreshKey);
    await _storage.delete(key: _userKey);
    await _storage.delete(key: _activityKey);
  }
}
