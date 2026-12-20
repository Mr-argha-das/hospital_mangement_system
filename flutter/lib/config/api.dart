/// API base URL — ONLY here, at build time via `--dart-define`.
/// Secrets/keys are NEVER committed here.
///
///   flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000
const String kApiBaseUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'https://wecarehhcs.in', // production default
);
