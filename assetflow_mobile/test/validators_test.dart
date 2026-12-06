import 'package:assetflow_mobile/core/validation/validators.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('Validators.email', () {
    test('accepts normal addresses', () {
      expect(Validators.email('admin@assetflow.app'), isNull);
      expect(Validators.email('  a.b@c.et '), isNull);
    });
    test('rejects empty and malformed', () {
      expect(Validators.email(''), isNotNull);
      expect(Validators.email('no-at-sign'), isNotNull);
      expect(Validators.email('a@b'), isNotNull);
    });
  });

  group('Validators.newPassword mirrors the server policy', () {
    test('too short', () => expect(Validators.newPassword('short'), isNotNull));
    test('leading space', () => expect(Validators.newPassword(' Correct-Horse-9'), isNotNull));
    test('repetitive', () => expect(Validators.newPassword('aaaaaaaaaaaa'), isNotNull));
    test('strong', () => expect(Validators.newPassword('Correct-Horse-Battery-9'), isNull));
  });

  group('Validators.pin', () {
    test('4-8 digits only', () {
      expect(Validators.pin('1234'), isNull);
      expect(Validators.pin('12345678'), isNull);
      expect(Validators.pin('123'), isNotNull);
      expect(Validators.pin('12a4'), isNotNull);
      expect(Validators.pin('123456789'), isNotNull);
    });
  });

  group('Validators.amount', () {
    test('valid amounts', () {
      expect(Validators.amount('10'), isNull);
      expect(Validators.amount('1,250.50'), isNull);
    });
    test('invalid amounts', () {
      expect(Validators.amount(''), isNotNull);
      expect(Validators.amount('0'), isNotNull);
      expect(Validators.amount('-5'), isNotNull);
      expect(Validators.amount('1.999'), isNotNull);
      expect(Validators.amount('abc'), isNotNull);
    });
  });
}
