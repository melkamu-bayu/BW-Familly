import 'dart:async';
import 'package:flutter/foundation.dart';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:dio/dio.dart';

import '../core/api_client.dart';
import '../core/local_db.dart';
import '../core/secure_storage.dart';
import '../core/sync_service.dart';
import '../models/models.dart';

enum AuthStatus { unknown, authenticated, unauthenticated }

class AuthState {
  final AuthStatus status;
  final CurrentUser? user;

  const AuthState({required this.status, this.user});

  const AuthState.unknown() : this(status: AuthStatus.unknown);
  const AuthState.unauthenticated() : this(status: AuthStatus.unauthenticated);
  const AuthState.authenticated(CurrentUser user) : this(status: AuthStatus.authenticated, user: user);

  /// Mirrors the RBAC matrix from the backend's Section 19 role table, used
  /// only to decide which nav items/FABs to *show* -- the server remains the
  /// real enforcement point (require_permission on every endpoint).
  bool get canManageAssets => user?.role == 'super_admin' || user?.role == 'manager';
  bool get canRecordTransactions =>
      (user?.can('revenue', 'create') ?? false) || (user?.can('expense', 'create') ?? false) ||
      const ['super_admin', 'manager', 'accountant', 'staff'].contains(user?.role);
  bool get isViewer => user?.role == 'viewer';
  bool get isAdmin => user?.role == 'super_admin';
}

class AuthNotifier extends StateNotifier<AuthState> {
  AuthNotifier() : super(const AuthState.unknown()) {
    _expiredSub = ApiClient.instance.sessionExpired.listen((_) {
      if (state.status == AuthStatus.authenticated) {
        state = const AuthState.unauthenticated();
      }
    });
    _restoreSession();
  }

  /// Starts in a fixed state without restoring a session (widget tests).
  @visibleForTesting
  AuthNotifier.withState(super.initial);

  StreamSubscription<void>? _expiredSub;

  @override
  void dispose() {
    _expiredSub?.cancel();
    super.dispose();
  }

  Future<void> _restoreSession() async {
    final token = await TokenStorage.instance.getAccessToken();
    if (token == null) {
      state = const AuthState.unauthenticated();
      return;
    }
    // Reopening the app must not revive a session that went idle, even offline
    // (the server enforces the same limit when it can be reached).
    if (await _idleSinceLastUse()) {
      await logout(idle: true);
      return;
    }
    try {
      final response = await ApiClient.instance.dio.get('/auth/me');
      final json = response.data as Map<String, dynamic>;
      await TokenStorage.instance.saveCachedUser(json);
      state = AuthState.authenticated(CurrentUser.fromJson(json));
      SyncService.instance.start(userId: state.user!.id);
    } on DioException catch (e) {
      // Only a rejected session means "sign in again". Being offline (or the
      // server being briefly down) must not log the user out: open with the
      // last known profile and let the outbox queue work until we reconnect.
      final rejected = e.error is SessionExpiredException || e.response?.statusCode == 401;
      final cached = rejected ? null : await TokenStorage.instance.getCachedUser();
      if (cached != null) {
        state = AuthState.authenticated(CurrentUser.fromJson(cached));
        SyncService.instance.start(userId: state.user!.id);
      } else {
        await TokenStorage.instance.clear();
        state = const AuthState.unauthenticated();
      }
    } catch (_) {
      await TokenStorage.instance.clear();
      state = const AuthState.unauthenticated();
    }
  }

  Future<String?> login(String email, String password) async {
    try {
      final response = await ApiClient.instance.requestWithRetry(() => ApiClient.instance.dio.post('/auth/login', data: {
        'email': email,
        'password': password,
      }));
      final data = response.data as Map<String, dynamic>;
      await TokenStorage.instance.saveTokens(
        accessToken: data['access_token'] as String,
        refreshToken: data['refresh_token'] as String,
      );

      final meResponse = await ApiClient.instance.dio.get('/auth/me');
      final json = meResponse.data as Map<String, dynamic>;
      await TokenStorage.instance.saveCachedUser(json);
      state = AuthState.authenticated(CurrentUser.fromJson(json));
      await TokenStorage.instance.saveLastActivity(DateTime.now());
      SyncService.instance.start(userId: state.user!.id);
      return null; // no error
    } on DioException catch (e) {
      final status = e.response?.statusCode;
      if (status == 401) return 'Incorrect email or password.';
      if (status == 429) return 'Too many failed attempts. Please wait a few minutes and try again.';
      if (status == 403) return 'Your account is not allowed to sign in.';
      if (status == 404) return 'Authentication service was not found.';
      if (status != null && status >= 500) return 'The BW Family Asset Manager server had a problem. Please try again shortly.';
      return 'Unable to reach the BW Family Asset Manager server. Please try again.';
    } catch (_) {
      return 'Unable to sign in. Please try again.';
    }
  }

  static const idleSignOutMessage = 'You have been logged out due to inactivity. Please sign in again.';

  Future<bool> _idleSinceLastUse() async => isIdleSinceLastUse(
        await TokenStorage.instance.getCachedUser(),
        await TokenStorage.instance.getLastActivity(),
        DateTime.now(),
      );

  /// True when the saved last activity is older than the user's limit
  /// (default 15 minutes). Unknown activity or profile: let the server decide.
  @visibleForTesting
  static bool isIdleSinceLastUse(Map<String, dynamic>? cachedUser, DateTime? lastActivity, DateTime now) {
    if (cachedUser == null || lastActivity == null) return false;
    final minutes = CurrentUser.fromJson(cachedUser).idleTimeoutMinutes;
    final limit = (minutes >= 1 && minutes <= 15) ? minutes : 15;
    return now.toUtc().difference(lastActivity.toUtc()) > Duration(minutes: limit);
  }

  /// The user's 'Log out after inactivity' limit changed (here or on another device).
  Future<void> updateIdleMinutes(int minutes) async {
    final u = state.user;
    if (u == null || state.status != AuthStatus.authenticated || minutes == u.idleTimeoutMinutes) return;
    final json = {...u.toJson(), 'idle_timeout_minutes': minutes};
    state = AuthState.authenticated(CurrentUser.fromJson(json));
    await TokenStorage.instance.saveCachedUser(json);
  }

  /// Ends the session on the server. [idle]: automatic sign-out after inactivity.
  /// Cached server data is removed from the phone; records recorded offline and
  /// not yet uploaded stay and upload when the same user signs in again.
  Future<void> logout({bool idle = false}) async {
    if (idle) ApiClient.instance.signOutNotice = idleSignOutMessage;
    final refreshToken = await TokenStorage.instance.getRefreshToken();
    if (refreshToken != null) {
      try {
        await ApiClient.instance.dio.post('/auth/logout', data: {'refresh_token': refreshToken, 'reason': idle ? 'idle' : 'user'});
      } catch (_) {
        // best-effort server-side revoke; local logout proceeds regardless
      }
    }
    await TokenStorage.instance.clear();
    await SyncService.instance.stop();
    state = const AuthState.unauthenticated();
    // Cached server data is removed right after; signing out never waits on storage.
    unawaited(LocalDatabase.instance.clearCachedServerData().then((_) {}, onError: (_) {}));
  }

  /// Changes the password; the server signs out every other session.
  /// Returns null on success or a user-facing error message.
  Future<String?> changePassword(String currentPassword, String newPassword) async {
    try {
      await ApiClient.instance.dio.post('/auth/change-password', data: {
        'current_password': currentPassword,
        'new_password': newPassword,
      });
      return null;
    } catch (e) {
      return describeApiError(e, fallback: 'Could not change the password.');
    }
  }

  /// Re-fetches /auth/me and updates state -- call after anything that
  /// changes server-side user fields (biometric toggle, PIN set) so the UI
  /// reflects reality instead of a stale cached CurrentUser.
  Future<void> refreshUser() async {
    if (state.status != AuthStatus.authenticated) return;
    try {
      final response = await ApiClient.instance.dio.get('/auth/me');
      final json = response.data as Map<String, dynamic>;
      await TokenStorage.instance.saveCachedUser(json);
      state = AuthState.authenticated(CurrentUser.fromJson(json));
    } catch (_) {
      // Leave state as-is; the next natural request will surface any real auth problem.
    }
  }
}

final authProvider = StateNotifierProvider<AuthNotifier, AuthState>((ref) => AuthNotifier());
