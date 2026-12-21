/// Navigation singletons: navigatorKey + RouteTracker (401-skip logic) +
/// AppRoutes (all route names — never use inline strings).
import 'package:flutter/material.dart';

final GlobalKey<NavigatorState> navigatorKey = GlobalKey<NavigatorState>();

class RouteTracker {
  RouteTracker._();

  /// Current top route name (401 handler login-skip ke liye).
  static String? current;

  static void update(Route<dynamic>? route) {
    current = route?.settings.name;
  }
}

class AppRoutes {
  AppRoutes._();

  static const splash = '/';
  static const login = '/login';
  static const otp = '/otp';
  static const updatePassword = '/update-password';
  static const resetPassword = '/reset-password';
  static const publicContent = '/public-content';
  static const deleteAccount = '/delete-account';
  static const account = '/account';
  static const biometricLock = '/biometric-lock';
  static const home = '/home'; // RoleHomeScreen (role se switch)

  // nurse (Phase 6 step 3)
  static const nurseSignup = '/nurse/signup';
  static const nurseConsent = '/nurse/consent';
  static const nurseDashboard = '/nurse/dashboard';
  static const nurseVisits = '/nurse/visits';
  static const nursePatients = '/nurse/patients';
  static const nursePatientDetail = '/nurse/patient-detail';
  static const nurseSalary = '/nurse/salary';
  static const nurseFaceEnroll = '/nurse/face/enroll';
  static const nurseFaceHistory = '/nurse/face/history';

  // step 5 — role homes
  static const patientHome = '/patient/home';
  static const doctorHome = '/doctor/home';
  static const staffHome = '/staff/home';
  static const relativeHome = '/relative/home';

  // step 6
  static const sos = '/sos';
  static const notifications = '/notifications';
  static const payment = '/payment';
}
