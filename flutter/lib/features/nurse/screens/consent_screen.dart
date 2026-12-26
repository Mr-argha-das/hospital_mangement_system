/// Consent — E-SIGNATURE drawn on screen (NO image upload),3 checkboxes,
/// salary ₹ → PAISE, sign → POST /nurse/consent/sign → PDF view.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/features/auth/models/auth_models.dart';
import 'package:wecare_newapp/features/auth/services/auth_service.dart';
import 'package:wecare_newapp/features/nurse/models/nurse_models.dart';
import 'package:wecare_newapp/features/nurse/services/nurse_service.dart';
import 'package:wecare_newapp/features/nurse/widgets/nurse_terms_content.dart';
import 'package:wecare_newapp/features/nurse/widgets/signature_pad.dart';
import 'package:wecare_newapp/utils/pdf_opener.dart';

class ConsentScreen extends ConsumerStatefulWidget {
  const ConsentScreen({super.key});

  @override
  ConsumerState<ConsentScreen> createState() => _ConsentScreenState();
}

class _ConsentScreenState extends ConsumerState<ConsentScreen> {
  final _svc = NurseService();
  final _padKey = GlobalKey<SignaturePadState>();

  String? _signatureDataUri;
  String _shiftType = 'DAY';
  final _dutyHours = TextEditingController(text: '8');
  final _salaryRupees = TextEditingController();
  String _paymentMode = 'BANK';
  final _salaryDate = TextEditingController();

  bool _acceptTerms = false;
  bool _acceptDuty = false;
  bool _acceptPayment = false;

  bool _loading = true;
  bool _busy = false;
  bool _showConsentForm = false;
  String _nurseTermsHtml = '';
  String? _error;
  ConsentStatus? _status;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _dutyHours.dispose();
    _salaryRupees.dispose();
    _salaryDate.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final s = await _svc.consentStatus();
      final publicSettings = s.signed
          ? null
          : await AuthService().publicSettings();
      if (!mounted) return;
      setState(() {
        _status = s;
        _nurseTermsHtml = publicSettings?.nurseConsentTermsHtml ?? '';
        _showConsentForm = false;
        _loading = false;
        if (s.signed) {
          _shiftType = s.shiftType ?? 'DAY';
          _dutyHours.text = (s.dutyHours ?? 8).toString();
          _salaryRupees.text =
              s.salary != null ? (s.salary! / 100).toStringAsFixed(0) : '';
          _paymentMode = s.paymentMode ?? 'BANK';
          _salaryDate.text = s.salaryDate ?? '';
        }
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

  Future<void> _sign() async {
    if (_signatureDataUri == null) {
      setState(() => _error = 'Please sign on the screen first');
      return;
    }
    if (!_acceptTerms || !_acceptDuty || !_acceptPayment) {
      setState(() => _error = 'Please accept all3 declarations');
      return;
    }
    final rupees = double.tryParse(_salaryRupees.text.trim());
    if (rupees == null || rupees <= 0) {
      setState(() => _error = 'Enter monthly salary (₹)');
      return;
    }
    final hours = double.tryParse(_dutyHours.text.trim());
    if (hours == null || hours <= 0) {
      setState(() => _error = 'Enter duty hours');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await _svc.signConsent(
        shiftType: _shiftType,
        dutyHours: hours,
        salaryPaise: (rupees * 100).round(), // ₹ -> PAISE (rule)
        paymentMode: _paymentMode,
        salaryDate: _salaryDate.text.trim(),
        acceptTerms: _acceptTerms,
        acceptDuty: _acceptDuty,
        acceptPayment: _acceptPayment,
        signatureDataUri: _signatureDataUri!,
      );
      if (!mounted) return;
      setState(() => _busy = false);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Consent signed')),
      );
      await _load();
    } on ApiError catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = e.message;
        });
      }
    }
  }

  Future<void> _openPdf() async {
    try {
      final bytes = await _svc.consentPdf();
      final ok = await PdfOpener.openBytes(bytes, 'consent.pdf');
      if (!ok && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Could not open PDF')),
        );
      }
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
      }
    }
  }

  Widget _buildTermsPage(TextTheme text) {
    final hasTerms = _nurseTermsHtml.trim().isNotEmpty;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(18),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Nurse consent terms', style: text.titleLarge),
                const SizedBox(height: 14),
                if (hasTerms)
                  NurseTermsContent(html: _nurseTermsHtml)
                else
                  const Text(
                    'Nurse consent terms are not published yet. Please contact the admin before signing.',
                    style: TextStyle(color: AppColors.danger),
                  ),
              ],
            ),
          ),
        ),
        if (_error != null) ...[
          const SizedBox(height: 12),
          Text(_error!, style: const TextStyle(color: AppColors.danger)),
        ],
        const SizedBox(height: 16),
        ElevatedButton.icon(
          onPressed: hasTerms && !_busy
              ? () => setState(() {
                    _showConsentForm = true;
                    _error = null;
                  })
              : null,
          icon: const Icon(Icons.arrow_forward),
          label: const Text('Continue to consent and e-signature'),
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Consent & e-signature'),
        actions: [
          if (_status?.signed == true)
            TextButton(onPressed: _openPdf, child: const Text('View PDF')),
        ],
      ),
      body: SafeArea(
        child: _loading
            ? const Center(child: CircularProgressIndicator())
            : SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 560),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      if (_status?.signed == true) ...[
                        Card(
                          child: ListTile(
                            leading: const Icon(Icons.verified,
                                color: AppColors.success),
                            title: Text(
                                'Signed ${_status!.signedAt ?? ''}'),
                            subtitle: Text(_status!.adminVerified
                                ? 'Admin verified'
                                : 'Awaiting admin verification'),
                            trailing: OutlinedButton(
                              onPressed: _openPdf,
                              child: const Text('PDF'),
                            ),
                          ),
                        ),
                        const SizedBox(height: 12),
                        const Text(
                          'Your consent is already signed. To change it, '
                          'contact the admin.',
                          style: TextStyle(color: AppColors.textSecondary),
                        ),
                      ] else if (!_showConsentForm) ...[
                        _buildTermsPage(text),
                      ] else ...[
                        Align(
                          alignment: Alignment.centerLeft,
                          child: TextButton.icon(
                            onPressed: _busy
                                ? null
                                : () => setState(() {
                                      _showConsentForm = false;
                                      _error = null;
                                    }),
                            icon: const Icon(Icons.description_outlined),
                            label: const Text('Review nurse consent terms'),
                          ),
                        ),
                        const SizedBox(height: 8),
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.all(14),
                            child: Column(
                              children: [
                                DropdownButtonFormField<String>(
                                  value: _shiftType,
                                  decoration: const InputDecoration(
                                      labelText: 'Shift'),
                                  items: const [
                                    DropdownMenuItem(
                                        value: 'DAY', child: Text('Day')),
                                    DropdownMenuItem(
                                        value: 'NIGHT', child: Text('Night')),
                                    DropdownMenuItem(
                                        value: '24_HOURS',
                                        child: Text('24 hours')),
                                  ],
                                  onChanged: (v) => setState(
                                      () => _shiftType = v ?? 'DAY'),
                                ),
                                const SizedBox(height: 10),
                                TextField(
                                  controller: _dutyHours,
                                  keyboardType: TextInputType.number,
                                  decoration: const InputDecoration(
                                      labelText: 'Duty hours per day'),
                                ),
                                const SizedBox(height: 10),
                                TextField(
                                  controller: _salaryRupees,
                                  keyboardType: TextInputType.number,
                                  decoration: const InputDecoration(
                                    labelText: 'Monthly salary (₹)',
                                    prefixText: '₹ ',
                                  ),
                                ),
                                const SizedBox(height: 10),
                                DropdownButtonFormField<String>(
                                  value: _paymentMode,
                                  decoration: const InputDecoration(
                                      labelText: 'Payment mode'),
                                  items: const [
                                    DropdownMenuItem(
                                        value: 'BANK', child: Text('Bank')),
                                    DropdownMenuItem(
                                        value: 'CASH', child: Text('Cash')),
                                    DropdownMenuItem(
                                        value: 'UPI', child: Text('UPI')),
                                  ],
                                  onChanged: (v) => setState(
                                      () => _paymentMode = v ?? 'BANK'),
                                ),
                                const SizedBox(height: 10),
                                TextField(
                                  controller: _salaryDate,
                                  decoration: const InputDecoration(
                                      labelText:
                                          'Salary date (e.g.1st of month)'),
                                ),
                              ],
                            ),
                          ),
                        ),
                        const SizedBox(height: 12),
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.all(14),
                            child: Column(
                              crossAxisAlignment:
                                  CrossAxisAlignment.start,
                              children: [
                                Text('Declarations',
                                    style: text.titleMedium),
                                CheckboxListTile(
                                  value: _acceptTerms,
                                  dense: true,
                                  contentPadding: EdgeInsets.zero,
                                  title: const Text(
                                      'I have read and understood the '
                                      'terms & conditions'),
                                  onChanged: (v) => setState(
                                      () => _acceptTerms = v ?? false),
                                ),
                                CheckboxListTile(
                                  value: _acceptDuty,
                                  dense: true,
                                  contentPadding: EdgeInsets.zero,
                                  title: const Text(
                                      'Duty hours and shifts are acceptable'),
                                  onChanged: (v) =>
                                      setState(() => _acceptDuty = v ?? false),
                                ),
                                CheckboxListTile(
                                  value: _acceptPayment,
                                  dense: true,
                                  contentPadding: EdgeInsets.zero,
                                  title: const Text(
                                      'Salary & payment mode are accepted'),
                                  onChanged: (v) => setState(
                                      () => _acceptPayment = v ?? false),
                                ),
                              ],
                            ),
                          ),
                        ),
                        const SizedBox(height: 12),
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.all(14),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text('E-signature (sign on the screen)',
                                    style: text.titleMedium),
                                const SizedBox(height: 8),
                                SignaturePad(
                                  key: _padKey,
                                  onChanged: (v) => setState(
                                      () => _signatureDataUri = v),
                                ),
                              ],
                            ),
                          ),
                        ),
                        if (_error != null) ...[
                          const SizedBox(height: 12),
                          Text(_error!,
                              style:
                                  const TextStyle(color: AppColors.danger)),
                        ],
                        const SizedBox(height: 16),
                        ElevatedButton(
                          onPressed: _busy ? null : _sign,
                          child: _busy
                              ? const SizedBox(
                                  width: 22,
                                  height: 22,
                                  child: CircularProgressIndicator(
                                      strokeWidth: 2.5,
                                      color: Colors.white),
                                )
                              : const Text('Sign consent'),
                        ),
                      ],
                      const SizedBox(height: 24),
                    ],
                  ),
                ),
              ),
      ),
    );
  }
}
