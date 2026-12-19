/// Notifications inbox (Step6) — GET /notification/my, tap→read,
/// mark-all, FCM token POST /notification/token.
import 'package:flutter/material.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/core/notifications/notification_service.dart';
import 'package:wecare_newapp/features/auth/services/auth_service.dart';
import 'package:wecare_newapp/utils/datetime_fmt.dart';

class AppNotification {
  const AppNotification({
    required this.id,
    this.title,
    this.body,
    this.isRead = false,
    this.createdAt,
  });

  final String id;
  final String? title;
  final String? body;
  final bool isRead;
  final String? createdAt;

  factory AppNotification.fromJson(Map<String, dynamic> j) =>
      AppNotification(
        id: j['id']?.toString() ?? j['_id']?.toString() ?? '',
        title: j['title'] as String?,
        body: j['body'] as String?,
        isRead: j['is_read'] as bool? ?? j['read'] as bool? ?? false,
        createdAt: j['created_at']?.toString(),
      );
}

class NotificationsInboxScreen extends StatefulWidget {
  const NotificationsInboxScreen({super.key});

  @override
  State<NotificationsInboxScreen> createState() =>
      _NotificationsInboxScreenState();
}

class _NotificationsInboxScreenState
    extends State<NotificationsInboxScreen> {
  final _auth = AuthService();
  List<AppNotification> _items = const [];
  bool _loading = true;
  String? _error;
  bool _registeringFcm = false;

  @override
  void initState() {
    super.initState();
    _load();
    _registerFcmToken();
  }

  Future<void> _registerFcmToken() async {
    setState(() => _registeringFcm = true);
    try {
      final token = await NotificationService.instance.token();
      if (token != null) {
        await _auth.postFcmToken(token);
      }
    } catch (_) {
      // FCM best-effort (device par Google services chahiye)
    } finally {
      if (mounted) setState(() => _registeringFcm = false);
    }
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final j = await ApiClient.get('/notification/my');
      final list = ((j['notifications'] as List?) ??
              (j['items'] as List?) ??
              (j['results'] as List?) ??
              const [])
          .map((e) =>
              AppNotification.fromJson((e as Map).cast<String, dynamic>()))
          .toList();
      if (mounted) {
        setState(() {
          _items = list;
          _loading = false;
        });
      }
    } on ApiError catch (e) {
      if (mounted) {
        setState(() {
          _error = e.message;
          _loading = false;
        });
      }
    }
  }

  Future<void> _markRead(AppNotification n) async {
    if (n.isRead) return;
    try {
      await ApiClient.post('/notification/${n.id}/read');
      setState(() {
        _items = [
          for (final x in _items)
            x.id == n.id
                ? AppNotification(
                    id: x.id,
                    title: x.title,
                    body: x.body,
                    isRead: true,
                    createdAt: x.createdAt,
                  )
                : x,
        ];
      });
    } on ApiError catch (_) {
      // silent
    }
  }

  Future<void> _markAllRead() async {
    try {
      await ApiClient.post('/notification/read-all');
      await _load();
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Notifications'),
        actions: [
          TextButton(
            onPressed: _markAllRead,
            child: const Text('Read all'),
          ),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(_error!),
                      const SizedBox(height: 8),
                      OutlinedButton(
                          onPressed: _load, child: const Text('Retry')),
                    ],
                  ),
                )
              : _items.isEmpty
                  ? const Center(
                      child: Text('No notifications yet'),
                    )
                  : RefreshIndicator(
                      onRefresh: _load,
                      child: ListView.separated(
                        itemCount: _items.length,
                        separatorBuilder: (_, __) =>
                            const Divider(height: 1),
                        itemBuilder: (c, i) {
                          final n = _items[i];
                          return ListTile(
                            leading: Icon(
                              n.isRead
                                  ? Icons.mark_email_read_outlined
                                  : Icons.mark_email_unread_outlined,
                              color: n.isRead
                                  ? AppColors.textSecondary
                                  : AppColors.primary,
                            ),
                            title: Text(
                              n.title ?? '(no title)',
                              style: TextStyle(
                                fontWeight: n.isRead
                                    ? FontWeight.w400
                                    : FontWeight.w700,
                              ),
                            ),
                            subtitle: Text(
                              [
                                if (n.body != null) n.body!,
                                if (n.createdAt != null)
                                  shortDateTime(n.createdAt),
                              ].join('\n'),
                              style: const TextStyle(fontSize: 12),
                            ),
                            onTap: () => _markRead(n),
                          );
                        },
                      ),
                    ),
    );
  }
}
