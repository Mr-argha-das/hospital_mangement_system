/// Face enrollment service — exactly6 poses via camera →
/// POST /nurse/face/enroll {images:[dataURI×6]}.
/// Raw photos stay in device session memory only; the server stores only
/// embeddings (contract).
import 'dart:convert';
import 'dart:io';

import 'package:image_picker/image_picker.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/features/nurse/models/nurse_models.dart';

///6 poses — har pose instruction (Step4 design).
class PoseInstruction {
  const PoseInstruction(this.index, this.title, this.hint);

  final int index; //1-based
  final String title;
  final String hint;
}

const kPoseInstructions = <PoseInstruction>[
  PoseInstruction(1, 'Look straight', 'Face the camera directly, neutral expression'),
  PoseInstruction(2, 'Turn left', 'Slowly turn your head slightly to the left'),
  PoseInstruction(3, 'Turn right', 'Slowly turn your head slightly to the right'),
  PoseInstruction(4, 'Look up', 'Tilt your chin up a little'),
  PoseInstruction(5, 'Look down', 'Tilt your chin down a little'),
  PoseInstruction(6, 'Smile', 'Natural smile — same light as before'),
];

class FaceEnrollService {
  final _picker = ImagePicker();

  /// Capture one pose photo (camera; quality80).
  Future<File?> capturePose() async {
    final picked = await _picker.pickImage(
      source: ImageSource.camera,
      imageQuality: 80,
      maxWidth: 900,
    );
    if (picked == null) return null;
    return File(picked.path);
  }

  /// Exactly6 files → data URIs → enroll (server min/max=6).
  Future<Map<String, dynamic>> enroll(List<File> images) async {
    if (images.length != 6) {
      throw ApiError('Exactly6 photos required');
    }
    final uris = <String>[];
    for (final f in images) {
      uris.add(await fileToDataUriLocal(f));
    }
    return ApiClient.post(
      '/nurse/face/enroll',
      body: {'images': uris},
      timeout: const Duration(seconds: 60),
    );
  }

  /// Face punch — action strictly 'in'|'out'. Response:
  /// {status, action, time, face_score, distance_m}.
  Future<Map<String, dynamic>> punch({
    required String action,
    required String imageUri,
    double? latitude,
    double? longitude,
    double? accuracy,
  }) =>
      ApiClient.post('/nurse/face/punch', body: {
        'action': action,
        'image': imageUri,
        if (latitude != null) 'latitude': latitude,
        if (longitude != null) 'longitude': longitude,
        if (accuracy != null) 'accuracy': accuracy,
      });

  Future<FaceStatus> status() async {
    final j = await ApiClient.get('/nurse/face/status');
    return FaceStatus.fromJson(j);
  }

  Future<FaceHistory> history(String month) async {
    final j = await ApiClient.get('/nurse/face/history', query: {'month': month});
    return FaceHistory.fromJson(j);
  }
}

Future<String> fileToDataUriLocal(File file) async {
  final bytes = await file.readAsBytes();
  final ext = file.path.split('.').last.toLowerCase();
  final mime = ext == 'png' ? 'image/png' : 'image/jpeg';
  return 'data:$mime;base64,${base64Encode(bytes)}';
}
