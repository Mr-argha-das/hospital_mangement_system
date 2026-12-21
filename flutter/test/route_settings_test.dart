/// Route settings pass-through — `RouteTracker.current` reads the route name
/// from settings, enabling ApiClient's 401 login-screen guard.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:wecare_newapp/routes/app_routes.dart';

void main() {
  test('onGenerateRoute propagates route name via settings', () {
    const names = [
      AppRoutes.splash,
      AppRoutes.login,
      AppRoutes.home,
      AppRoutes.patientHome,
      AppRoutes.relativeHome,
      AppRoutes.doctorHome,
      AppRoutes.nurseDashboard,
    ];
    for (final name in names) {
      final r = onGenerateRoute(RouteSettings(name: name));
      expect(r, isNotNull, reason: name);
      expect(r!.settings.name, name, reason: name);
    }
  });

  test('unknown route still builds with its name (404 page)', () {
    final r = onGenerateRoute(const RouteSettings(name: '/nope'));
    expect(r, isNotNull);
    expect(r!.settings.name, '/nope');
  });
}
