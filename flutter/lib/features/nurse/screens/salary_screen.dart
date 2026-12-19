/// Salary — records (PAISE → ₹ display ÷100) + advance request
/// (₹ → PAISE ×100) (Phase5 spec).
import 'package:flutter/material.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/features/nurse/models/nurse_models.dart';
import 'package:wecare_newapp/features/nurse/services/nurse_service.dart';
import 'package:wecare_newapp/utils/pdf_opener.dart';

String paiseToRupees(num paise) {
  final r = paise / 100;
  return r == r.roundToDouble()
      ? '₹${r.round()}'
      : '₹${r.toStringAsFixed(2)}';
}

class SalaryScreen extends StatefulWidget {
  const SalaryScreen({super.key});

  @override
  State<SalaryScreen> createState() => _SalaryScreenState();
}

class _SalaryScreenState extends State<SalaryScreen> {
  final _svc = NurseService();
  List<SalaryRecord> _items = const [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final list = await _svc.salaries();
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

  Future<void> _requestAdvance() async {
    final ctrl = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Advance request'),
        content: TextField(
          controller: ctrl,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(
            labelText: 'Amount (₹)',
            prefixText: '₹ ',
          ),
        ),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(c, false),
              child: const Text('Cancel')),
          FilledButton(
              onPressed: () => Navigator.pop(c, true),
              child: const Text('Request')),
        ],
      ),
    );
    if (ok != true) return;
    final rupees = double.tryParse(ctrl.text.trim());
    if (rupees == null || rupees <= 0) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Enter a valid amount')),
      );
      return;
    }
    try {
      // ₹ → PAISE (×100) — Phase5 rule
      await _svc.advanceRequest((rupees * 100).round());
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Advance requested')),
        );
      }
      await _load();
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  Future<void> _openPayslip(String month) async {
    try {
      final bytes = await _svc.payslip(month);
      final ok = await PdfOpener.openBytes(bytes, 'payslip-$month.pdf');
      if (!ok && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Could not open payslip PDF')));
      }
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
      appBar: AppBar(title: const Text('Salary')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _requestAdvance,
        icon: const Icon(Icons.request_quote_outlined),
        label: const Text('Advance'),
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
                  ? const Center(child: Text('No salary records yet'))
                  : RefreshIndicator(
                      onRefresh: _load,
                      child: ListView.separated(
                        padding: const EdgeInsets.only(bottom: 80),
                        itemCount: _items.length,
                        separatorBuilder: (_, __) =>
                            const Divider(height: 1),
                        itemBuilder: (c, i) {
                          final s = _items[i];
                          return ListTile(
                            title: Text('${s.month} — ${paiseToRupees(s.net)}'),
                            subtitle: Text(
                              'Base ${paiseToRupees(s.base)} · '
                              'Advance ${paiseToRupees(s.advance)} · '
                              'Deductions ${paiseToRupees(s.deductions)}',
                              style: const TextStyle(fontSize: 12),
                            ),
                            trailing: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Chip(
                                  label: Text(s.status,
                                      style: const TextStyle(fontSize: 11)),
                                  backgroundColor: s.status == 'PAID'
                                      ? AppColors.successSoft
                                      : AppColors.warningSoft,
                                ),
                                IconButton(
                                  tooltip: 'Payslip PDF',
                                  icon: const Icon(
                                      Icons.picture_as_pdf_outlined,
                                      size: 20),
                                  onPressed: () =>
                                      _openPayslip(s.month),
                                ),
                              ],
                            ),
                          );
                        },
                      ),
                    ),
    );
  }
}
