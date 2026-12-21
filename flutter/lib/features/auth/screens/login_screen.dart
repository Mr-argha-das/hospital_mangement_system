/// Login — phone + password (or OTP link). Wrong password = HTTP401 which
/// ApiClient skips on the login screen (401 handler covered by tests).
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:wecare_newapp/core/app_build_info.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/features/auth/providers/auth_provider.dart';
import 'package:wecare_newapp/features/auth/services/auth_service.dart';
import 'package:wecare_newapp/features/auth/models/auth_models.dart';
import 'package:wecare_newapp/config/api.dart';
import 'package:wecare_newapp/routes/nav.dart';

class LoginScreen extends ConsumerStatefulWidget {
  const LoginScreen({super.key});

  @override
  ConsumerState<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends ConsumerState<LoginScreen> {
  final _phone = TextEditingController();
  final _password = TextEditingController();
  String? _error;
  late final Future<PublicSettings?> _settingsFuture;
  bool _busy = false;
  bool _obscure = true;

  @override
  void initState() {
    super.initState();
    _settingsFuture = _loadSettings();
  }

  Future<PublicSettings?> _loadSettings() async {
    try {
      return await AuthService().publicSettings();
    } catch (_) {
      return null;
    }
  }

  @override
  void dispose() {
    _phone.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final phone = _phone.text.trim();
    final pw = _password.text;
    if (phone.length < 10) {
      setState(() => _error = 'Enter a 10-digit phone number');
      return;
    }
    if (pw.isEmpty) {
      setState(() => _error = 'Enter password');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final err = await ref.read(authProvider.notifier).loginPassword(phone, pw);
    if (!mounted) return;
    setState(() => _busy = false);
    if (err != null) {
      setState(() => _error = err);
      return;
    }
    Navigator.of(context)
        .pushNamedAndRemoveUntil(AppRoutes.home, (r) => false);
  }

  Future<void> _sendOtp() async {
    final phone = _phone.text.trim();
    if (phone.length < 10) {
      setState(() => _error = 'Enter a 10-digit phone number first');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final err = await ref.read(authProvider.notifier).sendOtp(phone);
    if (!mounted) return;
    setState(() => _busy = false);
    if (err != null) {
      setState(() => _error = err);
      return;
    }
    Navigator.of(context).pushNamed(AppRoutes.otp, arguments: phone);
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 440),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  FutureBuilder<PublicSettings?>(
                    future: _settingsFuture,
                    builder: (context, snapshot) {
                      final settings = snapshot.data;
                      final logoPath = settings?.logoUrl;
                      final logoUri = logoPath == null || logoPath.isEmpty
                          ? null
                          : Uri.parse(kApiBaseUrl).resolve(logoPath);
                      return Column(
                        children: [
                          Container(
                            width: 76,
                            height: 76,
                            alignment: Alignment.center,
                            decoration: BoxDecoration(
                              color: AppColors.primary.withValues(alpha: 0.08),
                              borderRadius: BorderRadius.circular(22),
                            ),
                            child: logoUri == null
                                ? const Icon(Icons.health_and_safety,
                                    size: 42, color: AppColors.primary)
                                : ClipRRect(
                                    borderRadius: BorderRadius.circular(20),
                                    child: Image.network(
                                      logoUri.toString(),
                                      width: 72,
                                      height: 72,
                                      fit: BoxFit.cover,
                                      errorBuilder: (_, __, ___) =>
                                          const Icon(Icons.health_and_safety,
                                              size: 42,
                                              color: AppColors.primary),
                                    ),
                                  ),
                          ),
                          const SizedBox(height: 10),
                          Text(
                            settings?.companyName ?? 'WeCare',
                            textAlign: TextAlign.center,
                            style: text.headlineSmall
                                ?.copyWith(fontWeight: FontWeight.w800),
                          ),
                        ],
                      );
                    },
                  ),
                  const SizedBox(height: 4),
                  Text('Sign in with your account',
                      textAlign: TextAlign.center, style: text.bodySmall),
                  const SizedBox(height: 24),
                  TextField(
                    controller: _phone,
                    keyboardType: TextInputType.phone,
                    maxLength: 12,
                    decoration: const InputDecoration(
                      labelText: 'Phone number',
                      counterText: '',
                    ),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _password,
                    obscureText: _obscure,
                    decoration: InputDecoration(
                      labelText: 'Password',
                      suffixIcon: IconButton(
                        icon: Icon(_obscure
                            ? Icons.visibility_off
                            : Icons.visibility),
                        onPressed: () => setState(() => _obscure = !_obscure),
                      ),
                    ),
                  ),
                  if (_error != null) ...[
                    const SizedBox(height: 12),
                    Text(_error!,
                        style: const TextStyle(color: AppColors.danger)),
                  ],
                  const SizedBox(height: 18),
                  ElevatedButton(
                    onPressed: _busy ? null : _submit,
                    child: _busy
                        ? const SizedBox(
                            width: 22,
                            height: 22,
                            child: CircularProgressIndicator(
                                strokeWidth: 2.5, color: Colors.white),
                          )
                        : const Text('Login'),
                  ),
                  const SizedBox(height: 10),
                  OutlinedButton(
                    onPressed: _busy ? null : _sendOtp,
                    child: const Text('Continue with OTP'),
                  ),
                  const SizedBox(height: 16),
                  Center(
                    child: Wrap(
                      spacing: 16,
                      children: [
                        TextButton(
                          onPressed: _busy
                              ? null
                              : () => Navigator.of(context)
                                  .pushNamed(AppRoutes.resetPassword),
                          child: const Text('Forgot password?'),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 24),
                  Center(
                    child: Wrap(
                      alignment: WrapAlignment.center,
                      spacing: 8,
                      children: [
                        for (final section in const ['about', 'terms', 'privacy'])
                          TextButton(
                            onPressed: () => Navigator.of(context).pushNamed(
                              AppRoutes.publicContent,
                              arguments: section,
                            ),
                            child: Text(switch (section) {
                              'terms' => 'Terms',
                              'privacy' => 'Privacy',
                              _ => 'About',
                            }),
                          ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 4),
                  Center(
                    child: Text(
                      AppBuildInfo.versionLabel,
                      style: text.bodySmall
                          ?.copyWith(color: AppColors.textSecondary),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
