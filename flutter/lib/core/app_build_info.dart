/// Version badge: pubspec.yaml `version:1.0.0+1` == `v1.0.0 (1)`.
/// (checked in CI Phase 7; single source of truth for the label.)
import 'package:wecare_newapp/config/feature_flags.dart';

class AppBuildInfo {
  AppBuildInfo._();

  static const String versionLabel = kAppVersionLabel;
}
