/// Push notifications: FCM token -> POST /notification/token,
/// foreground messages -> local notification tap -> inbox route.
import 'dart:convert';

import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/material.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/routes/nav.dart';

class NotificationService {
  NotificationService._();

  static final NotificationService instance = NotificationService._();

  final _local = FlutterLocalNotificationsPlugin();

  Future<void> init() async {
    const settings = InitializationSettings(
      android: AndroidInitializationSettings('@mipmap/ic_launcher'),
      iOS: DarwinInitializationSettings(),
    );
    await _local.initialize(
      settings,
      onDidReceiveNotificationResponse: (resp) {
        final nav = navigatorKey.currentState;
        if (nav != null) {
          nav.pushNamed(AppRoutes.notifications);
        }
      },
    );

    final messaging = FirebaseMessaging.instance;
    await messaging.requestPermission();

    final token = await messaging.getToken();
    if (token != null) await _registerToken(token);
    messaging.onTokenRefresh.listen(_registerToken);

    FirebaseMessaging.onMessage.listen((msg) {
      final title = msg.notification?.title ?? 'WeCare';
      final body = msg.notification?.body ?? '';
      show(title, body);
    });
    FirebaseMessaging.onMessageOpenedApp.listen((_) {
      final nav = navigatorKey.currentState;
      if (nav != null) nav.pushNamed(AppRoutes.notifications);
    });
  }

  Future<void> _registerToken(String token) async {
    try {
      await ApiClient.post('/notification/token', body: {'token': token});
    } catch (_) {
      // token register fail — agle launch par retry (onTokenRefresh)
    }
  }

  /// Current FCM token (registered when the inbox opens post-login — at init
  /// there is no auth at init time, so that POST used to get401).
  Future<String?> token() async {
    try {
      return await FirebaseMessaging.instance.getToken();
    } catch (_) {
      return null; // no Google services on this device
    }
  }

  Future<void> show(String title, String body) async {
    await _local.show(
      DateTime.now().millisecondsSinceEpoch ~/ 1000,
      title,
      body,
      const NotificationDetails(
        android: AndroidNotificationDetails(
          'wecare_main',
          'WeCare notifications',
          channelDescription: 'App + duty alerts',
          importance: Importance.high,
          priority: Priority.high,
        ),
        iOS: DarwinNotificationDetails(),
      ),
      payload: jsonEncode({'route': AppRoutes.notifications}),
    );
  }
}
