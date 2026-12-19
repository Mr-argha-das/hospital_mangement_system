/// Face enrollment — exactly6 pose captures (Step4 sequence) →
/// POST /nurse/face/enroll. Status + monthly history bhi yahin.
import 'dart:io';

import 'package:flutter/material.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/features/nurse/models/nurse_models.dart';
import 'package:wecare_newapp/features/nurse/services/face_enroll_service.dart';

class FaceEnrollScreen extends StatefulWidget {
  const FaceEnrollScreen({super.key});

  @override
  State<FaceEnrollScreen> createState() => _FaceEnrollScreenState();
}

class _FaceEnrollScreenState extends State<FaceEnrollScreen> {
  final _svc = FaceEnrollService();

  FaceStatus? _status;
  FaceHistory? _history;
  String _month = _defaultMonth();
  bool _loading = true;
  String? _error;

  // capture session
  final _captured = <File>[];
  int _poseIndex = 0; //0..5
  bool _busy = false;

  static String _defaultMonth() {
    final n = DateTime.now();
    return '${n.year}-${n.month.toString().padLeft(2, '0')}';
  }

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
        _svc.status(),
        _svc.history(_month),
      ]);
      if (mounted) {
        setState(() {
          _status = r[0] as FaceStatus;
          _history = r[1] as FaceHistory;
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

  Future<void> _capturePose() async {
    setState(() => _busy = true);
    final f = await _svc.capturePose();
    setState(() => _busy = false);
    if (f == null) return;
    setState(() {
      _captured.add(f);
      _poseIndex++;
    });
    if (_poseIndex >= 6) await _submit();
  }

  Future<void> _submit() async {
    setState(() => _busy = true);
    try {
      final res = await _svc.enroll(_captured);
      if (!mounted) return;
      setState(() => _busy = false);
      final poses = res['poses'];
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
              'Face enrolled (${poses ?? _captured.length} poses) ✓'),
        ),
      );
      _captured.clear();
      _poseIndex = 0;
      await _load();
    } on ApiError catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _poseIndex = 0;
          _captured.clear();
          _error = e.message;
        });
      }
    }
  }

  void _restart() {
    setState(() {
      _captured.clear();
      _poseIndex = 0;
      _error = null;
    });
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    if (_loading) {
      return Scaffold(
        appBar: AppBar(title: const Text('Face attendance')),
        body: const Center(child: CircularProgressIndicator()),
      );
    }
    final enrolled = _status?.enrolled == true;
    final capturing = _poseIndex < 6 && _captured.isNotEmpty ||
        _poseIndex > 0;

    return Scaffold(
      appBar: AppBar(title: const Text('Face attendance')),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            // status
            Card(
              child: ListTile(
                leading: Icon(
                  enrolled ? Icons.face : Icons.face_outlined,
                  color: enrolled
                      ? AppColors.success
                      : AppColors.textSecondary,
                ),
                title: Text(enrolled
                    ? 'Enrolled — ${_status!.poses} poses'
                    : 'Not enrolled yet'),
                subtitle: Text(enrolled
                    ? 'Enrolled: ${_status!.enrolledAt ?? ""}'
                    : '6 photos se enroll karein (face punch-in ke liye)'),
              ),
            ),
            const SizedBox(height: 12),
            if (_poseIndex == 0 && _captured.isEmpty)
              FilledButton.icon(
                onPressed: _busy ? null : _restart,
                icon: const Icon(Icons.face_retouching_natural),
                label: Text(enrolled
                    ? 'Re-enroll (6 new photos)'
                    : 'Start enrollment —6 photos'),
              )
            else ...[
              // capture flow
              Card(
                color: AppColors.primarySoft,
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    children: [
                      Text(
                        'Photo ${_poseIndex + 1} of6',
                        style: text.titleMedium,
                      ),
                      const SizedBox(height: 6),
                      Text(
                        kPoseInstructions[
                            _poseIndex > 5 ? 5 : _poseIndex].hint,
                        textAlign: TextAlign.center,
                      ),
                      const SizedBox(height: 12),
                      // progress dots
                      Row(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: List.generate(
                          6,
                          (i) => Padding(
                            padding:
                                const EdgeInsets.symmetric(horizontal: 3),
                            child: Icon(
                              i < _poseIndex
                                  ? Icons.check_circle
                                  : Icons.circle_outlined,
                              size: 18,
                              color: i < _poseIndex
                                  ? AppColors.success
                                  : AppColors.cardBorder,
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(height: 12),
                      FilledButton.icon(
                        onPressed: _busy ? null : _capturePose,
                        icon: _busy
                            ? const SizedBox(
                                width: 18,
                                height: 18,
                                child: CircularProgressIndicator(
                                    strokeWidth: 2),
                              )
                            : const Icon(Icons.camera_alt_outlined),
                        label: Text(_busy
                            ? 'Processing...'
                            : 'Capture pose ${_poseIndex + 1}'),
                      ),
                      TextButton(
                        onPressed: _busy ? null : _restart,
                        child: const Text('Start over'),
                      ),
                    ],
                  ),
                ),
              ),
            ],
            const SizedBox(height: 16),
            // month history
            Row(
              children: [
                Text('Attendance history', style: text.titleMedium),
                const Spacer(),
                DropdownButton<String>(
                  value: _month,
                  underline: const SizedBox(),
                  items: _last6Months()
                      .map((m) => DropdownMenuItem(
                          value: m, child: Text(m, style: const TextStyle(fontSize: 13))))
                      .toList(),
                  onChanged: (v) {
                    if (v != null) {
                      setState(() => _month = v);
                      _load();
                    }
                  },
                ),
              ],
            ),
            if (_history != null && _history!.records.isNotEmpty)
              Card(
                child: Column(
                  children: [
                    for (final r in _history!.records)
                      ListTile(
                        dense: true,
                        leading: Icon(
                          r.punchInAt != null
                              ? Icons.how_to_reg
                              : Icons.how_to_reg_outlined,
                          color: r.punchInAt != null
                              ? AppColors.success
                              : AppColors.textSecondary,
                          size: 20,
                        ),
                        title: Text(r.date,
                            style: const TextStyle(fontSize: 13)),
                        subtitle: Text(
                          [
                            if (r.punchInAt != null) 'In ${r.punchInAt}',
                            if (r.punchOutAt != null)
                              'Out ${r.punchOutAt}',
                            if (r.method != null) r.method!,
                          ].join(' · '),
                          style: const TextStyle(fontSize: 12),
                        ),
                      ),
                  ],
                ),
              )
            else if (_history != null)
              const Padding(
                padding: EdgeInsets.all(12),
                child: Text('Is month koi attendance record nahi',
                    style: TextStyle(color: AppColors.textSecondary)),
              ),
          ],
        ),
      ),
    );
  }

  List<String> _last6Months() {
    final now = DateTime.now();
    return List.generate(6, (i) {
      final d = DateTime(now.year, now.month - i, 1);
      return '${d.year}-${d.month.toString().padLeft(2, '0')}';
    });
  }
}
