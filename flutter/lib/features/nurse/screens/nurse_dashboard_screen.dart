/// Nurse home/dashboard — consent banner, duty check-in/out (pinger on),
/// quick stats, patients/visits/salary shortcuts (spec).
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:wecare_newapp/config/feature_flags.dart';
import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/features/auth/providers/auth_provider.dart';
import 'package:wecare_newapp/features/nurse/models/nurse_models.dart';
import 'package:wecare_newapp/features/nurse/services/attendance_pinger.dart';
import 'package:wecare_newapp/features/nurse/services/nurse_service.dart';
import 'package:wecare_newapp/features/nurse/screens/consent_screen.dart';
import 'package:wecare_newapp/features/nurse/screens/face_enroll_screen.dart';
import 'package:wecare_newapp/features/nurse/screens/patients_screen.dart';
import 'package:wecare_newapp/features/nurse/screens/salary_screen.dart';
import 'package:wecare_newapp/features/nurse/screens/visits_screen.dart';
import 'package:wecare_newapp/features/notifications/notifications_inbox.dart';
import 'package:wecare_newapp/routes/nav.dart';
import 'package:wecare_newapp/core/bootstrap/role_home.dart';

class NurseDashboardScreen extends ConsumerStatefulWidget {
  const NurseDashboardScreen({super.key});

  @override
  ConsumerState<NurseDashboardScreen> createState() =>
      _NurseDashboardScreenState();
}

class _NurseDashboardScreenState
    extends ConsumerState<NurseDashboardScreen> {
  final _svc = NurseService();

  bool _loading = true;
  String? _error;
  ConsentStatus? _consent;
  DutyStatus? _duty;
  CurrentDuty? _currentDuty;
  int _patientCount = 0;
  int _activeVisits = 0;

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
      final results = await Future.wait([
        _svc.consentStatus(),
        _svc.dutyStatus(),
        _svc.patients(),
        _svc.visits(),
      ]);
      final consent = results[0] as ConsentStatus;
      final duty = results[1] as DutyStatus;
      final patients = results[2] as List<PatientBrief>;
      final visits = results[3] as List<NurseVisit>;
      CurrentDuty? cd;
      if (duty.hasActiveDuty) {
        cd = await _svc.currentDuty();
      }
      if (!mounted) return;
      setState(() {
        _consent = consent;
        _duty = duty;
        _currentDuty = cd;
        _patientCount = patients.length;
        _activeVisits =
            visits.where((v) => v.status == 'ACTIVE').length;
        _loading = false;
      });
      // pinger state sync (flag-gated)
      if (duty.checkedIn && kEnableBackgroundLocation) {
        AttendancePinger.instance.start();
      } else {
        AttendancePinger.instance.stop();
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

  Future<void> _toggleDuty() async {
    try {
      if (_duty?.checkedIn == true) {
        await _svc.checkOut();
        AttendancePinger.instance.stop();
      } else {
        await _svc.checkIn();
        AttendancePinger.instance.start();
      }
      await _load();
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  void _open(Widget screen) {
    Navigator.of(context)
        .push(MaterialPageRoute<void>(builder: (_) => screen))
        .then((_) => _load());
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final user = ref.watch(authProvider).user;
    final checkedIn = _duty?.checkedIn == true;
    final consentOk = _consent?.signed == true;

    if (_loading) {
      return const RoleHomeFrame(
        title: 'Nurse',
        child: Center(child: CircularProgressIndicator()),
      );
    }

    return RoleHomeFrame(
      title: 'Nurse',
      onRefresh: _load,
      notificationButton: true,
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(16),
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
            if (!consentOk)
              Card(
                color: AppColors.warningSoft,
                child: ListTile(
                  leading: const Icon(Icons.draw_outlined,
                      color: AppColors.warning),
                  title: const Text('Consent pending'),
                  subtitle:
                      const Text('Complete e-signature (sign on the screen)'),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => _open(const ConsentScreen()),
                ),
              ),
            const SizedBox(height: 12),
            // duty card
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Icon(
                          checkedIn
                              ? Icons.work_outline
                              : Icons.beach_access_outlined,
                          color: checkedIn
                              ? AppColors.success
                              : AppColors.textSecondary,
                        ),
                        const SizedBox(width: 8),
                        Text(
                          checkedIn ? 'ON DUTY' : 'OFF DUTY',
                          style: text.titleMedium?.copyWith(
                            color: checkedIn
                                ? AppColors.success
                                : AppColors.textSecondary,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        const Spacer(),
                        FilledButton(
                          onPressed: consentOk ? _toggleDuty : null,
                          style: checkedIn
                              ? FilledButton.styleFrom(
                                  backgroundColor: AppColors.danger)
                              : null,
                          child: Text(
                              checkedIn ? 'Check-out' : 'Check-in'),
                        ),
                      ],
                    ),
                    if (_currentDuty != null) ...[
                      const Divider(height: 20),
                      Text(
                        _currentDuty!.patientName ??
                            'Patient ${_currentDuty!.patientId}',
                        style: text.titleLarge,
                      ),
                      const SizedBox(height: 4),
                      Text(
                        [
                          if (_currentDuty!.ward != null)
                            'Ward ${_currentDuty!.ward}',
                          if (_currentDuty!.roomNo != null)
                            'Room ${_currentDuty!.roomNo}',
                          if (_currentDuty!.shift != null)
                            _currentDuty!.shift!,
                          if (_currentDuty!.careRole != null)
                            _currentDuty!.careRole!,
                        ].join(' · '),
                        style: const TextStyle(
                            color: AppColors.textSecondary,
                            fontSize: 13),
                      ),
                    ] else if (!checkedIn) ...[
                      const SizedBox(height: 8),
                      const Text(
                        'Check-in becomes available once the consent is signed.',
                        style: TextStyle(
                            color: AppColors.textSecondary,
                            fontSize: 13),
                      ),
                    ],
                    if (checkedIn) ...[
                      const SizedBox(height: 8),
                      Row(
                        children: [
                          const Icon(Icons.location_on_outlined,
                              size: 14, color: AppColors.primary),
                          const SizedBox(width: 4),
                          Text(
                            AttendancePinger.instance.isRunning
                                ? 'Location sharing ON (30s)'
                                : 'Location permission needed',
                            style: const TextStyle(
                                fontSize: 12,
                                color: AppColors.textSecondary),
                          ),
                        ],
                      ),
                    ],
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),
            // stats
            Row(
              children: [
                Expanded(
                  child: _StatCard(
                    icon: Icons.people_outline,
                    label: 'Patients',
                    value: '$_patientCount',
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: _StatCard(
                    icon: Icons.assignment_outlined,
                    label: 'Active visits',
                    value: '$_activeVisits',
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            // shortcuts
            Card(
              child: Column(
                children: [
                  ListTile(
                    leading: const Icon(Icons.people_outline),
                    title: const Text('My patients'),
                    subtitle: const Text(
                        'Vitals, notes, medicines — assigned patients'),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => _open(const PatientsScreen()),
                  ),
                  const Divider(height: 1),
                  ListTile(
                    leading: const Icon(Icons.assignment_outlined),
                    title: const Text('Visits'),
                    subtitle: const Text('Start / complete patient visits'),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => _open(const VisitsScreen()),
                  ),
                  const Divider(height: 1),
                  ListTile(
                    leading: const Icon(Icons.currency_rupee),
                    title: const Text('Salary & advance'),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => _open(const SalaryScreen()),
                  ),
                  if (kEnableFaceAttendance) ...[
                    const Divider(height: 1),
                    ListTile(
                      leading: const Icon(Icons.face_outlined),
                      title: const Text('Face attendance'),
                      subtitle: const Text('Enroll / punch / history'),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () => _open(const FaceEnrollScreen()),
                    ),
                  ],
                  const Divider(height: 1),
                  ListTile(
                    leading: const Icon(Icons.notifications_outlined),
                    title: const Text('Notifications'),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => _open(const NotificationsInboxScreen()),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 16),
            OutlinedButton.icon(
              onPressed: () =>
                  Navigator.of(context).pushNamed(AppRoutes.account),
              icon: const Icon(Icons.person_outline),
              label: Text('Account${user?.name != null ? " — ${user!.name}" : ""}'),
            ),
          ],
        ),
      ),
    );
  }
}

class _StatCard extends StatelessWidget {
  const _StatCard({
    required this.icon,
    required this.label,
    required this.value,
  });

  final IconData icon;
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(icon, color: AppColors.primary),
            const SizedBox(height: 8),
            Text(value,
                style: Theme.of(context)
                    .textTheme
                    .headlineSmall
                    ?.copyWith(fontWeight: FontWeight.w700)),
            Text(label,
                style: const TextStyle(
                    fontSize: 12, color: AppColors.textSecondary)),
          ],
        ),
      ),
    );
  }
}
