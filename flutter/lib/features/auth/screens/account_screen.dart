/// Account — profile (me), version badge, update-password, biometric
/// toggle (shared_preferences), logout, delete account.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:wecare_newapp/core/app_build_info.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/features/auth/providers/auth_provider.dart';
import 'package:wecare_newapp/features/auth/services/biometric_service.dart';
import 'package:wecare_newapp/routes/nav.dart';

class AccountScreen extends ConsumerStatefulWidget {
  const AccountScreen({super.key});

  @override
  ConsumerState<AccountScreen> createState() => _AccountScreenState();
}

class _AccountScreenState extends ConsumerState<AccountScreen> {
  bool _biometricOn = false;
  bool _loadingPrefs = true;

  @override
  void initState() {
    super.initState();
    _loadPrefs();
    ref.read(authProvider.notifier).me();
  }

  Future<void> _loadPrefs() async {
    final p = await SharedPreferences.getInstance();
    if (!mounted) return;
    setState(() {
      _biometricOn = p.getBool('biometric_lock') ?? false;
      _loadingPrefs = false;
    });
  }

  Future<void> _toggleBiometric(bool v) async {
    if (v) {
      final ok = await BiometricService.authenticate();
      if (!ok) return;
    }
    final p = await SharedPreferences.getInstance();
    await p.setBool('biometric_lock', v);
    if (mounted) setState(() => _biometricOn = v);
  }

  @override
  Widget build(BuildContext context) {
    final auth = ref.watch(authProvider);
    final user = auth.user;
    final text = Theme.of(context).textTheme;

    return Scaffold(
      appBar: AppBar(title: const Text('Account')),
      body: SafeArea(
        child: RefreshIndicator(
          onRefresh: () => ref.read(authProvider.notifier).me(),
          child: ListView(
            padding: const EdgeInsets.all(16),
            children: [
              Card(
                child: ListTile(
                  leading: const CircleAvatar(
                    backgroundColor: AppColors.primaryLight,
                    child: Icon(Icons.person, color: AppColors.primary),
                  ),
                  title: Text(user?.name ?? 'Loading…'),
                  subtitle: Text(
                      '${user?.phone ?? ''} · ${user?.role ?? ''}'),
                ),
              ),
              const SizedBox(height: 12),
              Card(
                child: Column(
                  children: [
                    ListTile(
                      leading: const Icon(Icons.lock_outline),
                      title: const Text('Update password'),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () => Navigator.of(context)
                          .pushNamed(AppRoutes.updatePassword),
                    ),
                    if (!_loadingPrefs)
                      SwitchListTile(
                        secondary: const Icon(Icons.fingerprint),
                        title: const Text('Biometric lock'),
                        subtitle: const Text(
                            'Ask for fingerprint/face when opening the app'),
                        value: _biometricOn,
                        onChanged: _toggleBiometric,
                      ),
                    ListTile(
                      leading: const Icon(Icons.notifications_outlined),
                      title: const Text('Notifications'),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () => Navigator.of(context)
                          .pushNamed(AppRoutes.notifications),
                    ),
                    ListTile(
                      leading: const Icon(Icons.logout,
                          color: AppColors.danger),
                      title: const Text('Logout',
                          style: TextStyle(color: AppColors.danger)),
                      onTap: () async {
                        await ref.read(authProvider.notifier).logout();
                        if (context.mounted) {
                          Navigator.of(context).pushNamedAndRemoveUntil(
                              AppRoutes.login, (r) => false);
                        }
                      },
                    ),
                    ListTile(
                      leading: const Icon(Icons.delete_outline,
                          color: AppColors.danger),
                      title: const Text('Delete account',
                          style: TextStyle(color: AppColors.danger)),
                      onTap: () => Navigator.of(context)
                          .pushNamed(AppRoutes.deleteAccount),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 16),
              Center(
                child: Text(
                  AppBuildInfo.versionLabel,
                  style: text.bodySmall
                      ?.copyWith(color: AppColors.textSecondary),
                ),
              ),
              const SizedBox(height: 24),
            ],
          ),
        ),
      ),
    );
  }
}
