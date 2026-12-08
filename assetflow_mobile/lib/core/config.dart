class AppConfig {
  AppConfig._();

  static const String appName = 'BW Familly Asset Manager';

  /// Shown on the More tab; keep in step with `version:` in pubspec.yaml.
  static const String appVersion = String.fromEnvironment('APP_VERSION', defaultValue: '2.0.0');

  /// Production API is the default so a release APK cannot accidentally use
  /// the Android emulator host URL. Override for local/staging builds with:
  /// --dart-define=API_BASE_URL=https://example.com/api/v1
  static const String apiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'https://bw-familly.ethiodeploy.app/api/v1',
  );

  static const String defaultCurrency = 'ETB';
  static const Duration idleLockTimeout = Duration(minutes: 5);
}
