/// Staff home (Step5) — application form (POST /staff/apply) + profile
/// (GET/PUT /staff/profile).
import 'package:flutter/material.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/core/bootstrap/role_home.dart';
import 'package:wecare_newapp/features/notifications/notifications_inbox.dart';

class StaffHomeScreen extends StatefulWidget {
  const StaffHomeScreen({super.key});

  @override
  State<StaffHomeScreen> createState() => _StaffHomeScreenState();
}

class _StaffHomeScreenState extends State<StaffHomeScreen> {
  Map<String, dynamic>? _profile;
  bool _loading = true;
  String? _error;

  final _fullName = TextEditingController();
  final _email = TextEditingController();
  final _experience = TextEditingController();
  final _expectedSalary = TextEditingController();

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _fullName.dispose();
    _email.dispose();
    _experience.dispose();
    _expectedSalary.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final j = await ApiClient.get('/staff/profile');
      if (!mounted) return;
      final prof = (j['profile'] as Map?)?.cast<String, dynamic>() ??
          j.cast<String, dynamic>();
      setState(() {
        _profile = prof['full_name'] != null || prof['status'] != null
            ? prof
            : null;
        _loading = false;
      });
      if (_profile != null) {
        _fullName.text = _profile!['full_name']?.toString() ?? '';
        _email.text = _profile!['email']?.toString() ?? '';
        _experience.text = _profile!['experience_years']?.toString() ?? '';
        _expectedSalary.text =
            _profile!['expected_salary']?.toString() ?? '';
      }
    } on ApiError catch (e) {
      //404 = koi application nahi — form dikha do
      if (mounted) {
        setState(() {
          _profile = null;
          _error = e.status == 404 ? null : e.message;
          _loading = false;
        });
      }
    }
  }

  Future<void> _submitApplication() async {
    if (_fullName.text.trim().isEmpty || _email.text.trim().isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Name aur email zaroori hain')),
      );
      return;
    }
    try {
      await ApiClient.post('/staff/apply', body: {
        'full_name': _fullName.text.trim(),
        'email': _email.text.trim(),
        if (_experience.text.trim().isNotEmpty)
          'experience_years': int.tryParse(_experience.text.trim()) ?? 0,
        if (_expectedSalary.text.trim().isNotEmpty)
          'expected_salary':
              int.tryParse(_expectedSalary.text.trim()) ?? 0,
      });
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Application submitted')));
      }
      await _load();
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  Future<void> _saveProfile() async {
    try {
      await ApiClient.put('/staff/profile', body: {
        'full_name': _fullName.text.trim(),
        'email': _email.text.trim(),
        if (_experience.text.trim().isNotEmpty)
          'experience_years': int.tryParse(_experience.text.trim()) ?? 0,
        if (_expectedSalary.text.trim().isNotEmpty)
          'expected_salary':
              int.tryParse(_expectedSalary.text.trim()) ?? 0,
      });
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(const SnackBar(content: Text('Profile saved')));
      }
      await _load();
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    if (_loading) {
      return const RoleHomeFrame(
        title: 'Staff',
        child: Center(child: CircularProgressIndicator()),
      );
    }
    final hasApp = _profile != null;
    return RoleHomeFrame(
      title: 'Staff',
      onRefresh: _load,
      notificationButton: true,
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(16),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 520),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (_error != null)
                Card(
                  child: ListTile(
                    leading: const Icon(Icons.error_outline,
                        color: AppColors.danger),
                    title: Text(_error!),
                    trailing: TextButton(
                        onPressed: _load, child: const Text('Retry')),
                  ),
                ),
              if (hasApp)
                Card(
                  child: ListTile(
                    leading: const Icon(Icons.verified_outlined,
                        color: AppColors.success),
                    title: Text(
                        'Application: ${_profile!['status'] ?? 'SUBMITTED'}'),
                    subtitle: Text(
                        'Submitted: ${_profile!['created_at'] ?? ''}'),
                  ),
                ),
              const SizedBox(height: 12),
              Text(hasApp ? 'My profile' : 'Staff application',
                  style: text.titleMedium),
              const SizedBox(height: 8),
              TextField(
                controller: _fullName,
                decoration:
                    const InputDecoration(labelText: 'Full name *'),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: _email,
                keyboardType: TextInputType.emailAddress,
                decoration: const InputDecoration(labelText: 'Email *'),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: _experience,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(
                    labelText: 'Experience (years)'),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: _expectedSalary,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(
                    labelText: 'Expected salary (₹/month)'),
              ),
              const SizedBox(height: 16),
              FilledButton.icon(
                onPressed: hasApp ? _saveProfile : _submitApplication,
                icon: Icon(hasApp ? Icons.save_outlined : Icons.send),
                label: Text(
                    hasApp ? 'Save profile' : 'Submit application'),
              ),
              const SizedBox(height: 12),
              OutlinedButton.icon(
                onPressed: () => Navigator.of(context).push(
                  MaterialPageRoute<void>(
                      builder: (_) => const NotificationsInboxScreen()),
                ),
                icon: const Icon(Icons.notifications_outlined),
                label: const Text('Notifications'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
