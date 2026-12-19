/// Role-based home — login ke baad role ke hisaab se sahi dashboard.
/// (nurse -> multi-step signup status check -> dashboard ya wizard)
///
/// `RoleHomeFrame` — shared scaffold for role screens: AppBar + optional
/// refresh/notifications actions + logout-to-account. Sab role homes
/// (nurse/patient/doctor/staff/relative/sos/payments) yahi wrap karte hain.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:wecare_newapp/core/storage/token_storage.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/features/auth/providers/auth_provider.dart';
import 'package:wecare_newapp/routes/nav.dart';

class RoleHomeFrame extends StatelessWidget {
  const RoleHomeFrame({
    super.key,
    required this.title,
    required this.child,
    this.onRefresh,
    this.notificationButton = false,
  });

  final String title;
  final Widget child;
  final Future<void> Function()? onRefresh;
  final bool notificationButton;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: Text(title),
        actions: [
          if (notificationButton)
            IconButton(
              tooltip: 'Notifications',
              icon: const Icon(Icons.notifications_outlined),
              onPressed: () => Navigator.of(context)
                  .pushNamed(AppRoutes.notifications),
            ),
          if (onRefresh != null)
            IconButton(
              tooltip: 'Refresh',
              icon: const Icon(Icons.refresh),
              onPressed: onRefresh,
            ),
          IconButton(
            tooltip: 'Account',
            icon: const Icon(Icons.person_outline),
            onPressed: () => Navigator.of(context)
                .pushNamed(AppRoutes.account),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: onRefresh ?? () async {},
        child: child,
      ),
    );
  }
}

class RoleHomeScreen extends ConsumerStatefulWidget {
  const RoleHomeScreen({super.key});

  @override
  ConsumerState<RoleHomeScreen> createState() => _RoleHomeScreenState();
}

class _RoleHomeScreenState extends ConsumerState<RoleHomeScreen> {
  String? _role;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _resolve();
  }

  Future<void> _resolve() async {
    var role = await TokenStorage.role();
    // server se latest role (blocked/updated) — best effort
    try {
      final me = await ref.read(authProvider.notifier).me();
      if (me != null) role = me.role;
    } catch (_) {}
    if (!mounted) return;
    setState(() {
      _role = role;
      _loading = false;
    });
    if (!_loading && role != null) _go(role);
  }

  void _go(String role) {
    String route;
    switch (role) {
      case 'NURSE':
        route = AppRoutes.nurseDashboard;
      case 'PATIENT':
        route = AppRoutes.patientHome;
      case 'DOCTOR':
        route = AppRoutes.doctorHome;
      case 'STAFF':
        route = AppRoutes.staffHome;
      case 'RELATIVE':
        route = AppRoutes.relativeHome;
      case 'ADMIN':
        route = AppRoutes.home; // admin web par — app mein placeholder
      default:
        route = AppRoutes.login;
    }
    if (route != AppRoutes.home && mounted) {
      Navigator.of(context).pushReplacementNamed(route);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const Scaffold(
        body: Center(child: CircularProgressIndicator()),
      );
    }
    return Scaffold(
      body: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.person, size: 56, color: AppColors.primary),
            const SizedBox(height: 12),
            Text('Role: ${_role ?? "unknown"}'),
            const SizedBox(height: 16),
            ElevatedButton(
              onPressed: () => Navigator.of(context)
                  .pushReplacementNamed(AppRoutes.login),
              child: const Text('Back to login'),
            ),
          ],
        ),
      ),
    );
  }
}
