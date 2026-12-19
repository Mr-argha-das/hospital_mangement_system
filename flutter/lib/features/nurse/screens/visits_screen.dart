/// Visits — start (patient select) / complete / list (spec).
import 'package:flutter/material.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/features/nurse/models/nurse_models.dart';
import 'package:wecare_newapp/features/nurse/services/nurse_service.dart';
import 'package:wecare_newapp/utils/datetime_fmt.dart';

class VisitsScreen extends StatefulWidget {
  const VisitsScreen({super.key});

  @override
  State<VisitsScreen> createState() => _VisitsScreenState();
}

class _VisitsScreenState extends State<VisitsScreen> {
  final _svc = NurseService();
  List<NurseVisit> _items = const [];
  List<PatientBrief> _patients = const [];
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
      final r = await Future.wait([_svc.visits(), _svc.patients()]);
      if (mounted) {
        setState(() {
          _items = r[0] as List<NurseVisit>;
          _patients = r[1] as List<PatientBrief>;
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

  Future<void> _startVisit() async {
    if (_patients.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
            content: Text('Check in for duty first (assigned patients '
                'appear there)')),
      );
      return;
    }
    PatientBrief? sel;
    final note = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, setS) => AlertDialog(
          title: const Text('Start visit'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              DropdownButtonFormField<PatientBrief>(
                value: sel,
                items: _patients
                    .map((p) => DropdownMenuItem(
                        value: p, child: Text(p.name ?? p.patientId)))
                    .toList(),
                onChanged: (v) => setS(() => sel = v),
                decoration: const InputDecoration(labelText: 'Patient'),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: note,
                decoration:
                    const InputDecoration(labelText: 'Note (optional)'),
              ),
            ],
          ),
          actions: [
            TextButton(
                onPressed: () => Navigator.pop(c, false),
                child: const Text('Cancel')),
            FilledButton(
              onPressed: sel == null ? null : () => Navigator.pop(c, true),
              child: const Text('Start'),
            ),
          ],
        ),
      ),
    );
    if (ok != true || sel == null) return;
    try {
      await _svc.startVisit(
          patientId: sel!.patientId,
          note: note.text.trim().isEmpty ? null : note.text.trim());
      await _load();
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  Future<void> _complete(NurseVisit v) async {
    try {
      await _svc.completeVisit(v.id);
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
    return Scaffold(
      appBar: AppBar(title: const Text('Visits')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _startVisit,
        icon: const Icon(Icons.play_arrow),
        label: const Text('Start visit'),
      ),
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
              : RefreshIndicator(
                  onRefresh: _load,
                  child: _items.isEmpty
                      ? ListView(
                          children: const [
                            SizedBox(height: 200),
                            Center(
                              child: Text('No visits yet — start one from the '
                                  'button above'),
                            ),
                          ],
                        )
                      : ListView.separated(
                          padding: const EdgeInsets.only(bottom: 80),
                          itemCount: _items.length,
                          separatorBuilder: (_, __) =>
                              const Divider(height: 1),
                          itemBuilder: (c, i) {
                            final v = _items[i];
                            final active = v.status == 'ACTIVE';
                            return ListTile(
                              leading: Icon(
                                active
                                    ? Icons.timelapse
                                    : Icons.check_circle_outline,
                                color: active
                                    ? AppColors.warning
                                    : AppColors.success,
                              ),
                              title: Text(v.patientName ?? v.patientId),
                              subtitle: Text([
                                v.status,
                                if (v.startedAt != null)
                                  'started ${shortDateTime(v.startedAt)}',
                                if (v.completedAt != null)
                                  'done ${shortDateTime(v.completedAt)}',
                                if (v.note != null && v.note!.isNotEmpty)
                                  v.note!,
                              ].join(' · ')),
                              trailing: active
                                  ? FilledButton.tonal(
                                      onPressed: () => _complete(v),
                                      child: const Text('Complete'),
                                    )
                                  : null,
                            );
                          },
                        ),
                ),
    );
  }
}
