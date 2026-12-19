/// Attendance location pinger (Step4) — check-in ke dauran har30s
/// POST /nurse/location/update {latitude, longitude, accuracy}.
/// Rules (backend): sirf checked-in; accuracy>1000m IGNORE;20s throttle
/// server-side. Permission denial = silent skip (app par banner).
import 'dart:async';

import 'package:geolocator/geolocator.dart';

import 'package:wecare_newapp/core/network/api_client.dart';

class AttendancePinger {
  AttendancePinger._();
  static final AttendancePinger instance = AttendancePinger._();

  Timer? _timer;
  bool get isRunning => _timer != null;

  Future<void> start() async {
    if (_timer != null) return;
    // permission (best effort)
    try {
      var perm = await Geolocator.checkPermission();
      if (perm == LocationPermission.denied) {
        perm = await Geolocator.requestPermission();
      }
      if (perm == LocationPermission.denied ||
          perm == LocationPermission.deniedForever) {
        return; // app banner dikhayega
      }
    } catch (_) {
      return;
    }
    _ping(); // turant ek
    _timer = Timer.periodic(const Duration(seconds: 30), (_) => _ping());
  }

  void stop() {
    _timer?.cancel();
    _timer = null;
  }

  Future<void> _ping() async {
    try {
      final pos = await Geolocator.getCurrentPosition(
        locationSettings: const LocationSettings(
          accuracy: LocationAccuracy.best,
          timeLimit: Duration(seconds: 10),
        ),
      );
      await ApiClient.post('/nurse/location/update', body: {
        'latitude': pos.latitude,
        'longitude': pos.longitude,
        'accuracy': pos.accuracy,
      });
    } on ApiError {
      //403 (not checked-in) etc. — stop kar dena
      stop();
    } catch (_) {
      // network/gps glitch — next tick try
    }
  }
}
