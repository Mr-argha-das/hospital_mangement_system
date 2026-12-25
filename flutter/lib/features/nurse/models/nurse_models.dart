/// Nurse domain models — backend contracts se verified (openapi + routes).
/// Money = INTEGER PAISE (₹1000 =100000) — UI me /100.
library;

// ---------------------------------------------------------------- profile
class NurseProfileMe {
  const NurseProfileMe({
    required this.userId,
    required this.phone,
    this.name,
    this.fatherName,
    this.email,
    this.nurseType,
    this.gender,
    this.permanentAddress,
    this.alternativeAddress,
    this.aadhaarFront,
    this.aadhaarBack,
    this.aadhaarNumber, // server MASKED (last4)
    this.aadhaarVerified = false,
    this.qualificationDocs = const [],
    this.experienceDocs = const [],
    this.medicalDocs = const [],
    this.policeDocs = const [],
    this.profilePhoto,
    this.digitalSignatureVerify = false,
    this.verificationStatus = 'PENDING',
    this.policeVerificationStatus = 'PENDING',
    this.bank,
    this.createdAt,
  });

  final String userId;
  final String phone;
  final String? name;
  final String? fatherName;
  final String? email;
  final String? nurseType;
  final String? gender;
  final String? permanentAddress;
  final String? alternativeAddress;
  final String? aadhaarFront;
  final String? aadhaarBack;
  final String? aadhaarNumber;
  final bool aadhaarVerified;
  final List<String> qualificationDocs;
  final List<String> experienceDocs;
  final List<String> medicalDocs;
  final List<String> policeDocs;
  final String? profilePhoto;
  final bool digitalSignatureVerify;
  final String verificationStatus;
  final String policeVerificationStatus;
  final Map<String, dynamic>? bank;
  final String? createdAt;

  factory NurseProfileMe.fromJson(Map<String, dynamic> j) => NurseProfileMe(
        userId: j['user_id']?.toString() ?? '',
        phone: j['phone']?.toString() ?? '',
        name: j['name'] as String?,
        fatherName: j['father_name'] as String?,
        email: j['email'] as String?,
        nurseType: j['nurse_type'] as String?,
        gender: j['gender'] as String?,
        permanentAddress: j['permanent_address'] as String?,
        alternativeAddress: j['alternative_address'] as String?,
        aadhaarFront: j['aadhaar_front'] as String?,
        aadhaarBack: j['aadhaar_back'] as String?,
        aadhaarNumber: j['aadhaar_number'] as String?,
        aadhaarVerified: j['aadhaar_verified'] as bool? ?? false,
        qualificationDocs: _strList(j['qualification_docs']),
        experienceDocs: _strList(j['experience_docs']),
        medicalDocs: _strList(j['medical_docs']),
        policeDocs: _strList(j['police_docs']),
        profilePhoto: j['profile_photo'] as String?,
        digitalSignatureVerify:
            j['digital_signature_verify'] as bool? ?? false,
        verificationStatus:
            j['verification_status']?.toString() ?? 'PENDING',
        policeVerificationStatus:
            j['police_verification_status']?.toString() ?? 'PENDING',
        bank: (j['bank'] as Map?)?.cast<String, dynamic>(),
        createdAt: j['created_at']?.toString(),
      );
}

// ---------------------------------------------------------------- duty
class DutyStatus {
  const DutyStatus({
    required this.hasActiveDuty,
    required this.checkedIn,
    this.checkIn,
    this.checkOut,
    this.dutyId,
  });

  final bool hasActiveDuty;
  final bool checkedIn;
  final String? checkIn;
  final String? checkOut;
  final String? dutyId;

  factory DutyStatus.fromJson(Map<String, dynamic> j) => DutyStatus(
        hasActiveDuty: j['has_active_duty'] as bool? ?? false,
        checkedIn: j['checked_in'] as bool? ?? false,
        checkIn: j['check_in']?.toString(),
        checkOut: j['check_out']?.toString(),
        dutyId: j['duty_id']?.toString(),
      );
}

class CurrentDuty {
  const CurrentDuty({
    required this.dutyId,
    required this.patientId,
    this.patientName,
    this.dutyType,
    this.shift,
    this.careRole,
    this.ward,
    this.roomNo,
    this.address,
    this.dutyStart,
    this.dutyEnd,
  });

  final String dutyId;
  final String patientId;
  final String? patientName;
  final String? dutyType;
  final String? shift;
  final String? careRole;
  final String? ward;
  final String? roomNo;
  final String? address;
  final String? dutyStart;
  final String? dutyEnd;

  factory CurrentDuty.fromJson(Map<String, dynamic> j) => CurrentDuty(
        dutyId: j['duty_id']?.toString() ?? '',
        patientId: j['patient_id']?.toString() ?? '',
        patientName: j['patient_name'] as String?,
        dutyType: j['duty_type'] as String?,
        shift: j['shift'] as String?,
        careRole: j['care_role'] as String?,
        ward: j['ward'] as String?,
        roomNo: j['room_no'] as String?,
        address: j['address'] as String?,
        dutyStart: j['duty_start']?.toString(),
        dutyEnd: j['duty_end']?.toString(),
      );
}

// ---------------------------------------------------------------- consent
class ConsentStatus {
  const ConsentStatus({
    required this.exists,
    required this.signed,
    required this.adminVerified,
    this.signedAt,
    this.shiftType,
    this.dutyHours,
    this.salary,
    this.paymentMode,
    this.salaryDate,
  });

  final bool exists;
  final bool signed;
  final bool adminVerified;
  final String? signedAt;
  final String? shiftType;
  final double? dutyHours;
  final int? salary; // PAISE
  final String? paymentMode;
  final String? salaryDate;

  factory ConsentStatus.fromJson(Map<String, dynamic> j) => ConsentStatus(
        exists: j['exists'] as bool? ?? false,
        signed: j['signed'] as bool? ?? false,
        adminVerified: j['admin_verified'] as bool? ?? false,
        signedAt: j['signed_at']?.toString(),
        shiftType: j['shift_type'] as String?,
        dutyHours: (j['duty_hours'] as num?)?.toDouble(),
        salary: (j['salary'] as num?)?.toInt(),
        paymentMode: j['payment_mode'] as String?,
        salaryDate: j['salary_date'] as String?,
      );
}

// ---------------------------------------------------------------- visits
class NurseVisit {
  const NurseVisit({
    required this.id,
    required this.patientId,
    this.patientName,
    this.status = 'ACTIVE',
    this.note,
    this.startedAt,
    this.completedAt,
  });

  final String id;
  final String patientId;
  final String? patientName;
  final String status;
  final String? note;
  final String? startedAt;
  final String? completedAt;

  factory NurseVisit.fromJson(Map<String, dynamic> j) => NurseVisit(
        id: j['id']?.toString() ?? '',
        patientId: j['patient_id']?.toString() ?? '',
        patientName: j['patient_name'] as String?,
        status: j['status']?.toString() ?? 'ACTIVE',
        note: j['note'] as String?,
        startedAt: j['started_at']?.toString(),
        completedAt: j['completed_at']?.toString(),
      );
}

// ---------------------------------------------------------------- patients
class PatientBrief {
  const PatientBrief({
    required this.patientId,
    this.name,
    this.age,
    this.gender,
    this.diagnosis,
  });

  final String patientId;
  final String? name;
  final double? age;
  final String? gender;
  final String? diagnosis;

  factory PatientBrief.fromJson(Map<String, dynamic> j) => PatientBrief(
        patientId: j['patient_id']?.toString() ?? '',
        name: j['name'] as String?,
        age: (j['age'] as num?)?.toDouble(),
        gender: j['gender'] as String?,
        diagnosis: j['diagnosis'] as String?,
      );
}

class PatientProfileOut {
  const PatientProfileOut({
    required this.patientId,
    this.name,
    this.age,
    this.gender,
    this.address,
    this.diagnosis,
    this.createdAt,
    this.updatedAt,
  });

  final String patientId;
  final String? name;
  final double? age;
  final String? gender;
  final String? address;
  final String? diagnosis;
  final String? createdAt;
  final String? updatedAt;

  factory PatientProfileOut.fromJson(Map<String, dynamic> j) =>
      PatientProfileOut(
        patientId: j['patient_id']?.toString() ?? '',
        name: j['name'] as String?,
        age: (j['age'] as num?)?.toDouble(),
        gender: j['gender'] as String?,
        address: j['address'] as String?,
        diagnosis: j['diagnosis'] as String?,
        createdAt: j['created_at']?.toString(),
        updatedAt: j['updated_at']?.toString(),
      );
}

class VitalRecord {
  const VitalRecord({
    required this.id,
    this.bp,
    this.pulse,
    this.temperature,
    this.spo2,
    this.rbs,
    this.other,
    this.recordedAt,
  });

  final String id;
  final String? bp;
  final double? pulse;
  final double? temperature;
  final double? spo2;
  final double? rbs;
  final String? other;
  final String? recordedAt;

  factory VitalRecord.fromJson(Map<String, dynamic> j) => VitalRecord(
        id: j['id']?.toString() ?? '',
        bp: j['bp'] as String?,
        pulse: (j['pulse'] as num?)?.toDouble(),
        temperature: (j['temperature'] as num?)?.toDouble(),
        spo2: (j['spo2'] as num?)?.toDouble(),
        rbs: (j['rbs'] as num?)?.toDouble(),
        other: j['other'] as String?,
        recordedAt: j['recorded_at']?.toString(),
      );
}

class NoteRecord {
  const NoteRecord({
    required this.id,
    this.content,
    this.recordedAt,
  });

  final String id;
  final String? content;
  final String? recordedAt;

  factory NoteRecord.fromJson(Map<String, dynamic> j) => NoteRecord(
        id: j['id']?.toString() ?? '',
        content: j['content'] as String?,
        recordedAt: j['recorded_at']?.toString(),
      );
}

class MedRecord {
  const MedRecord({
    required this.id,
    this.medicineName,
    this.dosage,
    this.frequency,
    this.notes,
    this.createdAt,
  });

  final String id;
  final String? medicineName;
  final String? dosage;
  final String? frequency;
  final String? notes;
  final String? createdAt;

  factory MedRecord.fromJson(Map<String, dynamic> j) => MedRecord(
        id: j['id']?.toString() ?? '',
        medicineName: j['medicine_name'] as String?,
        dosage: j['dosage'] as String?,
        frequency: j['frequency'] as String?,
        notes: j['notes'] as String?,
        createdAt: j['created_at']?.toString(),
      );
}

// ---------------------------------------------------------------- salary
class SalaryRecord {
  const SalaryRecord({
    required this.id,
    required this.month,
    this.base = 0,
    this.advance = 0,
    this.deductions = 0,
    this.net = 0,
    this.status = 'PENDING',
  });

  final String id;
  final String month; // YYYY-MM
  final int base; // PAISE
  final int advance;
  final int deductions;
  final int net;
  final String status;

  factory SalaryRecord.fromJson(Map<String, dynamic> j) => SalaryRecord(
        id: j['id']?.toString() ?? '',
        month: j['month']?.toString() ?? '',
        base: (j['base'] as num?)?.toInt() ?? 0,
        advance: (j['advance'] as num?)?.toInt() ?? 0,
        deductions: (j['deductions'] as num?)?.toInt() ?? 0,
        net: (j['net'] as num?)?.toInt() ?? 0,
        status: j['status']?.toString() ?? 'PENDING',
      );
}

// ---------------------------------------------------------------- face
class FaceStatus {
  const FaceStatus({
    required this.enrolled,
    this.enrolledAt,
    this.poses = 0,
  });

  final bool enrolled;
  final String? enrolledAt;
  final int poses;

  factory FaceStatus.fromJson(Map<String, dynamic> j) => FaceStatus(
        enrolled: j['enrolled'] as bool? ?? false,
        enrolledAt: j['enrolled_at']?.toString(),
        poses: (j['poses'] as num?)?.toInt() ?? 0,
      );
}

class FaceHistoryRecord {
  const FaceHistoryRecord({
    required this.date,
    this.punchInAt,
    this.punchOutAt,
    this.method,
    this.faceScore,
    this.address,
  });

  final String date;
  final String? punchInAt;
  final String? punchOutAt;
  final String? method;
  final double? faceScore;
  final String? address;

  factory FaceHistoryRecord.fromJson(Map<String, dynamic> j) =>
      FaceHistoryRecord(
        date: j['date']?.toString() ?? '',
        punchInAt: j['punch_in_at']?.toString(),
        punchOutAt: j['punch_out_at']?.toString(),
        method: j['method']?.toString(),
        faceScore: (j['face_score'] as num?)?.toDouble(),
        address: j['address'] as String?,
      );
}

class FaceHistory {
  const FaceHistory({required this.month, this.records = const [], this.summary = const {}});

  final String month;
  final List<FaceHistoryRecord> records;
  final Map<String, dynamic> summary;

  factory FaceHistory.fromJson(Map<String, dynamic> j) => FaceHistory(
        month: j['month']?.toString() ?? '',
        records: ((j['records'] as List?) ?? const [])
            .map((e) => FaceHistoryRecord.fromJson(
                (e as Map).cast<String, dynamic>()))
            .toList(),
        summary: (j['summary'] as Map?)?.cast<String, dynamic>() ?? const {},
      );
}

List<String> _strList(Object? v) =>
    ((v as List?) ?? const []).map((e) => '$e').toList();
