import 'package:assetflow_mobile/core/api_client.dart';
import 'package:assetflow_mobile/models/models.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('CurrentUser', () {
    final json = {
      'id': 'u1',
      'email': 'staff@example.com',
      'full_name': 'Staff Member',
      'role': 'staff',
      'biometric_enabled': true,
      'pin_is_set': false,
      'permissions': ['revenue:create', 'revenue:read'],
    };

    test('round-trips through JSON (used for the offline session cache)', () {
      final user = CurrentUser.fromJson(json);
      final again = CurrentUser.fromJson(user.toJson());
      expect(again.email, 'staff@example.com');
      expect(again.biometricEnabled, isTrue);
      expect(again.permissions, ['revenue:create', 'revenue:read']);
    });

    test('permission checks', () {
      final user = CurrentUser.fromJson(json);
      expect(user.can('revenue', 'create'), isTrue);
      expect(user.can('expense', 'create'), isFalse);
      final admin = CurrentUser.fromJson({...json, 'permissions': ['*']});
      expect(admin.can('anything', 'delete'), isTrue);
    });

    test('older servers without permissions still parse', () {
      final legacy = Map<String, dynamic>.from(json)..remove('permissions');
      expect(CurrentUser.fromJson(legacy).permissions, isEmpty);
    });
  });

  group('describeApiError', () {
    final options = RequestOptions(path: '/x');

    test('offline', () {
      final e = DioException(requestOptions: options, type: DioExceptionType.connectionError);
      expect(describeApiError(e), contains('No connection'));
    });

    test('server error message is shown', () {
      final e = DioException(
        requestOptions: options,
        type: DioExceptionType.badResponse,
        response: Response(requestOptions: options, statusCode: 400, data: {'error': 'Insufficient stock'}),
      );
      expect(describeApiError(e), 'Insufficient stock');
    });

    test('forbidden without body', () {
      final e = DioException(
        requestOptions: options,
        type: DioExceptionType.badResponse,
        response: Response(requestOptions: options, statusCode: 403),
      );
      expect(describeApiError(e), contains('permission'));
    });

    test('session expired', () {
      final e = DioException(requestOptions: options, error: SessionExpiredException());
      expect(describeApiError(e), contains('session has expired'));
    });
  });
}
