/// Doctor home (Step5) — my patients, prescribe, visit start/complete,
/// visit history, profile.
import 'package:flutter/material.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/core/bootstrap/role_home.dart';
import 'package:wecare_newapp/features/notifications/notifications_inbox.dart';

class DoctorHomeScreen extends StatefulWidget {
  const DoctorHomeScreen({super.key});

  @override
  State<DoctorHomeScreen> createState() => _DoctorHomeScreenState();
}

class _DoctorHomeScreenState extends State<DoctorHomeScreen> {
  List<Map<String, dynamic>> _patients = const [];
  List<Map<String, dynamic>> _visits = const [];
  Map<String, dynamic>? _profile;
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final r = await Future.wait([
        ApiClient.get('/doctor/my-patients'),
        ApiClient.get('/doctor/visit/history'),
        ApiClient.get('/doctor/profile/me'),
      ]);
      if (!mounted) return;
      setState(() {
        _patients = ((r[0]['patients'] as List?) ?? const [])
            .map((e) => (e as Map).cast<String, dynamic>())
            .toList();
        _visits = ((r[1]['visits'] as List?) ?? const [])
            .map((e) => (e as Map).cast<String, dynamic>())
            .toList();
        _profile = (r[2]['profile'] as Map?)?.cast<String, dynamic>() ??
            r[2].cast<String, dynamic>();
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

  Future<void> _prescribe() async {
    final chosen = await _choosePatient();
    if (chosen == null) return;
    await _prescribeFor(chosen);
  }

  Future<Map<String, dynamic>?> _choosePatient() async {
    if (_patients.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Koi assigned patient nahi')),
      );
      return null;
    }
    return showDialog<Map<String, dynamic>>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Select patient'),
        content: SizedBox(
          width: 360,
          child: ListView(
            shrinkWrap: true,
            children: [
              for (final p in _patients)
                ListTile(
                  dense: true,
                  title: Text(p['name']?.toString() ?? 'Patient'),
                  onTap: () => Navigator.pop(c, p),
                ),
            ],
          ),
        ),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(c),
              child: const Text('Cancel')),
        ],
      ),
    );
  }

  Future<void> _prescribeFor(Map<String, dynamic> patient) async {
    final pid = patient['patient_id']?.toString() ?? '';
    final meds = TextEditingController();
    final instructions = TextEditingController();
    final followUp = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text('Prescribe — ${patient['name'] ?? 'patient'}'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: meds,
                maxLines: 3,
                decoration: const InputDecoration(
                    labelText: 'Medicines * (one per line)'),
              ),
              TextField(
                controller: instructions,
                decoration:
                    const InputDecoration(labelText: 'Instructions'),
              ),
              TextField(
                controller: followUp,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(
                    labelText: 'Follow-up (days)'),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(c, false),
              child: const Text('Cancel')),
          FilledButton(
              onPressed: () => Navigator.pop(c, true),
              child: const Text('Prescribe')),
        ],
      ),
    );
    if (ok != true || meds.text.trim().isEmpty) return;
    try {
      await ApiClient.post('/doctor/prescribe', body: {
        'patient_id': pid,
        'medicines': meds.text.trim(),
        if (instructions.text.trim().isNotEmpty)
          'instructions': instructions.text.trim(),
        if (followUp.text.trim().isNotEmpty)
          'follow_up_days': int.tryParse(followUp.text.trim()),
      });
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Prescription saved')));
      }
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  Future<void> _startVisit() async {
    final p = await _choosePatient();
    if (p == null) return;
    try {
      await ApiClient.post('/doctor/visit/start', body: {
        'patient_id': p['patient_id'],
      });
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
        title: 'Doctor',
        child: Center(child: CircularProgressIndicator()),
      );
    }
    return RoleHomeFrame(
      title: 'Doctor',
      onRefresh: _load,
      notificationButton: true,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (_error != null)
            Card(
              child: ListTile(
                leading: const Icon(Icons.error_outline,
                    color: AppColors.danger),
                title: Text(_error!),
                trailing:
                    TextButton(onPressed: _load, child: const Text('Retry')),
              ),
            ),
          Card(
            child: ListTile(
              leading: const Icon(Icons.badge_outlined),
              title: Text(_profile?['name']?.toString() ?? 'Doctor'),
              subtitle: Text(_profile?['specialization']?.toString() ??
                  'My profile'),
            ),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: FilledButton.icon(
                  onPressed: _prescribe,
                  icon: const Icon(Icons.medication_outlined),
                  label: const Text('Prescribe'),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: _startVisit,
                  icon: const Icon(Icons.start_outlined),
                  label: const Text('Start visit'),
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
          Text('My patients (${_patients.length})',
              style: text.titleMedium),
          const SizedBox(height: 6),
          Card(
            child: _patients.isEmpty
                ? const ListTile(title: Text('Koi patient assign nahi'))
                : Column(
                    children: [
                      for (final p in _patients)
                        ListTile(
                          leading: const CircleAvatar(
                              child: Icon(Icons.person, size: 18)),
                          title: Text(p['name']?.toString() ?? 'Patient'),
                          subtitle: Text([
                            if (p['age'] != null) 'Age ${p['age']}',
                            if (p['diagnosis'] != null)
                              p['diagnosis'].toString(),
                          ].join(' · ')),
                        ),
                    ],
                  ),
          ),
          const SizedBox(height: 12),
          Text('Visit history', style: text.titleMedium),
          const SizedBox(height: 6),
          Card(
            child: _visits.isEmpty
                ? const ListTile(title: Text('Koi visit nahi'))
                : Column(
                    children: [
                      for (final v in _visits.take(10))
                        ListTile(
                          dense: true,
                          leading: Icon(
                            v['status'] == 'COMPLETED'
                                ? Icons.check_circle_outline
                                : Icons.timelapse,
                            size: 20,
                            color: v['status'] == 'COMPLETED'
                                ? AppColors.success
                                : AppColors.warning,
                          ),
                          title: Text(
                              v['patient_name']?.toString() ??
                                  v['patient_id']?.toString() ??
                                  'Visit',
                              style: const TextStyle(fontSize: 13)),
                          subtitle: Text(
                            [
                              v['status']?.toString() ?? '',
                              if (v['date'] != null)
                                v['date'].toString(),
                            ].join(' · '),
                            style: const TextStyle(fontSize: 11),
                          ),
                        ),
                    ],
                  ),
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
    );
  }
}
