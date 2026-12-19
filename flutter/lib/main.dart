/// WeCare app entry — Riverpod + single navigatorKey + notifications init.
import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:wecare_newapp/core/notifications/notification_service.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/core/theme/responsive_app_frame.dart';
import 'package:wecare_newapp/routes/app_routes.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  try {
    await Firebase.initializeApp();
    await NotificationService.instance.init();
  } catch (_) {
    // Firebase config (google-services.json) missing — the app still runs —
    // pushes are simply skipped (spec: not fatal in dev).
  }
  runApp(const ProviderScope(child: WeCareApp()));
}

class WeCareApp extends StatelessWidget {
  const WeCareApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'WeCare',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light(),
      navigatorKey: navigatorKey,
      onGenerateRoute: onGenerateRoute,
      builder: (context, child) => ResponsiveAppFrame(child: child ?? const SizedBox()),
      navigatorObservers: [RouteObserverInjector()],
    );
  }
}

/// Navigator observer that updates RouteTracker.
class RouteObserverInjector extends NavigatorObserver {
  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previous) {
    RouteTracker.update(route);
  }

  @override
  void didPop(Route<dynamic> route, Route<dynamic>? previous) {
    RouteTracker.update(previous);
  }

  @override
  void didReplace({Route<dynamic>? newRoute, Route<dynamic>? oldRoute}) {
    RouteTracker.update(newRoute);
  }
}
