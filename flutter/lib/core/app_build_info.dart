/// Version badge: pubspec.yaml `version:1.0.0+1` == `v1.0.0 (1)`.
/// (CI Phase 7 mein check hoga; yahan single source ke liye label.)
import 'package:wecare_newapp/config/feature_flags.dart';

class AppBuildInfo {
  AppBuildInfo._();

  static const String versionLabel = kAppVersionLabel;
}
