/// Route table — re-exported by nav.dart (single source).
import 'package:flutter/material.dart';

import 'package:wecare_newapp/core/bootstrap/role_home.dart';
import 'package:wecare_newapp/core/bootstrap/splash_page.dart';
import 'package:wecare_newapp/features/auth/screens/account_screen.dart';
import 'package:wecare_newapp/features/auth/screens/biometric_lock_page.dart';
import 'package:wecare_newapp/features/auth/screens/delete_content_screen.dart';
import 'package:wecare_newapp/features/auth/screens/login_screen.dart';
import 'package:wecare_newapp/features/auth/screens/otp_screen.dart';
import 'package:wecare_newapp/features/auth/screens/public_content_screen.dart';
import 'package:wecare_newapp/features/auth/screens/reset_password_screen.dart';
import 'package:wecare_newapp/features/auth/screens/update_password_screen.dart';
import 'package:wecare_newapp/features/nurse/screens/consent_screen.dart';
import 'package:wecare_newapp/features/nurse/screens/face_enroll_screen.dart';
import 'package:wecare_newapp/features/nurse/screens/nurse_dashboard_screen.dart';
import 'package:wecare_newapp/features/nurse/screens/patient_detail_screen.dart';
import 'package:wecare_newapp/features/nurse/screens/patients_screen.dart';
import 'package:wecare_newapp/features/nurse/screens/salary_screen.dart';
import 'package:wecare_newapp/features/nurse/screens/signup_wizard_screen.dart';
import 'package:wecare_newapp/features/nurse/screens/visits_screen.dart';
import 'package:wecare_newapp/features/notifications/notifications_inbox.dart';
import 'package:wecare_newapp/features/payments/payments_screen.dart';
import 'package:wecare_newapp/features/relative/relative_home_screen.dart';
import 'package:wecare_newapp/features/sos/sos_screen.dart';
import 'package:wecare_newapp/features/staff/staff_home_screen.dart';
import 'package:wecare_newapp/features/doctor/doctor_home_screen.dart';
import 'package:wecare_newapp/features/patient/patient_home_screen.dart';
import 'package:wecare_newapp/routes/nav.dart';

export 'nav.dart';

class _NotFoundPlaceholder extends StatelessWidget {
  const _NotFoundPlaceholder();

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Not found')),
      body: const Center(child: Text('Page not found')),
    );
  }
}

Route<dynamic>? onGenerateRoute(RouteSettings settings) {
  switch (settings.name) {
    case AppRoutes.splash:
      return _sheet(settings, builder: (_) => const SplashPage());
    case AppRoutes.login:
      return _sheet(settings, builder: (_) => const LoginScreen());
    case AppRoutes.otp:
      final phone = settings.arguments as String? ?? '';
      return _sheet(settings, builder: (_) => OtpScreen(phone: phone));
    case AppRoutes.updatePassword:
      return _sheet(settings, builder: (_) => const UpdatePasswordScreen());
    case AppRoutes.resetPassword:
      return _sheet(settings, builder: (_) => const ResetPasswordScreen());
    case AppRoutes.publicContent:
      final section = settings.arguments as String? ?? 'about';
      return _sheet(
        settings,
        builder: (_) => PublicContentScreen(section: section),
      );
    case AppRoutes.deleteAccount:
      return _sheet(settings, builder: (_) => const DeleteContentScreen());
    case AppRoutes.account:
      return _sheet(settings, builder: (_) => const AccountScreen());
    case AppRoutes.biometricLock:
      return _sheet(settings, builder: (_) => const BiometricLockPage());
    case AppRoutes.home:
      return _sheet(settings, builder: (_) => const RoleHomeScreen());

    case AppRoutes.nurseSignup:
      return _sheet(settings, builder: (_) => const SignupWizardScreen());
    case AppRoutes.nurseConsent:
      return _sheet(settings, builder: (_) => const ConsentScreen());
    case AppRoutes.nurseDashboard:
      return _sheet(settings, builder: (_) => const NurseDashboardScreen());
    case AppRoutes.nurseVisits:
      return _sheet(settings, builder: (_) => const VisitsScreen());
    case AppRoutes.nursePatients:
      return _sheet(settings, builder: (_) => const PatientsScreen());
    case AppRoutes.nursePatientDetail:
      final args = settings.arguments as Map<String, dynamic>? ?? {};
      return _sheet(
        settings,
        builder: (_) => PatientDetailScreen(
          patientId: args['id'] as String? ?? '',
          title: args['name'] as String? ?? 'Patient',
        ),
      );
    case AppRoutes.nurseSalary:
      return _sheet(settings, builder: (_) => const SalaryScreen());
    case AppRoutes.nurseFaceEnroll:
      return _sheet(settings, builder: (_) => const FaceEnrollScreen());
    case AppRoutes.nurseFaceHistory:
      return _sheet(settings, builder: (_) => const FaceEnrollScreen()); // history isme hi

    case AppRoutes.patientHome:
      return _sheet(settings, builder: (_) => const PatientHomeScreen());
    case AppRoutes.doctorHome:
      return _sheet(settings, builder: (_) => const DoctorHomeScreen());
    case AppRoutes.staffHome:
      return _sheet(settings, builder: (_) => const StaffHomeScreen());
    case AppRoutes.relativeHome:
      return _sheet(settings, builder: (_) => const RelativeHomeScreen());

    case AppRoutes.sos:
      return _sheet(settings, builder: (_) => const SosScreen());
    case AppRoutes.notifications:
      return _sheet(settings, builder: (_) => const NotificationsInboxScreen());
    case AppRoutes.payment:
      return _sheet(settings, builder: (_) => const PaymentsScreen());

    default:
      return _sheet(settings, builder: (_) => const _NotFoundPlaceholder());
  }
}

/// Pass route settings through so RouteTracker.current can identify the
/// login route for the 401 guard.
MaterialPageRoute<void> _sheet(
  RouteSettings settings, {
  required WidgetBuilder builder,
}) {
  return MaterialPageRoute(builder: builder, settings: settings);
}
