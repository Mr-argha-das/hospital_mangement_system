/// ApiClient tests — real batch-1 API (httpClient seam, ApiError.status,
/// TokenStorage auth header, network -> ApiError).
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/storage/token_storage.dart';
import 'package:wecare_newapp/routes/nav.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late http.Client original;

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    original = ApiClient.httpClient;
    await TokenStorage.clear();
  });

  tearDown(() {
    ApiClient.httpClient = original;
  });

  group('ApiClient', () {
    test('2xx JSON parsed; Authorization header from TokenStorage',
        () async {
      await TokenStorage.saveSession(
          token: 'tok123', role: 'NURSE', userId: 'u1');
      late http.Request seen;
      ApiClient.httpClient = MockClient((request) async {
        seen = request as http.Request;
        return http.Response(
          jsonEncode({'ok': true}),
          200,
          headers: {'content-type': 'application/json'},
        );
      });
      final j = await ApiClient.get('/x');
      expect(j['ok'], true);
      expect(seen.headers['Authorization'], 'Bearer tok123');
      // GET sends jsonBody:false -> no Content-Type header
      expect(seen.headers.containsKey('Content-Type'), false);
    });

    test('no token -> no Authorization header', () async {
      late http.Request seen;
      ApiClient.httpClient = MockClient((request) async {
        seen = request as http.Request;
        return http.Response('{}', 200,
            headers: {'content-type': 'application/json'});
      });
      await ApiClient.get('/x');
      expect(seen.headers.containsKey('Authorization'), false);
    });

    test('401 -> ApiError status401 (redirect fire-and-forget)',
        () async {
      ApiClient.httpClient = MockClient((request) async =>
          http.Response(jsonEncode({'detail': 'expired'}), 401,
              headers: {'content-type': 'application/json'}));
      try {
        await ApiClient.get('/x');
        fail('should throw');
      } on ApiError catch (e) {
        expect(e.status, 401);
        //401 always maps to the session-expired UX (fixed text)
        expect(e.message, 'Session expired — please login again');
      }
    });

    test('401 ON LOGIN SCREEN -> server detail message (no redirect)',
        () async {
      final prev = RouteTracker.current;
      RouteTracker.current = AppRoutes.login;
      addTearDown(() => RouteTracker.current = prev);
      ApiClient.httpClient = MockClient((request) async => http.Response(
          jsonEncode({'detail': 'Invalid phone or password'}), 401,
          headers: {'content-type': 'application/json'}));
      try {
        await ApiClient.post('/auth/login-password', body: const {});
        fail('should throw');
      } on ApiError catch (e) {
        expect(e.status, 401);
        // The login screen must show the actual server error detail.
        expect(e.message, 'Invalid phone or password');
      }
    });

    test('500 detail mapped to ApiError.message', () async {
      ApiClient.httpClient = MockClient((request) async =>
          http.Response(jsonEncode({'detail': 'server bad'}), 500,
              headers: {'content-type': 'application/json'}));
      try {
        await ApiClient.post('/x', body: const {});
        fail('should throw');
      } on ApiError catch (e) {
        expect(e.status, 500);
        expect(e.message, 'server bad');
      }
    });

    test('network failure -> ApiError (screens catch ApiError only)',
        () async {
      ApiClient.httpClient = MockClient(
          (request) => throw const SocketException('no net'));
      try {
        await ApiClient.get('/x');
        fail('should throw');
      } on ApiError catch (e) {
        expect(e.message, 'No internet connection');
        expect(e.status, 0);
      }
    });

    test('body encoding: nested map + list + int preserved', () async {
      late http.Request seen;
      ApiClient.httpClient = MockClient((request) async {
        seen = request as http.Request;
        return http.Response('{}', 200,
            headers: {'content-type': 'application/json'});
      });
      await ApiClient.post('/x', body: {
        'bank': {'ifsc': 'SBIN'},
        'docs': ['a', 'b'],
        'salary': 100000,
      });
      final decoded = jsonDecode(seen.body) as Map<String, dynamic>;
      expect((decoded['bank'] as Map)['ifsc'], 'SBIN');
      expect(decoded['docs'], ['a', 'b']);
      expect(decoded['salary'], 100000);
    });

    test('FastAPI validation error list -> first msg', () async {
      ApiClient.httpClient = MockClient((request) async => http.Response(
            jsonEncode({
              'detail': [
                {'msg': 'field required', 'loc': ['body', 'x']}
              ]
            }),
            422,
            headers: {'content-type': 'application/json'},
          ));
      try {
        await ApiClient.post('/x', body: const {});
        fail('should throw');
      } on ApiError catch (e) {
        expect(e.status, 422);
        expect(e.message, 'field required');
      }
    });
  });

  test('money rule: rupees -> paise ×100', () {
    expect((1000 * 100).round(), 100000);
    expect((999.5 * 100).round(), 99950);
  });
}
