/// Auth API models — contract: TokenResponse + UserOut (openapi verified).
class UserOut {
  const UserOut({
    required this.id,
    required this.phone,
    required this.role,
    this.name,
    this.fatherName,
    this.email,
    this.isActive = true,
    this.adminRoleName,
    this.adminPermissions = const [],
    this.lastLogin,
  });

  final String id;
  final String phone;
  final String role;
  final String? name;
  final String? fatherName;
  final String? email;
  final bool isActive;
  final String? adminRoleName;
  final List<String> adminPermissions;
  final String? lastLogin;

  factory UserOut.fromJson(Map<String, dynamic> j) => UserOut(
        id: j['id']?.toString() ?? '',
        phone: j['phone']?.toString() ?? '',
        role: j['role']?.toString() ?? '',
        name: j['name'] as String?,
        fatherName: j['father_name'] as String?,
        email: j['email'] as String?,
        isActive: j['is_active'] as bool? ?? true,
        adminRoleName: j['admin_role_name'] as String?,
        adminPermissions:
            (j['admin_permissions'] as List?)?.map((e) => '$e').toList() ??
                const [],
        lastLogin: j['last_login'] as String?,
      );
}

class TokenResponse {
  const TokenResponse({
    required this.accessToken,
    required this.tokenType,
    required this.user,
  });

  final String accessToken;
  final String tokenType;
  final UserOut user;

  factory TokenResponse.fromJson(Map<String, dynamic> j) => TokenResponse(
        accessToken: j['access_token']?.toString() ?? '',
        tokenType: j['token_type']?.toString() ?? 'bearer',
        user: UserOut.fromJson(
            (j['user'] as Map?)?.cast<String, dynamic>() ?? const {}),
      );
}

class PublicSettings {
  const PublicSettings({
    required this.requireOnboardingPayment,
    required this.joiningFeeAmount,
    required this.companyName,
  });

  final bool requireOnboardingPayment;
  final int joiningFeeAmount; // PAISE
  final String companyName;

  factory PublicSettings.fromJson(Map<String, dynamic> j) => PublicSettings(
        requireOnboardingPayment:
            j['require_onboarding_payment'] as bool? ?? false,
        joiningFeeAmount: (j['joining_fee_amount'] as num?)?.toInt() ?? 0,
        companyName: j['company_name']?.toString() ?? 'WeCare',
      );
}
