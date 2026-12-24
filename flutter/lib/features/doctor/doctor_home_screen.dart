/// Doctor home (Step5) — my patients, prescribe (medicine master search),
/// visit start/complete + per-patient history, profile edit.
import 'package:flutter/material.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/core/bootstrap/role_home.dart';
import 'package:wecare_newapp/features/notifications/notifications_inbox.dart';
import 'package:wecare_newapp/utils/datetime_fmt.dart';

class DoctorHomeScreen extends StatefulWidget {
  const DoctorHomeScreen({super.key});

  @override
  State<DoctorHomeScreen> createState() => _DoctorHomeScreenState();
}

class _DoctorHomeScreenState extends State<DoctorHomeScreen> {
  List<Map<String, dynamic>> _patients = const [];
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
        ApiClient.get('/doctor/profile/me'),
      ]);
      if (!mounted) return;
      setState(() {
        _patients = ((r[0]['patients'] as List?) ?? const [])
            .map((e) => (e as Map).cast<String, dynamic>())
            .toList();
        _profile = r[1].cast<String, dynamic>();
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

  // ------------------------------------------------------------ profile
  Future<void> _editProfile() async {
    final spec = TextEditingController(text: _profile?['specialization']?.toString() ?? '');
    final qual = TextEditingController(text: _profile?['qualification']?.toString() ?? '');
    final exp = TextEditingController(text: _profile?['experience']?.toString() ?? '');
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Edit profile'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                  controller: spec,
                  decoration:
                      const InputDecoration(labelText: 'Specialization')),
              TextField(
                  controller: qual,
                  decoration:
                      const InputDecoration(labelText: 'Qualification')),
              TextField(
                  controller: exp,
                  decoration: const InputDecoration(
                      labelText: 'Experience (years)')),
            ],
          ),
        ),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(c, false),
              child: const Text('Cancel')),
          FilledButton(
              onPressed: () => Navigator.pop(c, true),
              child: const Text('Save')),
        ],
      ),
    );
    if (ok != true) return;
    final body = <String, dynamic>{
      if (spec.text.trim().isNotEmpty) 'specialization': spec.text.trim(),
      if (qual.text.trim().isNotEmpty) 'qualification': qual.text.trim(),
      if (exp.text.trim().isNotEmpty) 'experience': exp.text.trim(),
    };
    if (body.isEmpty) return;
    try {
      await ApiClient.put('/doctor/profile/update', body: body);
      await _load();
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  // ------------------------------------------------------------ patients
  Future<Map<String, dynamic>?> _choosePatient() async {
    if (_patients.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('No assigned patients yet')),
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
                  subtitle: Text(p['patient_id']?.toString() ?? ''),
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

  Future<void> _patientSheet(Map<String, dynamic> patient) async {
    final pid = patient['patient_id']?.toString() ?? '';
    final name = patient['name']?.toString() ?? 'Patient';
    await showModalBottomSheet<void>(
      context: context,
      builder: (c) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.medication_outlined),
              title: Text('Prescribe — $name'),
              onTap: () {
                Navigator.pop(c);
                _prescribeFor(patient);
              },
            ),
            ListTile(
              leading: const Icon(Icons.play_arrow_outlined),
              title: Text('Start visit — $name'),
              onTap: () {
                Navigator.pop(c);
                _startVisit(pid);
              },
            ),
            ListTile(
              leading: const Icon(Icons.history_outlined),
              title: Text('Visit history — $name'),
              onTap: () {
                Navigator.pop(c);
                _visitHistory(patient);
              },
            ),
          ],
        ),
      ),
    );
  }

  // ------------------------------------------------------------ prescribe
  Future<void> _prescribeFor(Map<String, dynamic> patient) async {
    final pid = patient['patient_id']?.toString() ?? '';
    final medSearch = TextEditingController();
    String? medId;
    String? medName;
    List<Map<String, dynamic>> suggestions = const [];
    final dosage = TextEditingController();
    final frequency = TextEditingController();
    final notes = TextEditingController();

    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, setS) => AlertDialog(
          title: Text('Prescribe — ${patient['name'] ?? 'patient'}'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextField(
                  controller: medSearch,
                  decoration: const InputDecoration(
                    labelText: 'Medicine * (search master or type name)',
                    suffixIcon: Icon(Icons.search),
                  ),
                  onChanged: (v) async {
                    medId = null;
                    medName = v.trim().isEmpty ? null : v.trim();
                    if (v.trim().length < 2) {
                      setS(() => suggestions = const []);
                      return;
                    }
                    try {
                      final j = await ApiClient.get('/md',
                          query: {'q': v.trim()});
                      if (!mounted) return;
                      setS(() {
                        suggestions = ((j['medicines'] as List?) ??
                                const [])
                            .map((e) =>
                                (e as Map).cast<String, dynamic>())
                            .toList();
                      });
                    } on ApiError catch (_) {
                      // search optional — free text still works
                    }
                  },
                ),
                if (suggestions.isNotEmpty)
                  Container(
                    constraints: const BoxConstraints(maxHeight: 140),
                    child: ListView(
                      shrinkWrap: true,
                      children: [
                        for (final m in suggestions.take(6))
                          ListTile(
                            dense: true,
                            title: Text(m['name']?.toString() ?? ''),
                            subtitle: Text([
                              if (m['generic_name'] != null)
                                m['generic_name'].toString(),
                              if (m['strength'] != null)
                                m['strength'].toString(),
                              if (m['form'] != null) m['form'].toString(),
                            ].join(' · ')),
                            onTap: () {
                              setS(() {
                                medId = m['id']?.toString();
                                medName = m['name']?.toString();
                                medSearch.text = medName ?? '';
                                suggestions = const [];
                              });
                            },
                          ),
                      ],
                    ),
                  ),
                TextField(
                  controller: dosage,
                  decoration:
                      const InputDecoration(labelText: 'Dosage'),
                ),
                TextField(
                  controller: frequency,
                  decoration:
                      const InputDecoration(labelText: 'Frequency'),
                ),
                TextField(
                  controller: notes,
                  maxLines: 2,
                  decoration: const InputDecoration(
                      labelText: 'Instructions'),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
                onPressed: () => Navigator.pop(c, false),
                child: const Text('Cancel')),
            FilledButton(
              onPressed: (medId == null &&
                      (medName == null || medName!.isEmpty))
                  ? null
                  : () => Navigator.pop(c, true),
              child: const Text('Prescribe'),
            ),
          ],
        ),
      ),
    );
    if (ok != true) return;
    try {
      await ApiClient.post('/doctor/prescribe', body: {
        'patient_id': pid,
        'medications': [
          {
            if (medId != null) 'medicine_id': medId,
            if (medName != null && medName!.isNotEmpty)
              'medicine_name': medName,
            if (dosage.text.trim().isNotEmpty)
              'dosage': dosage.text.trim(),
            if (frequency.text.trim().isNotEmpty)
              'frequency': frequency.text.trim(),
            if (notes.text.trim().isNotEmpty)
              'notes': notes.text.trim(),
          },
        ],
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

  // ------------------------------------------------------------ visits
  Future<void> _startVisit(String pid) async {
    try {
      await ApiClient.post('/doctor/visit/start', body: {
        'patient_id': pid,
      });
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Visit started')));
      }
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  Future<void> _visitHistory(Map<String, dynamic> patient) async {
    final pid = patient['patient_id']?.toString() ?? '';
    List<Map<String, dynamic>> visits;
    try {
      final j = await ApiClient.get('/doctor/visit/history/$pid');
      visits = ((j['visits'] as List?) ?? const [])
          .map((e) => (e as Map).cast<String, dynamic>())
          .toList();
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
      return;
    }
    if (!mounted) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (c) => SafeArea(
        child: ConstrainedBox(
          constraints: BoxConstraints(
            maxHeight: MediaQuery.of(c).size.height * 0.7,
          ),
          child: ListView(
            shrinkWrap: true,
            children: [
              Padding(
                padding: const EdgeInsets.all(16),
                child: Text(
                  'Visits — ${patient['name'] ?? 'patient'}',
                  style: Theme.of(c).textTheme.titleMedium,
                ),
              ),
              if (visits.isEmpty)
                const ListTile(
                    title: Text('No visits yet')),
              for (final v in visits)
                ListTile(
                  leading: Icon(
                    v['status'] == 'COMPLETED'
                        ? Icons.check_circle_outline
                        : Icons.timelapse,
                    color: v['status'] == 'COMPLETED'
                        ? AppColors.success
                        : AppColors.warning,
                  ),
                  title: Text(
                    [
                      v['status']?.toString() ?? '',
                      if (v['started_at'] != null)
                        'started ${shortDateTime(v['started_at'].toString())}',
                    ].join(' · '),
                    style: const TextStyle(fontSize: 13),
                  ),
                  subtitle: Text(
                    [
                      if (v['completed_at'] != null)
                        'completed ${shortDateTime(v['completed_at'].toString())}',
                      if (v['notes'] != null &&
                          v['notes'].toString().isNotEmpty)
                        v['notes'].toString(),
                    ].join('\n'),
                    style: const TextStyle(fontSize: 12),
                  ),
                  trailing: v['status'] == 'ACTIVE'
                      ? FilledButton.tonal(
                          onPressed: () async {
                            try {
                              await ApiClient.post(
                                  '/doctor/visit/complete',
                                  body: {
                                    'visit_id': v['id'],
                                  });
                              Navigator.pop(c);
                              ScaffoldMessenger.of(context).showSnackBar(
                                  const SnackBar(
                                      content:
                                          Text('Visit completed')));
                            } on ApiError catch (e) {
                              if (mounted) {
                                ScaffoldMessenger.of(context)
                                    .showSnackBar(SnackBar(
                                        content: Text(e.message)));
                              }
                            }
                          },
                          child: const Text('Complete'),
                        )
                      : null,
                ),
            ],
          ),
        ),
      ),
    );
  }

  // ------------------------------------------------------------ build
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
              subtitle: Text([
                if (_profile?['specialization'] != null)
                  _profile!['specialization'].toString(),
                if (_profile?['qualification'] != null)
                  _profile!['qualification'].toString(),
                'Hospital: ${_profile?['hospital']?.toString() ?? 'Unassigned'}',
              ].join(' · ')),
              trailing: IconButton(
                icon: const Icon(Icons.edit_outlined),
                tooltip: 'Edit profile',
                onPressed: _editProfile,
              ),
            ),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: FilledButton.icon(
                  onPressed: () async {
                    final p = await _choosePatient();
                    if (p != null) await _prescribeFor(p);
                  },
                  icon: const Icon(Icons.medication_outlined),
                  label: const Text('Prescribe'),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: () async {
                    final p = await _choosePatient();
                    if (p != null) {
                      await _startVisit(
                          p['patient_id']?.toString() ?? '');
                    }
                  },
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
                ? const ListTile(title: Text('No patients assigned yet'))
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
                          trailing:
                              const Icon(Icons.chevron_right),
                          onTap: () => _patientSheet(p),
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
