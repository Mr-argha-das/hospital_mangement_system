/// Payments (Step6) — Razorpay BEHIND kEnableRazorpay flag.
/// Flow: create-order → Razorpay checkout → verify-signature.
/// Flag OFF = screen sirf status dikhata hai (no payment UI).
///
/// NOTE: Razorpay keys = Open Question (kEnableRazorpay stays OFF
/// until keys are available).
import 'package:flutter/material.dart';

import 'package:wecare_newapp/config/feature_flags.dart';
import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/core/bootstrap/role_home.dart';

class PaymentsScreen extends StatefulWidget {
  const PaymentsScreen({super.key});

  @override
  State<PaymentsScreen> createState() => _PaymentsScreenState();
}

class _PaymentsScreenState extends State<PaymentsScreen> {
  List<Map<String, dynamic>> _orders = const [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    if (!kEnableRazorpay) {
      setState(() {
        _loading = false;
        _orders = const [];
      });
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final j = await ApiClient.get('/payments/my-status');
      if (!mounted) return;
      setState(() {
        _orders = ((j['orders'] as List?) ?? const [])
            .map((e) => (e as Map).cast<String, dynamic>())
            .toList();
        _loading = false;
      });
    } on ApiError catch (e) {
      if (mounted) {
        setState(() {
          _error = e.message;
          _loading = false;
        });
      }
    }
  }

  Future<void> _createOrder(String purpose) async {
    try {
      final j = await ApiClient.post('/payments/create-order', body: {
        'purpose': purpose,
      });
      final orderId = j['order_id']?.toString();
      if (!mounted) return;
      if (orderId == null) {
        ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text(j['detail']?.toString() ?? 'No order')));
        return;
      }
      // Razorpay checkout — razorpay_flutter se
      // (keys pending → this path never runs while the flag is off)
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
            content:
                Text('Order $orderId created — checkout UI pending keys')),
      );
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
    final text = Theme.of(context).textTheme;
    return RoleHomeFrame(
      title: 'Payments',
      child: _loading
          ? const Center(child: CircularProgressIndicator())
          : !kEnableRazorpay
              ? Center(
                  child: Padding(
                    padding: const EdgeInsets.all(24),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Icon(Icons.lock_outline,
                            size: 48, color: AppColors.textSecondary),
                        const SizedBox(height: 12),
                        Text('Payments disabled',
                            style: text.titleLarge),
                        const SizedBox(height: 6),
                        const Text(
                          'The Razorpay integration flag is OFF '
                          '(kEnableRazorpay=false). Once keys are available it '
                          'will be enabled.',
                          textAlign: TextAlign.center,
                          style:
                              TextStyle(color: AppColors.textSecondary),
                        ),
                      ],
                    ),
                  ),
                )
              : RefreshIndicator(
                  onRefresh: _load,
                  child: _error != null
                      ? ListView(
                          children: [
                            const SizedBox(height: 100),
                            Center(child: Text(_error!)),
                          ],
                        )
                      : ListView(
                          padding: const EdgeInsets.all(16),
                          children: [
                            Card(
                              child: ListTile(
                                leading: const Icon(
                                    Icons.account_balance_wallet_outlined),
                                title: const Text('Pay joining fee'),
                                subtitle: const Text(
                                    'Secure payment via Razorpay'),
                                trailing: const Icon(Icons.chevron_right),
                                onTap: () =>
                                    _createOrder('joining_fee'),
                              ),
                            ),
                            const SizedBox(height: 12),
                            Text('My payments', style: text.titleMedium),
                            const SizedBox(height: 6),
                            if (_orders.isEmpty)
                              const Card(
                                child: ListTile(
                                    title:
                                        Text('No payments yet')),
                              )
                            else
                              for (final o in _orders)
                                Card(
                                  child: ListTile(
                                    title: Text(
                                        o['purpose']?.toString() ??
                                            'Payment'),
                                    subtitle: Text(
                                      '${o['amount'] ?? ""} · ${o['status'] ?? ""}',
                                      style: const TextStyle(fontSize: 12),
                                    ),
                                    trailing: Chip(
                                      label: Text(
                                        o['status']?.toString() ?? '',
                                        style:
                                            const TextStyle(fontSize: 11),
                                      ),
                                    ),
                                  ),
                                ),
                          ],
                        ),
                ),
    );
  }
}
