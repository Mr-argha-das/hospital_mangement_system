/// Auth service — openapi-verified contracts:
///   send-otp {phone}; verify-otp {phone, otp ^\d{6}$} -> TokenResponse
///   login-password -> TokenResponse; update-password -> TokenResponse
///   delete-account -> {detail} (NO body); me -> UserOut
///   /settings/public -> public company branding + about/terms/privacy copy
import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/features/auth/models/auth_models.dart';

class AuthService {
  Future<void> sendOtp(String phone) async {
    await ApiClient.post('/auth/send-otp', body: {'phone': phone});
  }

  Future<TokenResponse> verifyOtp(String phone, String otp) async {
    final j = await ApiClient.post(
      '/auth/verify-otp',
      body: {'phone': phone, 'otp': otp},
    );
    return TokenResponse.fromJson(j);
  }

  Future<TokenResponse> loginPassword(String phone, String password) async {
    final j = await ApiClient.post(
      '/auth/login-password',
      body: {'phone': phone, 'password': password},
    );
    return TokenResponse.fromJson(j);
  }

  Future<TokenResponse> resetPassword({
    required String phone,
    required String otp,
    required String newPassword,
  }) async {
    final j = await ApiClient.post(
      '/auth/reset-password',
      body: {'phone': phone, 'otp': otp, 'new_password': newPassword},
    );
    return TokenResponse.fromJson(j);
  }

  Future<TokenResponse> updatePassword({
    String oldPassword = '',
    required String newPassword,
  }) async {
    final j = await ApiClient.post(
      '/auth/update-password',
      body: {'old_password': oldPassword, 'new_password': newPassword},
    );
    return TokenResponse.fromJson(j);
  }

  /// NO body (openapi: delete-account POST khali).
  Future<String> deleteAccount() async {
    final j = await ApiClient.post('/auth/delete-account');
    return j['detail']?.toString() ?? 'Account deleted';
  }

  Future<UserOut> me() async {
    final j = await ApiClient.get('/auth/me');
    return UserOut.fromJson(j);
  }

  Future<PublicSettings> publicSettings() async {
    final j = await ApiClient.get('/settings/public');
    return PublicSettings.fromJson(j);
  }

  /// FCM token register (inbox open par — login ke baad; init-time POST
  /// without auth that POST used to get401).
  Future<void> postFcmToken(String token) async {
    await ApiClient.post('/notification/token', body: {'token': token});
  }
}
