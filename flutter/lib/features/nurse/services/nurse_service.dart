/// Nurse API service — har call ApiClient se (spec).
/// Contracts verified against backend routes (Phase 6 step 3 + step 4).
import 'dart:convert';
import 'dart:io';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/features/nurse/models/nurse_models.dart';

class NurseService {
  // ------------------------------------------------------------ signup
  Future<void> signup({
    required String phone,
    required String password,
    required String name,
    String? fatherName,
    String? email,
    String? nurseType,
  }) async {
    await ApiClient.post('/nurse/self-signup', body: {
      'phone': phone,
      'password': password,
      'name': name,
      if (fatherName != null && fatherName.isNotEmpty) 'father_name': fatherName,
      if (email != null && email.isNotEmpty) 'email': email,
      if (nurseType != null && nurseType.isNotEmpty) 'nurse_type': nurseType,
    });
    //201 {detail, user_id} — NO token; the wizard auto-logs in after.
  }

  Future<NurseProfileMe> myProfile() async {
    final j = await ApiClient.get('/nurse/self-signup/me');
    return NurseProfileMe.fromJson(j);
  }

  /// Partial update (PUT) — wizard steps isme save hote hain.
  Future<Map<String, dynamic>> updateProfile(Map<String, dynamic> patch) =>
      ApiClient.put('/nurse/self-signup/update', body: patch);

  Future<String> uploadDocument(File file) async {
    final result = await ApiClient.uploadFile('/nurse/documents/upload', file);
    final value = result['file_url']?.toString();
    if (value == null || value.isEmpty) {
      throw ApiError('Document upload did not return a file reference');
    }
    return value;
  }

  // ------------------------------------------------------------ consent
  Future<ConsentStatus> consentStatus() async {
    final j = await ApiClient.get('/nurse/consent/status');
    return ConsentStatus.fromJson(j);
  }

  /// signature = data:image/png;base64 (drawn pad se, ≤2MB)
  Future<Map<String, dynamic>> signConsent({
    required String shiftType,
    required double dutyHours,
    required int salaryPaise,
    required String paymentMode,
    required String salaryDate,
    required bool acceptTerms,
    required bool acceptDuty,
    required bool acceptPayment,
    required String signatureDataUri,
  }) =>
      ApiClient.post('/nurse/consent/sign', body: {
        'shift_type': shiftType,
        'duty_hours': dutyHours,
        'salary': salaryPaise,
        'payment_mode': paymentMode,
        'salary_date': salaryDate,
        'accepted_terms': acceptTerms,
        'accepted_duty': acceptDuty,
        'accepted_payment': acceptPayment,
        'signature': signatureDataUri,
      });

  Future<List<int>> consentPdf() =>
      ApiClient.getBytes('/nurse/consent/pdf');

  // ------------------------------------------------------------ duty
  Future<DutyStatus> dutyStatus() async {
    final j = await ApiClient.get('/nurse/duty/status');
    return DutyStatus.fromJson(j);
  }

  Future<CurrentDuty?> currentDuty() async {
    final j = await ApiClient.get('/nurse/duty/current');
    final d = j['duty'];
    if (d is! Map) return null;
    return CurrentDuty.fromJson(d.cast<String, dynamic>());
  }

  /// NO body (server contract).
  Future<Map<String, dynamic>> checkIn() =>
      ApiClient.post('/nurse/duty/check-in');

  Future<Map<String, dynamic>> checkOut() =>
      ApiClient.post('/nurse/duty/check-out');

  // ------------------------------------------------------------ visits
  Future<List<NurseVisit>> visits() async {
    final j = await ApiClient.get('/nurse/visits');
    return ((j['visits'] as List?) ?? const [])
        .map((e) => NurseVisit.fromJson((e as Map).cast<String, dynamic>()))
        .toList();
  }

  Future<Map<String, dynamic>> startVisit({
    required String patientId,
    String? note,
  }) =>
      ApiClient.post('/nurse/visit', body: {
        'patient_id': patientId,
        if (note != null && note.isNotEmpty) 'note': note,
      });

  Future<Map<String, dynamic>> completeVisit(String visitId) =>
      ApiClient.post('/nurse/visits/$visitId/complete');

  // ------------------------------------------------------------ patients
  Future<List<PatientBrief>> patients() async {
    final j = await ApiClient.get('/nurse/patients');
    return ((j['patients'] as List?) ?? const [])
        .map((e) => PatientBrief.fromJson((e as Map).cast<String, dynamic>()))
        .toList();
  }

  Future<PatientProfileOut> patientDetail(String id) async {
    final j = await ApiClient.get('/nurse/patients/$id');
    return PatientProfileOut.fromJson(
        (j['patient'] as Map).cast<String, dynamic>());
  }

  Future<List<VitalRecord>> vitals(String patientId) async {
    final j = await ApiClient.get('/nurse/patients/$patientId/vitals');
    return _mapList(j, 'vitals', VitalRecord.fromJson);
  }

  Future<void> addVitals(String patientId, Map<String, dynamic> body) =>
      ApiClient.post('/nurse/patients/$patientId/vitals', body: body);

  Future<List<NoteRecord>> notes(String patientId) async {
    final j = await ApiClient.get('/nurse/patients/$patientId/notes');
    return _mapList(j, 'notes', NoteRecord.fromJson);
  }

  Future<void> addNote(String patientId, String content) =>
      ApiClient.post('/nurse/patients/$patientId/notes',
          body: {'content': content});

  Future<List<MedRecord>> medications(String patientId) async {
    final j = await ApiClient.get('/nurse/patients/$patientId/medications');
    return _mapList(j, 'medications', MedRecord.fromJson);
  }

  Future<void> addMedication(String patientId, Map<String, dynamic> body) =>
      ApiClient.post('/nurse/patients/$patientId/medications', body: body);

  // ------------------------------------------------------------ salary
  /// Payslip PDF (own only) — GET /api/nurse/salary/{month}/payslip.
  Future<List<int>> payslip(String month) =>
      ApiClient.getBytes('/api/nurse/salary/$month/payslip');

  Future<List<SalaryRecord>> salaries() async {
    final j = await ApiClient.get('/nurse/salary/my');
    return _mapList(j, 'salaries', SalaryRecord.fromJson);
  }

  /// amount = PAISE (UI sends ₹ ×100).
  Future<Map<String, dynamic>> advanceRequest(int amountPaise) =>
      ApiClient.post('/nurse/salary/advance-request',
          body: {'amount': amountPaise});

  // ------------------------------------------------------------ medicines
  /// Medicine master search (any logged-in role) — GET /md?q=.
  Future<List<Map<String, dynamic>>> searchMedicines(String q) async {
    final j = await ApiClient.get('/md', query: {'q': q});
    return ((j['medicines'] as List?) ?? const [])
        .map((e) => (e as Map).cast<String, dynamic>())
        .toList();
  }

  // ------------------------------------------------------------ helpers
  static List<T> _mapList<T>(
    Map<String, dynamic> j,
    String key,
    T Function(Map<String, dynamic>) from,
  ) =>
      ((j[key] as List?) ?? const [])
          .map((e) => from((e as Map).cast<String, dynamic>()))
          .toList();
}

/// File -> data URI (spec: docs/photos `data:image/...;base64,...`).
/// NOTE: server has no UPLOAD endpoint (Open Question) — PUT
/// self-signup/update accepts this format.
Future<String> fileToDataUri(File file) async {
  final bytes = await file.readAsBytes();
  final ext = file.path.split('.').last.toLowerCase();
  final mime = ext == 'png'
      ? 'image/png'
      : ext == 'heic'
          ? 'image/heic'
          : 'image/jpeg';
  return 'data:$mime;base64,${base64Encode(bytes)}';
}
