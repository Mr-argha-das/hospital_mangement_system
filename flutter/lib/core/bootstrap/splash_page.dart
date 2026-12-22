/// Splash — session check par seedha role-appropriate home.
import 'package:flutter/material.dart';

import 'package:wecare_newapp/core/storage/token_storage.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/routes/nav.dart';

class SplashPage extends StatefulWidget {
  const SplashPage({super.key});

  @override
  State<SplashPage> createState() => _SplashPageState();
}

class _SplashPageState extends State<SplashPage> {
  @override
  void initState() {
    super.initState();
    _boot();
  }

  Future<void> _boot() async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    if (!mounted) return;
    final has = await TokenStorage.hasToken();
    if (!mounted) return;
    Navigator.of(context).pushReplacementNamed(
      has ? AppRoutes.home : AppRoutes.login,
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppColors.primary,
      body: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Image.asset(
              'assets/branding/wecare_logo.jpg',
              width: 320,
              height: 176,
              fit: BoxFit.contain,
            ),
            const SizedBox(height: 18),
            SizedBox(
              width: 28,
              height: 28,
              child: const CircularProgressIndicator(
                color: Colors.white,
                strokeWidth: 2.5,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
