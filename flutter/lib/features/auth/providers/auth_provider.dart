/// Auth state (Riverpod): session user + login/logout helpers.
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/storage/token_storage.dart';
import 'package:wecare_newapp/features/auth/models/auth_models.dart';
import 'package:wecare_newapp/features/auth/services/auth_service.dart';

class AuthState {
  const AuthState({this.user, this.busy = false, this.error});

  final UserOut? user;
  final bool busy;
  final String? error;

  AuthState copyWith({UserOut? user, bool? busy, String? error}) => AuthState(
        user: user ?? this.user,
        busy: busy ?? this.busy,
        error: error,
      );
}

class AuthController extends StateNotifier<AuthState> {
  AuthController() : super(const AuthState());

  final _svc = AuthService();

  String? _roleMismatch(TokenResponse token, String? expectedRole) {
    if (expectedRole == null || expectedRole.isEmpty) return null;
    final expected = expectedRole.toUpperCase();
    final actual = token.user.role.toUpperCase();
    if (actual == expected || (expected == 'PATIENT' && actual == 'RELATIVE')) {
      return null;
    }
    final label = switch (expected) {
      'PATIENT' => 'Patient',
      'NURSE' => 'Nurse',
      'DOCTOR' => 'Doctor',
      'STAFF' => 'Staff',
      'RELATIVE' => 'Relative',
      _ => expectedRole,
    };
    return 'This account is not registered as a $label';
  }

  Future<void> _persist(TokenResponse t) async {
    await TokenStorage.saveSession(
      token: t.accessToken,
      role: t.user.role,
      userId: t.user.id,
    );
    state = state.copyWith(user: t.user, busy: false, error: null);
  }

  Future<String?> sendOtp(String phone) async {
    state = state.copyWith(busy: true, error: null);
    try {
      await _svc.sendOtp(phone);
      state = state.copyWith(busy: false);
      return null;
    } on ApiError catch (e) {
      state = state.copyWith(busy: false, error: e.message);
      return e.message;
    }
  }

  Future<String?> verifyOtp(
    String phone,
    String otp, {
    String? expectedRole,
  }) async {
    state = state.copyWith(busy: true, error: null);
    try {
      final t = await _svc.verifyOtp(phone, otp);
      final roleError = _roleMismatch(t, expectedRole);
      if (roleError != null) {
        state = state.copyWith(busy: false, error: roleError);
        return roleError;
      }
      await _persist(t);
      return null;
    } on ApiError catch (e) {
      state = state.copyWith(busy: false, error: e.message);
      return e.message;
    }
  }

  Future<String?> loginPassword(
    String phone,
    String password, {
    String? expectedRole,
  }) async {
    state = state.copyWith(busy: true, error: null);
    try {
      final t = await _svc.loginPassword(phone, password);
      final roleError = _roleMismatch(t, expectedRole);
      if (roleError != null) {
        state = state.copyWith(busy: false, error: roleError);
        return roleError;
      }
      await _persist(t);
      return null;
    } on ApiError catch (e) {
      state = state.copyWith(busy: false, error: e.message);
      return e.message;
    }
  }

  Future<String?> resetPassword({
    required String phone,
    required String otp,
    required String newPassword,
  }) async {
    state = state.copyWith(busy: true, error: null);
    try {
      final t = await _svc.resetPassword(
        phone: phone,
        otp: otp,
        newPassword: newPassword,
      );
      await _persist(t);
      return null;
    } on ApiError catch (e) {
      state = state.copyWith(busy: false, error: e.message);
      return e.message;
    }
  }

  Future<String?> updatePassword({
    String oldPassword = '',
    required String newPassword,
  }) async {
    state = state.copyWith(busy: true, error: null);
    try {
      final t = await _svc.updatePassword(
        oldPassword: oldPassword,
        newPassword: newPassword,
      );
      await _persist(t); // naya token save (spec)
      return null;
    } on ApiError catch (e) {
      state = state.copyWith(busy: false, error: e.message);
      return e.message;
    }
  }

  Future<String?> deleteAccount() async {
    state = state.copyWith(busy: true, error: null);
    try {
      final msg = await _svc.deleteAccount();
      await TokenStorage.clear();
      state = const AuthState();
      return msg;
    } on ApiError catch (e) {
      state = state.copyWith(busy: false, error: e.message);
      return e.message;
    }
  }

  /// Best-effort latest profile (RoleHomeScreen role resolve).
  Future<UserOut?> me() async {
    try {
      final u = await _svc.me();
      state = state.copyWith(user: u);
      return u;
    } catch (_) {
      return null;
    }
  }

  Future<void> logout() async {
    try {
      await ApiClient.post('/auth/logout');
    } catch (_) {}
    await TokenStorage.clear();
    state = const AuthState();
  }
}

final authProvider =
    StateNotifierProvider<AuthController, AuthState>((ref) => AuthController());
