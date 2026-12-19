/// API base URL — SIRF yahan, build time par `--dart-define` se.
/// Secrets/keys yahan KABHI nahi.
///
///   flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000
const String kApiBaseUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'https://wecarehhcs.in', // production default
);
