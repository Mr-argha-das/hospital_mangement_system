/// Patients list (assigned only) + tap → detail.
import 'package:flutter/material.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/features/nurse/models/nurse_models.dart';
import 'package:wecare_newapp/features/nurse/services/nurse_service.dart';
import 'package:wecare_newapp/features/nurse/screens/patient_detail_screen.dart';

class PatientsScreen extends StatefulWidget {
  const PatientsScreen({super.key});

  @override
  State<PatientsScreen> createState() => _PatientsScreenState();
}

class _PatientsScreenState extends State<PatientsScreen> {
  final _svc = NurseService();
  List<PatientBrief> _items = const [];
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
      final list = await _svc.patients();
      if (mounted) {
        setState(() {
          _items = list;
          _loading = false;
        });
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

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('My patients')),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(_error!),
                      const SizedBox(height: 8),
                      OutlinedButton(
                          onPressed: _load, child: const Text('Retry')),
                    ],
                  ),
                )
              : _items.isEmpty
                  ? const Center(
                      child: Text('No assigned patients yet (they appear after '
                          'duty check-in)'),
                    )
                  : RefreshIndicator(
                      onRefresh: _load,
                      child: ListView.separated(
                        itemCount: _items.length,
                        separatorBuilder: (_, __) =>
                            const Divider(height: 1),
                        itemBuilder: (c, i) {
                          final p = _items[i];
                          return ListTile(
                            leading: CircleAvatar(
                              backgroundColor: AppColors.primaryLight,
                              child: Text(
                                (p.name?.isNotEmpty == true
                                        ? p.name![0]
                                        : '?')
                                    .toUpperCase(),
                                style: const TextStyle(
                                    color: AppColors.primary),
                              ),
                            ),
                            title: Text(p.name ?? 'Patient'),
                            subtitle: Text([
                              if (p.age != null) 'Age ${p.age!.round()}',
                              if (p.gender != null) p.gender!,
                              if (p.diagnosis != null) p.diagnosis!,
                            ].join(' · ')),
                            trailing: const Icon(Icons.chevron_right),
                            onTap: () => Navigator.of(context).push(
                              MaterialPageRoute<void>(
                                builder: (_) => PatientDetailScreen(
                                    patientId: p.patientId,
                                    title: p.name ?? 'Patient'),
                              ),
                            ),
                          );
                        },
                      ),
                    ),
    );
  }
}
