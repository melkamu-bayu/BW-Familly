import 'dart:async';

import 'package:dio/dio.dart';

import 'config.dart';
import 'secure_storage.dart';

class SessionExpiredException implements Exception {}

enum RefreshOutcome { refreshed, rejected, unreachable }

/// Converts any error from the API layer into a short, user-facing message.
String describeApiError(Object error, {String fallback = 'Something went wrong. Please try again.'}) {
  if (error is DioException) {
    if (error.error is SessionExpiredException) return 'Your session has expired. Please sign in again.';
    switch (error.type) {
      case DioExceptionType.connectionTimeout:
      case DioExceptionType.sendTimeout:
      case DioExceptionType.receiveTimeout:
      case DioExceptionType.connectionError:
        return 'No connection to the BW Familly Asset Manager server. Check your internet and try again.';
      default:
        break;
    }
    final data = error.response?.data;
    if (data is Map) {
      final message = data['error'] ?? data['detail'];
      if (message is String && message.isNotEmpty) return message;
    }
    final status = error.response?.statusCode;
    if (status == 403) return 'You do not have permission to do this.';
    if (status == 404) return 'The requested record was not found.';
    if (status != null && status >= 500) return 'The server had a problem. Please try again shortly.';
  }
  return fallback;
}

class ApiClient {
  ApiClient._internal() {
    _dio = Dio(
      BaseOptions(
        baseUrl: AppConfig.apiBaseUrl,
        connectTimeout: const Duration(seconds: 12),
        sendTimeout: const Duration(seconds: 12),
        receiveTimeout: const Duration(seconds: 20),
        headers: const {'Accept': 'application/json'},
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

  Future<Response<T>> requestWithRetry<T>(
    Future<Response<T>> Function() request, {
    int maxAttempts = 3,
  }) async {
    Object? lastError;
    StackTrace? lastStack;

    for (var attempt = 1; attempt <= maxAttempts; attempt++) {
      try {
        return await request();
      } on DioException catch (e, st) {
        lastError = e;
        lastStack = st;
        final status = e.response?.statusCode;
        final retryable = status == null || status == 408 || status >= 500;
        if (!retryable || attempt == maxAttempts) rethrow;
        await Future<void>.delayed(Duration(milliseconds: 700 * attempt));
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
      return RefreshOutcome.rejected;
    } catch (_) {
      return RefreshOutcome.unreachable;
    }
  }
}
