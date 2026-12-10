class CurrentUser {
  final String id;
  final String email;
  final String fullName;
  final String role;
  final bool biometricEnabled;
  final bool pinIsSet;

  /// 'resource:action' strings from /auth/me, or ['*'] for super_admin.
  /// Used only to decide what to *show*; the server enforces every check.
  final List<String> permissions;

  /// Minutes without activity before automatic sign-out (0 = off); set by the server.
  final int idleTimeoutMinutes;

  CurrentUser({
    required this.id,
    required this.email,
    required this.fullName,
    required this.role,
    this.biometricEnabled = false,
    this.pinIsSet = false,
    this.permissions = const [],
    this.idleTimeoutMinutes = 0,
  });

  bool can(String resource, String action) =>
      permissions.contains('*') || permissions.contains('$resource:$action');

  factory CurrentUser.fromJson(Map<String, dynamic> json) => CurrentUser(
        id: json['id'] as String,
        email: json['email'] as String,
        fullName: json['full_name'] as String,
        role: json['role'] as String,
        biometricEnabled: json['biometric_enabled'] as bool? ?? false,
        pinIsSet: json['pin_is_set'] as bool? ?? false,
        permissions: (json['permissions'] as List?)?.map((e) => e.toString()).toList() ?? const [],
        idleTimeoutMinutes: (json['idle_timeout_minutes'] as num?)?.toInt() ?? 0,
      );

  Map<String, dynamic> toJson() => {
        'id': id,
        'email': email,
        'full_name': fullName,
        'role': role,
        'biometric_enabled': biometricEnabled,
        'pin_is_set': pinIsSet,
        'permissions': permissions,
        'idle_timeout_minutes': idleTimeoutMinutes,
      };
}
