/// Pure form validators, shared by screens and covered by unit tests.
class Validators {
  Validators._();

  static final _email = RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]+$');

  static String? email(String? value) {
    final v = value?.trim() ?? '';
    if (v.isEmpty) return 'Enter your email address';
    if (!_email.hasMatch(v)) return 'Enter a valid email address';
    return null;
  }

  static String? requiredText(String? value, {String field = 'This field'}) {
    if (value == null || value.trim().isEmpty) return '$field is required';
    return null;
  }

  /// Mirrors the server policy (app/core/security.validate_password_strength).
  static String? newPassword(String? value, {int minLength = 10}) {
    final v = value ?? '';
    if (v.length < minLength) return 'Use at least $minLength characters';
    if (v.length > 128) return 'Use at most 128 characters';
    if (v.trim() != v) return 'Must not start or end with a space';
    if (v.split('').toSet().length < 4) return 'Too repetitive';
    return null;
  }

  static String? pin(String? value) {
    final v = value ?? '';
    if (!RegExp(r'^\d{4,8}$').hasMatch(v)) return 'PIN must be 4–8 digits';
    return null;
  }

  /// Positive amount with at most two decimals (the server stores NUMERIC(16,2)).
  static String? amount(String? value) {
    final v = (value ?? '').trim().replaceAll(',', '');
    if (v.isEmpty) return 'Enter an amount';
    if (!RegExp(r'^\d+(\.\d{1,2})?$').hasMatch(v)) return 'Use a number with up to 2 decimals';
    final parsed = double.tryParse(v);
    if (parsed == null || parsed <= 0) return 'Amount must be greater than zero';
    if (parsed >= 1e14) return 'Amount is too large';
    return null;
  }
}
