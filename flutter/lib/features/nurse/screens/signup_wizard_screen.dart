/// Nurse self-signup wizard —5 steps, local draft progress, ONE POST at
/// submit + auto-login (login-password).
///
/// AADHAAR (user requirement): NO OTP logic — only **front + back photo**
/// (camera/gallery) + aadhaar number. The signature is drawn on the
/// will happen (not here).
///
/// Documents: selected files are uploaded through an authenticated endpoint
/// after account creation, then linked to the nurse profile.
import 'dart:convert';
import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/storage/token_storage.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/features/auth/services/auth_service.dart';
import 'package:wecare_newapp/features/nurse/services/nurse_service.dart';
import 'package:wecare_newapp/routes/nav.dart';

class SignupWizardScreen extends StatefulWidget {
  const SignupWizardScreen({super.key});

  @override
  State<SignupWizardScreen> createState() => _SignupWizardScreenState();
}

class _SignupWizardScreenState extends State<SignupWizardScreen> {
  static const _stepTitles = [
    'Account',
    'Profile',
    'Aadhaar',
    'Bank',
    'Documents',
    'Submit',
  ];

  final _svc = NurseService();
  final _auth = AuthService();
  final _picker = ImagePicker();

  int _step = 0;
  bool _busy = false;
  bool _accountCreated = false;
  String? _error;

  // step0 — account
  final _phone = TextEditingController();
  final _password = TextEditingController();
  final _name = TextEditingController();
  final _fatherName = TextEditingController();
  final _email = TextEditingController();

  // step1 — profile and addresses
  String _nurseType = 'GNM';
  String _gender = '';
  final _permanentAddress = TextEditingController();
  final _alternativeAddress = TextEditingController();
  String? _profilePhotoUri;

  // step2 — aadhaar (NO OTP — photo front/back)
  final _aadhaarNumber = TextEditingController();
  String? _aadhaarFrontUri;
  String? _aadhaarBackUri;

  // step3 — bank
  final _accHolder = TextEditingController();
  final _bankName = TextEditingController();
  final _branch = TextEditingController();
  final _accountNo = TextEditingController();
  final _ifsc = TextEditingController();
  final _upi = TextEditingController();

  // step4 — documents (local selection + notice)
  final Map<String, String?> _docs = {
    'qualification_docs': null,
    'experience_docs': null,
    'medical_docs': null,
    'police_docs': null,
  };
  final Map<String, String?> _docPaths = {
    'qualification_docs': null,
    'experience_docs': null,
    'medical_docs': null,
    'police_docs': null,
  };

  @override
  void initState() {
    super.initState();
    _restoreDraft();
  }

  @override
  void dispose() {
    _phone.dispose();
    _password.dispose();
    _name.dispose();
    _fatherName.dispose();
    _email.dispose();
    _permanentAddress.dispose();
    _alternativeAddress.dispose();
    _aadhaarNumber.dispose();
    _accHolder.dispose();
    _bankName.dispose();
    _branch.dispose();
    _accountNo.dispose();
    _ifsc.dispose();
    _upi.dispose();
    super.dispose();
  }

  // ------------------------------------------------------------ draft
  Future<void> _saveDraft() async {
    final p = await SharedPreferences.getInstance();
    await p.setString('signup_draft', jsonEncode({
      'phone': _phone.text,
      'name': _name.text,
      'father_name': _fatherName.text,
      'email': _email.text,
      'nurse_type': _nurseType,
      'gender': _gender,
      'permanent_address': _permanentAddress.text,
      'alternative_address': _alternativeAddress.text,
      'aadhaar_number': _aadhaarNumber.text,
      'acc_holder': _accHolder.text,
      'bank_name': _bankName.text,
      'branch': _branch.text,
      'account_no': _accountNo.text,
      'ifsc': _ifsc.text,
      'upi': _upi.text,
      'aadhaar_front': _aadhaarFrontUri,
      'aadhaar_back': _aadhaarBackUri,
      'profile_photo': _profilePhotoUri,
    }));
  }

  Future<void> _restoreDraft() async {
    final p = await SharedPreferences.getInstance();
    final raw = p.getString('signup_draft');
    if (raw == null) return;
    try {
      final j = jsonDecode(raw) as Map<String, dynamic>;
      _phone.text = j['phone']?.toString() ?? '';
      _name.text = j['name']?.toString() ?? '';
      _fatherName.text = j['father_name']?.toString() ?? '';
      _email.text = j['email']?.toString() ?? '';
      _nurseType = j['nurse_type']?.toString() ?? 'GNM';
      _gender = j['gender']?.toString() ?? '';
      _permanentAddress.text = j['permanent_address']?.toString() ?? '';
      _alternativeAddress.text = j['alternative_address']?.toString() ?? '';
      _aadhaarNumber.text = j['aadhaar_number']?.toString() ?? '';
      _accHolder.text = j['acc_holder']?.toString() ?? '';
      _bankName.text = j['bank_name']?.toString() ?? '';
      _branch.text = j['branch']?.toString() ?? '';
      _accountNo.text = j['account_no']?.toString() ?? '';
      _ifsc.text = j['ifsc']?.toString() ?? '';
      _upi.text = j['upi']?.toString() ?? '';
      _aadhaarFrontUri = j['aadhaar_front'] as String?;
      _aadhaarBackUri = j['aadhaar_back'] as String?;
      _profilePhotoUri = j['profile_photo'] as String?;
      if (mounted) setState(() {});
    } catch (_) {}
  }

  Future<void> _clearDraft() async {
    final p = await SharedPreferences.getInstance();
    await p.remove('signup_draft');
  }

  // ------------------------------------------------------------ helpers
  Future<void> _capturePhoto({
    required bool front,
  }) async {
    final source = await showModalBottomSheet<ImageSource>(
      context: context,
      builder: (c) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.photo_camera_outlined),
              title: const Text('Camera'),
              onTap: () => Navigator.pop(c, ImageSource.camera),
            ),
            ListTile(
              leading: const Icon(Icons.photo_library_outlined),
              title: const Text('Gallery'),
              onTap: () => Navigator.pop(c, ImageSource.gallery),
            ),
          ],
        ),
      ),
    );
    if (source == null) return;
    final picked = await _picker.pickImage(
      source: source,
      imageQuality: 80,
      maxWidth: 1200,
    );
    if (picked == null) return;
    final uri = await fileToDataUri(File(picked.path));
    setState(() {
      if (front) {
        _aadhaarFrontUri = uri;
      } else {
        _aadhaarBackUri = uri;
      }
    });
    _saveDraft();
  }

  Future<void> _captureProfilePhoto() async {
    final picked = await _picker.pickImage(
      source: ImageSource.camera,
      imageQuality: 80,
      maxWidth: 800,
    );
    if (picked == null) return;
    final uri = await fileToDataUri(File(picked.path));
    setState(() => _profilePhotoUri = uri);
    _saveDraft();
  }

  Future<void> _pickDoc(String key, String label) async {
    final res = await FilePicker.platform.pickFiles(type: FileType.any);
    if (res == null || res.files.isEmpty) return;
    final f = res.files.first;
    if (f.path == null) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Could not access the selected file. Please try again.')),
        );
      }
      return;
    }
    setState(() {
      _docs[key] = f.name;
      _docPaths[key] = f.path;
    });
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('$label selected: ${f.name}. It will upload securely when you submit.')),
      );
    }
  }

  // ------------------------------------------------------------ validation
  String? _validateStep() {
    switch (_step) {
      case 0:
        if (!RegExp(r'^\d{10}$').hasMatch(_phone.text.trim())) {
          return 'Enter10-digit phone number';
        }
        if (_password.text.length < 8) {
          return 'Password must be at least8 characters';
        }
        if (_name.text.trim().isEmpty) return 'Enter your name';
        return null;
      case 1:
        if (_nurseType.trim().isEmpty) return 'Select nurse type';
        return null;
      case 2:
        // AADHAAR: photo + number — NO OTP (requirement)
        if (_aadhaarFrontUri == null) return 'Aadhaar front photo lenein';
        if (_aadhaarBackUri == null) return 'Aadhaar back photo lenein';
        final num = _aadhaarNumber.text.trim();
        if (num.isNotEmpty && !RegExp(r'^\d{12}$').hasMatch(num)) {
          return 'Aadhaar number must be12 digits (or leave it empty)';
        }
        return null;
      case 3:
        if (_bankName.text.trim().isNotEmpty &&
            _accountNo.text.trim().isEmpty) {
          return 'Enter the account number (along with the bank)';
        }
        return null;
      default:
        return null;
    }
  }

  // ------------------------------------------------------------ nav
  void _next() {
    final err = _validateStep();
    if (err != null) {
      setState(() => _error = err);
      return;
    }
    setState(() {
      _error = null;
      if (_step < _stepTitles.length - 1) _step++;
    });
    _saveDraft();
  }

  void _back() {
    setState(() {
      _error = null;
      if (_step > 0) _step--;
    });
  }

  // ------------------------------------------------------------ submit
  Future<void> _submit() async {
    final err = _validateStep();
    if (err != null) {
      setState(() => _error = err);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      if (!_accountCreated) {
        await _svc.signup(
          phone: _phone.text.trim(),
          password: _password.text,
          name: _name.text.trim(),
          fatherName: _fatherName.text.trim(),
          email: _email.text.trim(),
          nurseType: _nurseType,
        );
        _accountCreated = true;
      }
      // Login first so file upload uses an authenticated nurse session.
      final t = await _auth.loginPassword(_phone.text.trim(), _password.text);
      await TokenStorage.saveSession(
        token: t.accessToken,
        role: t.user.role,
        userId: t.user.id,
      );
      final uploadedDocs = <String, List<String>>{};
      for (final entry in _docPaths.entries) {
        final path = entry.value;
        if (path == null || path.isEmpty) continue;
        final reference = await _svc.uploadDocument(File(path));
        uploadedDocs[entry.key] = [reference];
      }
      // partial data (aadhaar photos, bank, uploaded documents) — PUT se
      await _svc.updateProfile({
        if (_aadhaarFrontUri != null) 'aadhaar_front': _aadhaarFrontUri,
        if (_aadhaarBackUri != null) 'aadhaar_back': _aadhaarBackUri,
        if (_aadhaarNumber.text.trim().isNotEmpty)
          'aadhaar_number': _aadhaarNumber.text.trim(),
        if (_gender.isNotEmpty) 'gender': _gender,
        'permanent_address': _permanentAddress.text.trim(),
        'alternative_address': _alternativeAddress.text.trim(),
        if (_profilePhotoUri != null) 'profile_photo': _profilePhotoUri,
        if (_bankName.text.trim().isNotEmpty)
          'bank': {
            'account_holder_name': _accHolder.text.trim(),
            'bank_name': _bankName.text.trim(),
            'branch_name': _branch.text.trim(),
            'account_number': _accountNo.text.trim(),
            'ifsc_code': _ifsc.text.trim(),
            'upi_id': _upi.text.trim(),
          },
        ...uploadedDocs,
      });
      await _clearDraft();
      if (!mounted) return;
      setState(() => _busy = false);
      Navigator.of(context).pushNamedAndRemoveUntil(
        AppRoutes.nurseConsent,
        (r) => false,
        arguments: t,
      );
    } on ApiError catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = e.status == 409
              ? 'This phone is already registered. Please log in, or use Forgot password to set or reset your password.'
              : e.message;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = 'Signup failed — check connection and try again';
        });
      }
    }
  }

  // ------------------------------------------------------------ build
  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    return Scaffold(
      appBar: AppBar(title: const Text('Nurse signup')),
      body: SafeArea(
        child: Column(
          children: [
            // stepper
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Row(
                children: List.generate(_stepTitles.length, (i) {
                  final done = i < _step;
                  final active = i == _step;
                  return Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: Chip(
                      avatar: Icon(
                        done ? Icons.check : Icons.circle,
                        size: 14,
                        color: done
                            ? AppColors.success
                            : active
                                ? AppColors.primary
                                : AppColors.cardBorder,
                      ),
                      label: Text(
                        '${i + 1}. ${_stepTitles[i]}',
                        style: TextStyle(
                          fontSize: 12,
                          fontWeight:
                              active ? FontWeight.w700 : FontWeight.w400,
                          color: active
                              ? AppColors.primary
                              : AppColors.textSecondary,
                        ),
                      ),
                      backgroundColor: active
                          ? AppColors.primaryLight
                          : AppColors.surface,
                      side: BorderSide(
                        color: active
                            ? AppColors.primary
                            : AppColors.cardBorder,
                      ),
                    ),
                  );
                }),
              ),
            ),
            const Divider(height: 1),
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 520),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      ..._stepBody(text),
                      if (_error != null) ...[
                        const SizedBox(height: 12),
                        Text(_error!,
                            style:
                                const TextStyle(color: AppColors.danger)),
                      ],
                      const SizedBox(height: 20),
                      Row(
                        children: [
                          if (_step > 0)
                            Expanded(
                              child: OutlinedButton(
                                onPressed: _busy ? null : _back,
                                child: const Text('Back'),
                              ),
                            ),
                          if (_step > 0) const SizedBox(width: 12),
                          Expanded(
                            flex: 2,
                            child: ElevatedButton(
                              onPressed: _busy
                                  ? null
                                  : (_step == _stepTitles.length - 1
                                      ? _submit
                                      : _next),
                              child: _busy
                                  ? const SizedBox(
                                      width: 22,
                                      height: 22,
                                      child: CircularProgressIndicator(
                                          strokeWidth: 2.5,
                                          color: Colors.white),
                                    )
                                  : Text(
                                      _step == _stepTitles.length - 1
                                          ? 'Submit signup'
                                          : 'Next',
                                    ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 24),
                    ],
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  List<Widget> _stepBody(TextTheme text) {
    switch (_step) {
      case 0:
        return [
          TextField(
            controller: _phone,
            keyboardType: TextInputType.phone,
            maxLength: 10,
            decoration: const InputDecoration(
                labelText: 'Phone (login ID) *', counterText: ''),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _password,
            obscureText: true,
            decoration: const InputDecoration(
                labelText: 'Password * (min8 — OTP login also works)'),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _name,
            decoration: const InputDecoration(labelText: 'Full name *'),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _fatherName,
            decoration: const InputDecoration(labelText: 'Father / Husband name'),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _email,
            keyboardType: TextInputType.emailAddress,
            decoration: const InputDecoration(labelText: 'Email'),
          ),
        ];
      case 1:
        return [
          DropdownButtonFormField<String>(
            value: _nurseType,
            decoration: const InputDecoration(labelText: 'Nurse type *'),
            items: const [
              DropdownMenuItem(value: 'GNM', child: Text('GNM')),
              DropdownMenuItem(value: 'ANM', child: Text('ANM')),
              DropdownMenuItem(
                  value: 'CARETAKER', child: Text('Caretaker')),
              DropdownMenuItem(value: 'OTHER', child: Text('Other')),
            ],
            onChanged: (v) => setState(() => _nurseType = v ?? 'GNM'),
          ),
          const SizedBox(height: 10),
          DropdownButtonFormField<String>(
            value: _gender,
            decoration: const InputDecoration(labelText: 'Gender'),
            items: const [
              DropdownMenuItem(value: '', child: Text('Select gender')),
              DropdownMenuItem(value: 'MALE', child: Text('Male')),
              DropdownMenuItem(value: 'FEMALE', child: Text('Female')),
              DropdownMenuItem(value: 'OTHER', child: Text('Other')),
            ],
            onChanged: (value) => setState(() => _gender = value ?? ''),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _permanentAddress,
            maxLines: 2,
            decoration: const InputDecoration(labelText: 'Permanent address'),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _alternativeAddress,
            maxLines: 2,
            decoration: const InputDecoration(labelText: 'Alternative address'),
          ),
          const SizedBox(height: 14),
          OutlinedButton.icon(
            onPressed: _captureProfilePhoto,
            icon: const Icon(Icons.camera_alt_outlined),
            label: Text(_profilePhotoUri == null
                ? 'Profile photo (camera)'
                : 'Profile photo ✓ — retake'),
          ),
        ];
      case 2:
        // AADHAAR — front/back photo + number; NO OTP AT ALL
        return [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Row(
                children: [
                  const Icon(Icons.info_outline,
                      color: AppColors.secondary, size: 20),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      'Aadhaar verification: front + back photo only. '
                      'No OTP — the admin verifies it from the app.',
                      style: text.bodySmall,
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: _PhotoTile(
                  label: 'Aadhaar FRONT',
                  dataUri: _aadhaarFrontUri,
                  onTap: () => _capturePhoto(front: true),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: _PhotoTile(
                  label: 'Aadhaar BACK',
                  dataUri: _aadhaarBackUri,
                  onTap: () => _capturePhoto(front: false),
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _aadhaarNumber,
            keyboardType: TextInputType.number,
            maxLength: 12,
            decoration: const InputDecoration(
              labelText: 'Aadhaar number (optional)',
              helperText: '12 digits — you can leave it empty',
              counterText: '',
            ),
          ),
        ];
      case 3:
        return [
          TextField(
              controller: _accHolder,
              decoration:
                  const InputDecoration(labelText: 'Account holder name')),
          const SizedBox(height: 10),
          TextField(
              controller: _bankName,
              decoration: const InputDecoration(labelText: 'Bank name')),
          const SizedBox(height: 10),
          TextField(
              controller: _branch,
              decoration: const InputDecoration(labelText: 'Branch')),
          const SizedBox(height: 10),
          TextField(
              controller: _accountNo,
              decoration:
                  const InputDecoration(labelText: 'Account number')),
          const SizedBox(height: 10),
          TextField(
              controller: _ifsc,
              decoration: const InputDecoration(labelText: 'IFSC')),
          const SizedBox(height: 10),
          TextField(
              controller: _upi,
              decoration: const InputDecoration(labelText: 'UPI ID')),
        ];
      case 4:
        return [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Text(
                'Choose your qualification, experience, medical, or police '
                'documents. Files are uploaded securely after account creation '
                '(PDF, PNG, JPEG, or WebP; maximum 10 MB each).',
                style: text.bodySmall,
              ),
            ),
          ),
          const SizedBox(height: 8),
          for (final e in _docs.entries)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: OutlinedButton.icon(
                onPressed: () => _pickDoc(
                    e.key, e.key.replaceAll('_', ' ').toUpperCase()),
                icon: const Icon(Icons.attach_file),
                label: Text(
                  '${e.key.replaceAll('_', ' ')}: ${e.value ?? "choose file"}',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
            ),
        ];
      default: // submit
        return [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Review', style: text.titleMedium),
                  const SizedBox(height: 8),
                  Text('Phone: ${_phone.text}'),
                  Text('Name: ${_name.text}'),
                  Text('Nurse type: $_nurseType'),
                  Text(
                      'Aadhaar front: ${_aadhaarFrontUri != null ? "✓" : "—"}'
                      '  back: ${_aadhaarBackUri != null ? "✓" : "—"}'),
                  Text(
                      'Bank: ${_bankName.text.isEmpty ? "—" : _bankName.text}'),
                ],
              ),
            ),
          ),
          const SizedBox(height: 8),
          Text(
            'After submitting you will be auto-logged in and the consent '
            'screen will ask for your e-signature.',
            style: text.bodySmall,
          ),
        ];
    }
  }
}

class _PhotoTile extends StatelessWidget {
  const _PhotoTile({
    required this.label,
    required this.dataUri,
    required this.onTap,
  });

  final String label;
  final String? dataUri;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(14),
      child: Container(
        height: 130,
        decoration: BoxDecoration(
          color: dataUri != null
              ? AppColors.primarySoft
              : AppColors.surface,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(
            color:
                dataUri != null ? AppColors.primary : AppColors.cardBorder,
            width: 1.5,
          ),
        ),
        child: dataUri != null
            ? Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  const Icon(Icons.check_circle,
                      color: AppColors.success, size: 34),
                  const SizedBox(height: 6),
                  Text(label,
                      textAlign: TextAlign.center,
                      style: const TextStyle(fontSize: 12)),
                  Text('Tap to retake',
                      style: TextStyle(
                          fontSize: 11, color: Colors.grey.shade600)),
                ],
              )
            : Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  const Icon(Icons.add_a_photo_outlined,
                      color: AppColors.primary, size: 30),
                  const SizedBox(height: 6),
                  Text(label,
                      textAlign: TextAlign.center,
                      style: const TextStyle(fontSize: 12)),
                ],
              ),
      ),
    );
  }
}
