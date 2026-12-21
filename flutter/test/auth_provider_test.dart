/// Auth models + state tests — REAL batch-1 API (AuthState{user,busy,error}).
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:wecare_newapp/config/feature_flags.dart';
import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/storage/token_storage.dart';
import 'package:wecare_newapp/features/auth/models/auth_models.dart';
import 'package:wecare_newapp/features/auth/providers/auth_provider.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late http.Client originalHttpClient;

  setUp(() {
    SharedPreferences.setMockInitialValues({});
    originalHttpClient = ApiClient.httpClient;
  });

  tearDown(() async {
    ApiClient.httpClient = originalHttpClient;
    await TokenStorage.clear();
  });

  group('Selected login role', () {
    Map<String, dynamic> tokenJson(String role) => {
          'access_token': 'test-token',
          'token_type': 'bearer',
          'user': {'id': 'user-1', 'phone': '9999999999', 'role': role},
        };

    test('password login does not persist a token for the other role', () async {
      ApiClient.httpClient = MockClient((request) async => http.Response(
            jsonEncode(tokenJson('NURSE')),
            200,
            headers: {'content-type': 'application/json'},
          ));
      final controller = AuthController();

      final error = await controller.loginPassword(
        '9999999999', 'secret', expectedRole: 'PATIENT',
      );

      expect(error, contains('not registered as a Patient'));
      expect(await TokenStorage.token(), isNull);
      expect(controller.state.user, isNull);
    });

    test('OTP login does not persist a token for the other role', () async {
      ApiClient.httpClient = MockClient((request) async => http.Response(
            jsonEncode(tokenJson('PATIENT')),
            200,
            headers: {'content-type': 'application/json'},
          ));
      final controller = AuthController();

      final error = await controller.verifyOtp(
        '9999999999', '123456', expectedRole: 'NURSE',
      );

      expect(error, contains('not registered as a Nurse'));
      expect(await TokenStorage.token(), isNull);
      expect(controller.state.user, isNull);
    });

    test('patient selection includes relative accounts', () async {
      ApiClient.httpClient = MockClient((request) async => http.Response(
            jsonEncode(tokenJson('RELATIVE')),
            200,
            headers: {'content-type': 'application/json'},
          ));
      final controller = AuthController();

      final error = await controller.loginPassword(
        '9999999999', 'secret', expectedRole: 'PATIENT',
      );

      expect(error, isNull);
      expect(await TokenStorage.role(), 'RELATIVE');
    });
  });

  group('AuthState', () {
    test('defaults: no user, not busy, no error', () {
      const s = AuthState();
      expect(s.user, isNull);
      expect(s.busy, false);
      expect(s.error, isNull);
    });

    test('copyWith sets busy/error; error:null clears', () {
      const s = AuthState();
      final busy = s.copyWith(busy: true);
      expect(busy.busy, true);
      final err = busy.copyWith(busy: false, error: 'bad');
      expect(err.error, 'bad');
      final cleared = err.copyWith(error: null);
      expect(cleared.error, isNull);
      // user preserved when not passed
      expect(cleared.busy, false);
    });
  });

  group('UserOut parsing', () {
    test('full json', () {
      final u = UserOut.fromJson({
        'id': 'u1',
        'phone': '9999999999',
        'role': 'NURSE',
        'name': 'Asha',
        'is_active': true,
        'admin_role_name': null,
        'admin_permissions': ['x'],
      });
      expect(u.role, 'NURSE');
      expect(u.name, 'Asha');
      expect(u.isActive, true);
      expect(u.adminPermissions, ['x']);
    });

    test('null-tolerant: empty role default', () {
      final u = UserOut.fromJson({'id': 'u2', 'phone': '1'});
      expect(u.role, '');
      expect(u.isActive, true);
      expect(u.adminPermissions, isEmpty);
    });
  });

  group('TokenResponse', () {
    test('parses access_token + nested user', () {
      final t = TokenResponse.fromJson({
        'access_token': 'abc',
        'token_type': 'bearer',
        'user': {'id': 'u9', 'phone': '888', 'role': 'PATIENT'},
      });
      expect(t.accessToken, 'abc');
      expect(t.user.role, 'PATIENT');
    });

    test('missing user tolerated', () {
      final t = TokenResponse.fromJson({'access_token': 'x'});
      expect(t.tokenType, 'bearer');
      expect(t.user.id, '');
    });
  });

  group('PublicSettings', () {
    test('defaults (company falls back to WeCare)', () {
      final p = PublicSettings.fromJson(const {});
      expect(p.requireOnboardingPayment, false);
      expect(p.joiningFeeAmount, 0);
      expect(p.companyName, 'WeCare');
    });
  });

  test('kEnableRazorpay OFF — keys pending (Open Question)', () {
    expect(kEnableRazorpay, false);
  });

  test('other flags default', () {
    expect(kRequireOnboardingPayment, false);
    expect(kEnableFaceAttendance, true);
    expect(kEnableBackgroundLocation, true);
  });
}
