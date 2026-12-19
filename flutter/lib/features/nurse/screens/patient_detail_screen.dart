/// Patient detail — profile, vitals, notes, medicines (nurse actions).
import 'package:flutter/material.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/features/nurse/models/nurse_models.dart';
import 'package:wecare_newapp/features/nurse/services/nurse_service.dart';

class PatientDetailScreen extends StatefulWidget {
  const PatientDetailScreen({
    super.key,
    required this.patientId,
    required this.title,
  });

  final String patientId;
  final String title;

  @override
  State<PatientDetailScreen> createState() => _PatientDetailScreenState();
}

class _PatientDetailScreenState extends State<PatientDetailScreen>
    with SingleTickerProviderStateMixin {
  final _svc = NurseService();
  late final TabController _tabs;

  PatientProfileOut? _profile;
  List<VitalRecord> _vitals = const [];
  List<NoteRecord> _notes = const [];
  List<MedRecord> _meds = const [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _tabs = TabController(length: 4, vsync: this);
    _load();
  }

  @override
  void dispose() {
    _tabs.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final r = await Future.wait([
        _svc.patientDetail(widget.patientId),
        _svc.vitals(widget.patientId),
        _svc.notes(widget.patientId),
        _svc.medications(widget.patientId),
      ]);
      if (!mounted) return;
      setState(() {
        _profile = r[0] as PatientProfileOut;
        _vitals = r[1] as List<VitalRecord>;
        _notes = r[2] as List<NoteRecord>;
        _meds = r[3] as List<MedRecord>;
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

  // ------------------------------------------------------------ add forms
  Future<void> _addVitals() async {
    final bp = TextEditingController();
    final pulse = TextEditingController();
    final temp = TextEditingController();
    final spo2 = TextEditingController();
    final rbs = TextEditingController();
    final other = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Add vitals'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                  controller: bp,
                  decoration: const InputDecoration(
                      labelText: 'BP (e.g.120/80)')),
              TextField(
                  controller: pulse,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(labelText: 'Pulse')),
              TextField(
                  controller: temp,
                  keyboardType: TextInputType.number,
                  decoration:
                      const InputDecoration(labelText: 'Temperature')),
              TextField(
                  controller: spo2,
                  keyboardType: TextInputType.number,
                  decoration:
                      const InputDecoration(labelText: 'SpO2 (%)')),
              TextField(
                  controller: rbs,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(labelText: 'RBS')),
              TextField(
                  controller: other,
                  decoration:
                      const InputDecoration(labelText: 'Other notes')),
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
    try {
      await _svc.addVitals(widget.patientId, {
        if (bp.text.trim().isNotEmpty) 'bp': bp.text.trim(),
        if (pulse.text.isNotEmpty) 'pulse': double.parse(pulse.text),
        if (temp.text.isNotEmpty)
          'temperature': double.parse(temp.text),
        if (spo2.text.isNotEmpty) 'spo2': double.parse(spo2.text),
        if (rbs.text.isNotEmpty) 'rbs': double.parse(rbs.text),
        if (other.text.trim().isNotEmpty)
          'other': other.text.trim(),
      });
      await _load();
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Invalid number in vitals')));
      }
    }
  }

  Future<void> _addNote() async {
    final ctrl = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Add note'),
        content: TextField(
            controller: ctrl,
            maxLines: 4,
            decoration:
                const InputDecoration(hintText: 'Observation likhein...')),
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
    if (ok != true || ctrl.text.trim().isEmpty) return;
    try {
      await _svc.addNote(widget.patientId, ctrl.text.trim());
      await _load();
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  Future<void> _addMed() async {
    final name = TextEditingController();
    final dosage = TextEditingController();
    final freq = TextEditingController();
    final notes = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Add medicine'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                  controller: name,
                  decoration:
                      const InputDecoration(labelText: 'Medicine *')),
              TextField(
                  controller: dosage,
                  decoration: const InputDecoration(labelText: 'Dosage')),
              TextField(
                  controller: freq,
                  decoration:
                      const InputDecoration(labelText: 'Frequency')),
              TextField(
                  controller: notes,
                  decoration:
                      const InputDecoration(labelText: 'Instructions')),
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
    if (ok != true || name.text.trim().isEmpty) return;
    try {
      await _svc.addMedication(widget.patientId, {
        'medicine_name': name.text.trim(),
        if (dosage.text.trim().isNotEmpty) 'dosage': dosage.text.trim(),
        if (freq.text.trim().isNotEmpty)
          'frequency': freq.text.trim(),
        if (notes.text.trim().isNotEmpty) 'notes': notes.text.trim(),
      });
      await _load();
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  // ------------------------------------------------------------ build
  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return Scaffold(
        appBar: AppBar(title: Text(widget.title)),
        body: const Center(child: CircularProgressIndicator()),
      );
    }
    if (_error != null) {
      return Scaffold(
        appBar: AppBar(title: Text(widget.title)),
        body: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(_error!),
              const SizedBox(height: 8),
              OutlinedButton(
                  onPressed: _load, child: const Text('Retry')),
            ],
          ),
        ),
      );
    }
    final p = _profile;
    return Scaffold(
      appBar: AppBar(
        title: Text(widget.title),
        bottom: TabBar(
          controller: _tabs,
          isScrollable: true,
          tabs: const [
            Tab(text: 'Profile'),
            Tab(text: 'Vitals'),
            Tab(text: 'Notes'),
            Tab(text: 'Medicines'),
          ],
        ),
      ),
      floatingActionButton: Builder(
        builder: (ctx) => FloatingActionButton.extended(
          onPressed: () {
            switch (_tabs.index) {
              case 1:
                _addVitals();
              case 2:
                _addNote();
              case 3:
                _addMed();
              default:
                ScaffoldMessenger.of(ctx).showSnackBar(
                  const SnackBar(
                      content: Text('Profile tab par action nahi hai')),
                );
            }
          },
          icon: const Icon(Icons.add),
          label: const Text('Add'),
        ),
      ),
      body: TabBarView(
        controller: _tabs,
        children: [
          // profile
          ListView(
            padding: const EdgeInsets.all(16),
            children: [
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(p?.name ?? widget.title,
                          style: Theme.of(context).textTheme.titleLarge),
                      const SizedBox(height: 8),
                      _kv('Age',
                          p?.age != null ? '${p!.age!.round()}' : '—'),
                      _kv('Gender', p?.gender ?? '—'),
                      _kv('Address', p?.address ?? '—'),
                      _kv('Diagnosis', p?.diagnosis ?? '—'),
                      _kv('Patient ID', p?.patientId ?? '—'),
                    ],
                  ),
                ),
              ),
            ],
          ),
          // vitals
          _list(
            items: _vitals,
            empty: 'Koi vitals record nahi',
            title: (v) =>
                'BP ${v.bp ?? "—"} · Pulse ${v.pulse?.round() ?? "—"}',
            subtitle: (v) => [
              if (v.temperature != null) 'Temp ${v.temperature}',
              if (v.spo2 != null) 'SpO2 ${v.spo2}%',
              if (v.rbs != null) 'RBS ${v.rbs}',
              if (v.other != null) v.other!,
              if (v.recordedAt != null) v.recordedAt,
            ].join(' · '),
          ),
          // notes
          _list(
            items: _notes,
            empty: 'Koi note nahi',
            title: (n) => n.content ?? '',
            subtitle: (n) => n.recordedAt ?? '',
          ),
          // meds
          _list(
            items: _meds,
            empty: 'Koi medicine add nahi',
            title: (m) => m.medicineName ?? 'Medicine',
            subtitle: (m) => [
              if (m.dosage != null) m.dosage,
              if (m.frequency != null) m.frequency,
              if (m.notes != null) m.notes,
            ].join(' · '),
          ),
        ],
      ),
    );
  }

  Widget _kv(String k, String v) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 3),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(
                width: 90,
                child: Text(k,
                    style: const TextStyle(
                        color: AppColors.textSecondary, fontSize: 13))),
            Expanded(child: Text(v, style: const TextStyle(fontSize: 14))),
          ],
        ),
      );

  Widget _list<T>({
    required List<T> items,
    required String empty,
    required String Function(T) title,
    required String Function(T) subtitle,
  }) {
    if (items.isEmpty) {
      return Center(
          child: Text(empty,
              style: const TextStyle(color: AppColors.textSecondary)));
    }
    return ListView.separated(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 80),
      itemCount: items.length,
      separatorBuilder: (_, __) => const Divider(height: 1),
      itemBuilder: (c, i) => ListTile(
        title: Text(title(items[i]),
            maxLines: 2, overflow: TextOverflow.ellipsis),
        subtitle: Text(subtitle(items[i]),
            style: const TextStyle(fontSize: 12),
            maxLines: 2,
            overflow: TextOverflow.ellipsis),
      ),
    );
  }
}
