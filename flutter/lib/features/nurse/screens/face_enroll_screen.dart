/// Face enrollment — exactly6 pose captures (Step4 sequence) →
/// POST /nurse/face/enroll. Status + monthly history bhi yahin.
import 'dart:io';

import 'package:flutter/material.dart';

import 'package:geolocator/geolocator.dart';

import 'package:wecare_newapp/config/feature_flags.dart';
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
    try {
      final f = await _svc.capturePose();
      if (!mounted) return;
      setState(() => _busy = false);
      if (f == null) return;
      setState(() {
        _captured.add(f);
        _poseIndex++;
      });
      if (_poseIndex >= 6) await _submit();
    } catch (_) {
      if (!mounted) return;
      setState(() => _busy = false);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Could not open the camera. Check camera permission and try again.')),
      );
    }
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
    } catch (_) {
      if (mounted) {
        setState(() {
          _busy = false;
          _poseIndex = 0;
          _captured.clear();
          _error = 'Enrollment failed. Please try again.';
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

  // ------------------------------------------------------------ face punch
  Future<void> _facePunch(String action) async {
    setState(() => _busy = true);
    try {
      final f = await _svc.capturePose();
      if (f == null) {
        setState(() => _busy = false);
        return;
      }
      final uri = await fileToDataUriLocal(f);
      double? lat;
      double? lng;
      double? acc;
      try {
        var perm = await Geolocator.checkPermission();
        if (perm == LocationPermission.denied) {
          perm = await Geolocator.requestPermission();
        }
        if (perm != LocationPermission.denied &&
            perm != LocationPermission.deniedForever) {
          final pos = await Geolocator.getCurrentPosition(
            locationSettings: const LocationSettings(
              accuracy: LocationAccuracy.best,
              timeLimit: Duration(seconds: 8),
            ),
          );
          lat = pos.latitude;
          lng = pos.longitude;
          acc = pos.accuracy;
        }
      } catch (_) {
        // The API requires a precise location; do not send a request that must fail.
      }
      if (lat == null || lng == null || acc == null) {
        if (!mounted) return;
        setState(() => _busy = false);
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Location is required for attendance. Enable location services and grant permission, then try again.'),
          ),
        );
        return;
      }
      final res = await _svc.punch(
        action: action,
        imageUri: uri,
        latitude: lat,
        longitude: lng,
        accuracy: acc,
      );
      if (!mounted) return;
      setState(() => _busy = false);
      final status = res['status']?.toString() ?? 'OK';
      final time = res['time']?.toString() ?? '';
      final score = res['face_score'];
      final dist = res['distance_m'];
      await showDialog<void>(
        context: context,
        builder: (c) => AlertDialog(
          title: Text(action == 'in'
              ? 'Punch in — $status'
              : 'Punch out — $status'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Time: ${time.isEmpty ? "—" : time}'),
              if (score != null)
                Text('Face score: ${score is num ? score.toStringAsFixed(2) : score}'),
              if (dist != null)
                Text('GPS distance: ${dist is num ? dist.toStringAsFixed(0) : dist} m'),
            ],
          ),
          actions: [
            TextButton(
                onPressed: () => Navigator.pop(c),
                child: const Text('OK')),
          ],
        ),
      );
      if (mounted) await _load();
    } on ApiError catch (e) {
      if (mounted) {
        setState(() => _busy = false);
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    } catch (_) {
      if (mounted) {
        setState(() => _busy = false);
        ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Face punch failed')));
      }
    }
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
                    : 'Enroll with6 photos (for face punch-in)'),
              ),
            ),
            if (_error != null) ...[
              const SizedBox(height: 8),
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: AppColors.dangerSoft,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Text(
                  _error!,
                  style: const TextStyle(color: AppColors.danger),
                ),
              ),
            ],
            const SizedBox(height: 12),
            if (_poseIndex == 0 && _captured.isEmpty)
              FilledButton.icon(
                onPressed: _busy ? null : _capturePose,
                icon: const Icon(Icons.face_retouching_natural),
                label: Text(enrolled
                    ? 'Re-enroll — take first photo'
                    : 'Start enrollment — take first photo'),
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
                      const SizedBox(height: 6),
                      const Text(
                        'Keep only your face in the frame; use a plain background and good lighting.',
                        textAlign: TextAlign.center,
                        style: TextStyle(
                          fontSize: 12,
                          color: AppColors.textSecondary,
                        ),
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
            if (kEnableFaceAttendance && _poseIndex == 0) ...[
              const SizedBox(height: 12),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('Face punch', style: text.titleMedium),
                      const SizedBox(height: 4),
                      Text(
                        enrolled
                            ? 'Scan your face with the camera to mark attendance.'
                            : 'Face punch becomes available after enrollment.',
                        style: const TextStyle(
                            fontSize: 12,
                            color: AppColors.textSecondary),
                      ),
                      const SizedBox(height: 10),
                      Row(
                        children: [
                          Expanded(
                            child: FilledButton.icon(
                              onPressed:
                                  (enrolled && !_busy && !_loading)
                                      ? () => _facePunch('in')
                                      : null,
                              icon: const Icon(Icons.login, size: 18),
                              label: const Text('Punch in'),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: OutlinedButton.icon(
                              onPressed:
                                  (enrolled && !_busy && !_loading)
                                      ? () => _facePunch('out')
                                      : null,
                              icon: const Icon(Icons.logout, size: 18),
                              label: const Text('Punch out'),
                            ),
                          ),
                        ],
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
            if (_history != null) ...[
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Text(
                  'Present: ${_history!.summary['days_present'] ?? 0} · '
                  'Completed: ${_history!.summary['days_completed'] ?? 0} · '
                  'Failed attempts: ${_history!.summary['failed_attempts'] ?? 0}',
                  style: const TextStyle(fontSize: 12, color: AppColors.textSecondary),
                ),
              ),
            ],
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
                child: Text('No attendance records for this month',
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
