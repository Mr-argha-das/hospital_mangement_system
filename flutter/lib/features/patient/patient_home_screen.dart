/// Patient home (Step5) — profile, documents (CRUD), vitals history,
/// notes, medicines (read), assigned nurses.
import 'package:flutter/material.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/core/bootstrap/role_home.dart';
import 'package:wecare_newapp/features/notifications/notifications_inbox.dart';

class PatientHomeScreen extends StatefulWidget {
  const PatientHomeScreen({super.key});

  @override
  State<PatientHomeScreen> createState() => _PatientHomeScreenState();
}

class _PatientHomeScreenState extends State<PatientHomeScreen> {
  Map<String, dynamic>? _profile;
  List<Map<String, dynamic>> _docs = const [];
  List<Map<String, dynamic>> _vitals = const [];
  List<Map<String, dynamic>> _nurses = const [];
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
        ApiClient.get('/patient/profile/view'),
        ApiClient.get('/patient/me/documents'),
        ApiClient.get('/patient/vitals/history'),
        ApiClient.get('/patient/nurses/list'),
      ]);
      if (!mounted) return;
      setState(() {
        _profile = (r[0]['profile'] as Map?)?.cast<String, dynamic>() ??
            r[0].cast<String, dynamic>();
        _docs = _asList(r[1], 'documents');
        _vitals = _asList(r[2], 'vitals');
        _nurses = _asList(r[3], 'nurses');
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

  static List<Map<String, dynamic>> _asList(Map<String, dynamic> j, String key) =>
      ((j[key] as List?) ?? (j['items'] as List?) ?? const [])
          .map((e) => (e as Map).cast<String, dynamic>())
          .toList();

  Future<void> _addDocument() async {
    final title = TextEditingController();
    final url = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Add document'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(
                controller: title,
                decoration: const InputDecoration(labelText: 'Title *')),
            TextField(
                controller: url,
                decoration:
                    const InputDecoration(labelText: 'File URL *')),
          ],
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
    if (ok != true || title.text.trim().isEmpty || url.text.trim().isEmpty) {
      return;
    }
    try {
      await ApiClient.post('/patient/me/documents', body: {
        'title': title.text.trim(),
        'file_url': url.text.trim(),
      });
      await _load();
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  Future<void> _deleteDocument(Map<String, dynamic> d) async {
    final id = d['doc_id'] ?? d['id'];
    if (id == null) return;
    try {
      await ApiClient.del('/patient/me/documents/$id');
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
        title: 'Patient',
        child: Center(child: CircularProgressIndicator()),
      );
    }
    return RoleHomeFrame(
      title: 'Patient',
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
              leading: const Icon(Icons.person_outline),
              title: Text(_profile?['name']?.toString() ?? 'My profile'),
              subtitle: Text([
                if (_profile?['age'] != null)
                  'Age ${_profile!['age']}',
                if (_profile?['gender'] != null)
                  _profile!['gender'].toString(),
                if (_profile?['diagnosis'] != null)
                  _profile!['diagnosis'].toString(),
              ].join(' · ')),
            ),
          ),
          const SizedBox(height: 12),
          Text('My documents', style: text.titleMedium),
          const SizedBox(height: 6),
          Card(
            child: Column(
              children: [
                if (_docs.isEmpty)
                  const ListTile(
                    leading: Icon(Icons.folder_open_outlined),
                    title: Text('Koi document nahi'),
                  ),
                for (final d in _docs)
                  ListTile(
                    leading: const Icon(Icons.description_outlined),
                    title: Text(d['title']?.toString() ?? 'Document'),
                    subtitle: Text(d['uploaded_at']?.toString() ?? ''),
                    trailing: IconButton(
                      icon: const Icon(Icons.delete_outline,
                          color: AppColors.danger),
                      onPressed: () => _deleteDocument(d),
                    ),
                  ),
                ListTile(
                  leading: const Icon(Icons.add_circle_outline,
                      color: AppColors.primary),
                  title: const Text('Add document'),
                  onTap: _addDocument,
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          Text('Recent vitals', style: text.titleMedium),
          const SizedBox(height: 6),
          Card(
            child: _vitals.isEmpty
                ? const ListTile(title: Text('Koi vitals record nahi'))
                : Column(
                    children: [
                      for (final v in _vitals.take(8))
                        ListTile(
                          dense: true,
                          leading: const Icon(Icons.favorite_outline,
                              size: 20, color: AppColors.danger),
                          title: Text(
                            [
                              if (v['bp'] != null) 'BP ${v['bp']}',
                              if (v['pulse'] != null)
                                'Pulse ${v['pulse']}',
                              if (v['spo2'] != null)
                                'SpO2 ${v['spo2']}%',
                            ].join(' · '),
                            style: const TextStyle(fontSize: 13),
                          ),
                          subtitle: Text(
                              v['recorded_at']?.toString() ?? '',
                              style: const TextStyle(fontSize: 11)),
                        ),
                    ],
                  ),
          ),
          const SizedBox(height: 12),
          Text('Assigned nurses', style: text.titleMedium),
          const SizedBox(height: 6),
          Card(
            child: _nurses.isEmpty
                ? const ListTile(title: Text('Koi nurse assign nahi'))
                : Column(
                    children: [
                      for (final n in _nurses)
                        ListTile(
                          leading: const CircleAvatar(
                            child: Icon(Icons.person, size: 18),
                          ),
                          title: Text(n['name']?.toString() ?? 'Nurse'),
                          subtitle:
                              Text(n['nurse_type']?.toString() ?? ''),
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
