/// Token/session persistence (shared_preferences).
/// Keys (spec): access_token / user_role / user_id — never rename them.
import 'package:shared_preferences/shared_preferences.dart';

class TokenStorage {
  TokenStorage._();

  static const _kToken = 'access_token';
  static const _kRole = 'user_role';
  static const _kUserId = 'user_id';

  static Future<void> saveSession({
    required String token,
    required String role,
    required String userId,
  }) async {
    final p = await SharedPreferences.getInstance();
    await p.setString(_kToken, token);
    await p.setString(_kRole, role);
    await p.setString(_kUserId, userId);
  }

  static Future<String?> token() async =>
      (await SharedPreferences.getInstance()).getString(_kToken);

  static Future<String?> role() async =>
      (await SharedPreferences.getInstance()).getString(_kRole);

  static Future<String?> userId() async =>
      (await SharedPreferences.getInstance()).getString(_kUserId);

  static Future<bool> hasToken() async => (await token()) != null;

  static Future<void> clear() async {
    final p = await SharedPreferences.getInstance();
    await p.remove(_kToken);
    await p.remove(_kRole);
    await p.remove(_kUserId);
  }
}
