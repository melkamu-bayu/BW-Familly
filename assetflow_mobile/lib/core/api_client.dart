import 'dart:async';
import 'dart:io' show Platform;

import 'package:dio/dio.dart';

import 'config.dart';
import 'secure_storage.dart';

class SessionExpiredException implements Exception {}

enum RefreshOutcome { refreshed, rejected, unreachable }

/// Identifies the app in the user's Active Sessions list (no device identifiers).
final String clientUserAgent = () {
  try {
    final os = Platform.isAndroid ? 'Android' : Platform.isIOS ? 'iOS' : Platform.operatingSystem;
    return 'BWFamilyAssetManager ($os)';
  } catch (_) {
    return 'BWFamilyAssetManager';
  }
}();

/// Converts any error from the API layer into a short, user-facing message.
String describeApiError(Object error, {String fallback = 'Something went wrong. Please try again.'}) {
  if (error is DioException) {
    if (error.error is SessionExpiredException) return 'Your session has expired. Please sign in again.';
    switch (error.type) {
      case DioExceptionType.connectionTimeout:
      case DioExceptionType.sendTimeout:
      case DioExceptionType.receiveTimeout:
      case DioExceptionType.connectionError:
        return 'No connection to the BW Family Asset Manager server. Check your internet and try again.';
      default:
        break;
    }
    final status = error.response?.statusCode;
    // Gateway/proxy failures (the hosting proxy or Cloudflare reporting that
    // the server did not answer - typically while it wakes from sleep) carry
    // technical text meant for operators, never for users.
    if (status != null && isGatewayStatus(status)) {
      return 'The server is starting up or busy. Please wait a moment and try again.';
    }
    if (status != null && status >= 500) return 'The server had a problem. Please try again shortly.';
    final data = error.response?.data;
    if (data is Map) {
      final detail = data['detail'];
      if (detail is String && detail.isNotEmpty) return detail;
      final message = data['error'];
      if (message is String && message.isNotEmpty) return message;
    }
    if (status == 403) return 'You do not have permission to do this.';
    if (status == 404) return 'The requested record was not found.';
  }
  return fallback;
}

/// 502/503/504 and Cloudflare's 520-524: the request never reached a
/// healthy server (asleep, restarting or overloaded) - safe to retry reads.
bool isGatewayStatus(int status) => status == 502 || status == 503 || status == 504 || (status >= 520 && status <= 524);

/// Waits between read retries: about 20 s in total, long enough for the
/// hosted server to wake from sleep.
const List<Duration> readRetryDelays = [
  Duration(milliseconds: 800),
  Duration(milliseconds: 1500),
  Duration(seconds: 3),
  Duration(seconds: 5),
  Duration(seconds: 8),
];

class ApiClient {
  ApiClient._internal() {
    _dio = Dio(
      BaseOptions(
        baseUrl: AppConfig.apiBaseUrl,
        connectTimeout: const Duration(seconds: 12),
        sendTimeout: const Duration(seconds: 12),
        receiveTimeout: const Duration(seconds: 20),
        headers: {'Accept': 'application/json', 'User-Agent': clientUserAgent},
      ),
    );

    _dio.interceptors.add(
      InterceptorsWrapper(
        onRequest: (options, handler) async {
          final token = await TokenStorage.instance.getAccessToken();
          if (token != null && !options.path.contains('/auth/login')) {
            options.headers['Authorization'] = 'Bearer $token';
          }
          handler.next(options);
        },
        onError: (error, handler) async {
          final status = error.response?.statusCode;
          final isAuthError = status == 401;
          final alreadyRetried = error.requestOptions.extra['authRetried'] == true;
          final isAuthEndpoint = error.requestOptions.path.contains('/auth/login') ||
              error.requestOptions.path.contains('/auth/refresh');

          if (isAuthError && !alreadyRetried && !isAuthEndpoint) {
            final outcome = await _refreshOnce();
            if (outcome == RefreshOutcome.unreachable) {
              // Offline or server down: keep the session, surface the error.
              return handler.next(error);
            }
            if (outcome == RefreshOutcome.refreshed) {
              final request = error.requestOptions;
              request.extra['authRetried'] = true;
              final token = await TokenStorage.instance.getAccessToken();
              request.headers['Authorization'] = 'Bearer $token';
              try {
                final response = await _dio.fetch(request);
                return handler.resolve(response);
              } on DioException catch (retryError) {
                return handler.next(retryError);
              }
            }

            await TokenStorage.instance.clear();
            _sessionExpired.add(null);
            return handler.reject(
              DioException(
                requestOptions: error.requestOptions,
                response: error.response,
                error: SessionExpiredException(),
                type: DioExceptionType.badResponse,
              ),
            );
          }

          handler.next(error);
        },
      ),
    );
  }

  static final ApiClient instance = ApiClient._internal();
  late final Dio _dio;
  Dio get dio => _dio;

  final _sessionExpired = StreamController<void>.broadcast();

  /// Why the user was signed out (shown once on the sign-in screen).
  String? signOutNotice;

  /// Marks automatic requests (sync) so the server does not count them as
  /// user activity for the idle timeout.
  static final Options backgroundOptions = Options(headers: {'X-Background-Request': '1'});

  /// Fires when the refresh token is rejected and the user must sign in again.
  Stream<void> get sessionExpired => _sessionExpired.stream;

  /// In-flight refresh shared by every request that hit a 401 at the same
  /// time. Without this, N parallel requests each presented the same
  /// rotating refresh token; the server treated the 2nd..Nth as token theft
  /// and revoked every session, logging the user out.
  Future<RefreshOutcome>? _refreshInFlight;

  Future<RefreshOutcome> _refreshOnce() {
    return _refreshInFlight ??= _doRefresh().whenComplete(() => _refreshInFlight = null);
  }

  /// Retries a read while the server is unreachable or waking up
  /// (connection errors, timeouts, 408, 5xx), backing off per
  /// [readRetryDelays]. Only used for GET requests.
  Future<Response<T>> requestWithRetry<T>(
    Future<Response<T>> Function() request, {
    List<Duration> delays = readRetryDelays,
  }) async {
    Object? lastError;
    StackTrace? lastStack;

    for (var attempt = 0; attempt <= delays.length; attempt++) {
      try {
        return await request();
      } on DioException catch (e, st) {
        lastError = e;
        lastStack = st;
        if (e.error is SessionExpiredException) rethrow;
        final status = e.response?.statusCode;
        final retryable = status == null || status == 408 || status >= 500;
        if (!retryable || attempt == delays.length) rethrow;
        await Future<void>.delayed(delays[attempt]);
      }
    }

    Error.throwWithStackTrace(lastError ?? StateError('Request failed'), lastStack ?? StackTrace.current);
  }

  Future<RefreshOutcome> _doRefresh() async {
    final refreshToken = await TokenStorage.instance.getRefreshToken();
    if (refreshToken == null) return RefreshOutcome.rejected;

    try {
      final response = await Dio(
        BaseOptions(
          baseUrl: AppConfig.apiBaseUrl,
          connectTimeout: const Duration(seconds: 12),
          receiveTimeout: const Duration(seconds: 15),
          headers: {'User-Agent': clientUserAgent},
        ),
      ).post('/auth/refresh', data: {'refresh_token': refreshToken});

      final data = response.data as Map<String, dynamic>;
      await TokenStorage.instance.saveTokens(
        accessToken: data['access_token'] as String,
        refreshToken: data['refresh_token'] as String,
      );
      return RefreshOutcome.refreshed;
    } on DioException catch (e) {
      final status = e.response?.statusCode;
      if (status == null || status >= 500 || status == 429) return RefreshOutcome.unreachable;
      // 409 = the token was rotated a moment ago by another request; the
      // stored tokens may already be fresh, so let the caller retry with them.
      if (status == 409) {
        final current = await TokenStorage.instance.getRefreshToken();
        return current != null && current != refreshToken ? RefreshOutcome.refreshed : RefreshOutcome.unreachable;
      }
      final detail = e.response?.data is Map ? (e.response!.data as Map)['detail'] : null;
      if (detail is String && detail.toLowerCase().contains('inactivity')) signOutNotice = '$detail.';
      return RefreshOutcome.rejected;
    } catch (_) {
      return RefreshOutcome.unreachable;
    }
  }
}
