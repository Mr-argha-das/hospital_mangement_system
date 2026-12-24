/// HTTP client — har app call isi se (spec rule).
/// - 15s normal / 60s file timeouts
/// - har 401 -> session clear + /login redirect (SINGLE navigatorKey),
///   EXCEPT on the login screen (a wrong-password 401 is normal there)
/// - ApiError: {status, message} — message server `detail` se (Hinglish)
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

import 'package:wecare_newapp/config/api.dart';
import 'package:wecare_newapp/core/storage/token_storage.dart';
import 'package:wecare_newapp/routes/nav.dart';

class ApiException implements Exception {
  ApiException(this.message, {this.status = 0});
  final String message;
  final int status;
  @override
  String toString() => message;
}

class ApiError implements Exception {
  ApiError(this.message, {this.status = 0});
  final String message;
  final int status;
  @override
  String toString() => message;
}

class ApiClient {
  ApiClient._();

  /// Test seam — tests replace kar sakte hain.
  static http.Client httpClient = http.Client();

  static const _timeout = Duration(seconds: 15);
  static const _longTimeout = Duration(seconds: 60);

  static Uri _uri(String path, [Map<String, String>? query]) {
    final base = kApiBaseUrl.endsWith('/')
        ? kApiBaseUrl.substring(0, kApiBaseUrl.length - 1)
        : kApiBaseUrl;
    return Uri.parse('$base$path').replace(queryParameters: query);
  }

  static Future<Map<String, String>> _headers({bool jsonBody = true}) async {
    final h = <String, String>{};
    if (jsonBody) h['Content-Type'] = 'application/json';
    final t = await TokenStorage.token();
    if (t != null) h['Authorization'] = 'Bearer $t';
    return h;
  }

  static Future<void> _onUnauthorized() async {
    //401 on the login screen = wrong password/OTP — no session exists anyway
    if (RouteTracker.current == AppRoutes.login) return;
    await TokenStorage.clear();
    final nav = navigatorKey.currentState;
    if (nav != null) {
      nav.pushNamedAndRemoveUntil(AppRoutes.login, (r) => false);
    }
  }

  static String _message(http.Response r) {
    try {
      final body = jsonDecode(utf8.decode(r.bodyBytes));
      if (body is Map && body['detail'] != null) {
        final d = body['detail'];
        if (d is String) return d;
        if (d is List && d.isNotEmpty) {
          // FastAPI validation errors: [{msg: ...}, ...]
          final first = d.first;
          if (first is Map && first['msg'] != null) {
            return first['msg'].toString();
          }
        }
        return d.toString();
      }
    } catch (_) {}
    if (r.statusCode == 401) return 'Session expired — please login again';
    if (r.statusCode == 403) return 'Access denied';
    if (r.statusCode == 404) return 'Not found';
    if (r.statusCode >= 500) return 'Server error — try again later';
    return 'Request failed (${r.statusCode})';
  }

  static Never _fail(http.Response r) {
    if (r.statusCode == 401) {
      // A login-screen 401 is a bad password/OTP: preserve the server detail
      // and do not redirect. Replacing the route used to erase the visible
      // error, making the failed submission appear to do nothing.
      if (RouteTracker.current == AppRoutes.login) {
        throw ApiError(_message(r), status: 401);
      }
      // fire-and-forget redirect (session expired anywhere else)
      _onUnauthorized();
      throw ApiError('Session expired — please login again', status: 401);
    }
    throw ApiError(_message(r), status: r.statusCode);
  }

  static Future<Map<String, dynamic>> get(
    String path, {
    Map<String, String>? query,
    Duration? timeout,
  }) async {
    try {
      final r = await httpClient
          .get(_uri(path, query),
              headers: await _headers(jsonBody: false))
          .timeout(timeout ?? _timeout);
      if (r.statusCode == 401) _fail(r);
      if (r.statusCode < 200 || r.statusCode >= 300) _fail(r);
      return _json(r);
    } on TimeoutException {
      throw ApiError('Request timed out — check your connection');
    } on SocketException {
      throw ApiError('No internet connection', status: 0);
    } on http.ClientException {
      throw ApiError('Cannot reach server');
    }
  }

  static Future<Map<String, dynamic>> post(
    String path, {
    Object? body,
    Duration? timeout,
  }) async {
    try {
      final r = await httpClient
          .post(_uri(path),
              headers: await _headers(),
              body: jsonEncode(body ?? const {}))
          .timeout(timeout ?? _timeout);
      if (r.statusCode == 401) _fail(r);
      if (r.statusCode < 200 || r.statusCode >= 300) _fail(r);
      return _json(r);
    } on TimeoutException {
      throw ApiError('Request timed out — check your connection');
    } on SocketException {
      throw ApiError('No internet connection', status: 0);
    } on http.ClientException {
      throw ApiError('Cannot reach server');
    }
  }

  static Future<Map<String, dynamic>> put(
    String path, {
    Object? body,
    Duration? timeout,
  }) async {
    try {
      final r = await httpClient
          .put(_uri(path),
              headers: await _headers(),
              body: jsonEncode(body ?? const {}))
          .timeout(timeout ?? _timeout);
      if (r.statusCode == 401) _fail(r);
      if (r.statusCode < 200 || r.statusCode >= 300) _fail(r);
      return _json(r);
    } on TimeoutException {
      throw ApiError('Request timed out — check your connection');
    } on SocketException {
      throw ApiError('No internet connection', status: 0);
    } on http.ClientException {
      throw ApiError('Cannot reach server');
    }
  }

  static Future<Map<String, dynamic>> del(
    String path, {
    Object? body,
    Duration? timeout,
  }) async {
    try {
      final r = await httpClient
          .delete(_uri(path),
              headers: await _headers(),
              body: jsonEncode(body ?? const {}))
          .timeout(timeout ?? _timeout);
      if (r.statusCode == 401) _fail(r);
      if (r.statusCode < 200 || r.statusCode >= 300) _fail(r);
      return _json(r);
    } on TimeoutException {
      throw ApiError('Request timed out — check your connection');
    } on SocketException {
      throw ApiError('No internet connection', status: 0);
    } on http.ClientException {
      throw ApiError('Cannot reach server');
    }
  }

  /// Binary GET (payslip PDF, report etc.) — 401/timeout/socket handled.
  static Future<List<int>> getBytes(
    String path, {
    Map<String, String>? query,
    Duration? timeout,
  }) async {
    try {
      final r = await httpClient
          .get(_uri(path, query),
              headers: await _headers(jsonBody: false))
          .timeout(timeout ?? _longTimeout);
      if (r.statusCode == 401) _fail(r);
      if (r.statusCode < 200 || r.statusCode >= 300) _fail(r);
      return r.bodyBytes;
    } on TimeoutException {
      throw ApiException('Download timed out — try again');
    } on SocketException {
      throw ApiError('No internet connection', status: 0);
    }
  }

  /// Authenticated multipart upload used for documents (do not set Content-Type;
  /// the HTTP library adds the multipart boundary).
  static Future<Map<String, dynamic>> uploadFile(
    String path,
    File file, {
    String fieldName = 'file',
  }) async {
    try {
      final request = http.MultipartRequest('POST', _uri(path));
      request.headers.addAll(await _headers(jsonBody: false));
      request.files.add(await http.MultipartFile.fromPath(fieldName, file.path));
      final streamed = await httpClient.send(request).timeout(_longTimeout);
      final response = await http.Response.fromStream(streamed);
      if (response.statusCode == 401) _fail(response);
      if (response.statusCode < 200 || response.statusCode >= 300) _fail(response);
      return _json(response);
    } on TimeoutException {
      throw ApiError('Upload timed out — try again');
    } on SocketException {
      throw ApiError('No internet connection', status: 0);
    } on http.ClientException {
      throw ApiError('Cannot reach server');
    }
  }

  static Map<String, dynamic> _json(http.Response r) {
    if (r.body.isEmpty) return {};
    final body = jsonDecode(utf8.decode(r.bodyBytes));
    if (body is Map<String, dynamic>) return body;
    if (body is Map) return body.cast<String, dynamic>();
    return {'data': body};
  }
}
