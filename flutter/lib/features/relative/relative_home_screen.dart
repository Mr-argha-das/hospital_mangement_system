/// Relative home (Step5) — request access (POST /relative/request-access)
/// + view linked patient data (GET /relative/patient-data).
import 'package:flutter/material.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/core/bootstrap/role_home.dart';
import 'package:wecare_newapp/features/notifications/notifications_inbox.dart';

class RelativeHomeScreen extends StatefulWidget {
  const RelativeHomeScreen({super.key});

  @override
  State<RelativeHomeScreen> createState() => _RelativeHomeScreenState();
}

class _RelativeHomeScreenState extends State<RelativeHomeScreen> {
  final _patientId = TextEditingController();
  final _relation = TextEditingController();
  Map<String, dynamic>? _patientData;
  bool _loading = false;
  String? _error;

  @override
  void dispose() {
    _patientId.dispose();
    _relation.dispose();
    super.dispose();
  }

  Future<void> _requestData() async {
    final pid = _patientId.text.trim();
    if (pid.isEmpty) {
      setState(() => _error = 'Enter the patient ID');
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final j = await ApiClient.post('/relative/request-access', body: {
        'patient_id': pid,
        if (_relation.text.trim().isNotEmpty)
          'relation': _relation.text.trim(),
      });
      if (!mounted) return;
      setState(() {
        _patientData =
            (j['patient'] as Map?)?.cast<String, dynamic>() ??
                (j['patient_data'] as Map?)?.cast<String, dynamic>();
        _loading = false;
      });
      if (_patientData == null) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
              content: Text(
                  j['detail']?.toString() ?? 'Request submitted')),
        );
      }
    } on ApiError catch (e) {
      if (mounted) {
        setState(() {
          _error = e.message;
          _loading = false;
        });
      }
    }
  }

  Future<void> _viewData() async {
    final pid = _patientId.text.trim();
    if (pid.isEmpty) {
      setState(() => _error = 'Enter the patient ID');
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final j =
          await ApiClient.get('/relative/patient-data', query: {
        'patient_id': pid,
      });
      if (!mounted) return;
      setState(() {
        _patientData =
            (j['patient'] as Map?)?.cast<String, dynamic>() ??
                j.cast<String, dynamic>();
        _loading = false;
      });
    } on ApiError catch (e) {
      if (mounted) {
        setState(() {
          _error = e.message;
          _loading = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    return RoleHomeFrame(
      title: 'Family',
      notificationButton: true,
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(16),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 520),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('Patient access', style: text.titleMedium),
                      const SizedBox(height: 8),
                      TextField(
                        controller: _patientId,
                        decoration: const InputDecoration(
                          labelText: 'Patient ID *',
                          helperText: 'ID shown on the patient card',
                        ),
                      ),
                      const SizedBox(height: 10),
                      TextField(
                        controller: _relation,
                        decoration: const InputDecoration(
                            labelText: 'Relation (son/daughter/...)'),
                      ),
                      const SizedBox(height: 12),
                      Row(
                        children: [
                          Expanded(
                            child: FilledButton.icon(
                              onPressed:
                                  _loading ? null : _requestData,
                              icon: const Icon(Icons.person_add_alt),
                              label: const Text('Request access'),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: OutlinedButton.icon(
                              onPressed: _loading ? null : _viewData,
                              icon: const Icon(Icons.visibility_outlined),
                              label: const Text('View data'),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
              if (_loading) ...[
                const SizedBox(height: 20),
                const Center(child: CircularProgressIndicator()),
              ],
              if (_error != null) ...[
                const SizedBox(height: 12),
                Text(_error!,
                    style: const TextStyle(color: AppColors.danger)),
              ],
              if (_patientData != null) ...[
                const SizedBox(height: 12),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(_patientData!['name']?.toString() ??
                            'Patient',
                            style: text.titleMedium),
                        const SizedBox(height: 8),
                        for (final k in [
                          'age',
                          'gender',
                          'address',
                          'diagnosis',
                          'status',
                        ])
                          if (_patientData![k] != null)
                            Padding(
                              padding:
                                  const EdgeInsets.symmetric(vertical: 2),
                              child: Row(
                                children: [
                                  SizedBox(
                                    width: 90,
                                    child: Text(
                                      k.toUpperCase(),
                                      style: const TextStyle(
                                        fontSize: 11,
                                        color:
                                            AppColors.textSecondary,
                                      ),
                                    ),
                                  ),
                                  Expanded(
                                    child: Text(
                                      _patientData![k].toString(),
                                      style:
                                          const TextStyle(fontSize: 13),
                                    ),
                                  ),
                                ],
                              ),
                            ),
                      ],
                    ),
                  ),
                ),
              ],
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
