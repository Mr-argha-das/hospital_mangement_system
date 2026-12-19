/// SOS (Step6) —3-SECOND HOLD → POST /sos/trigger
/// {latitude, longitude, message, patient_id?}.
/// Location best-effort; permission deny ho to lat/long =0,0 nahi —
/// backend ko message bhejte hain accuracy ke bina (contract allows).
import 'package:flutter/material.dart';
import 'package:geolocator/geolocator.dart';

import 'package:wecare_newapp/core/network/api_client.dart';
import 'package:wecare_newapp/core/theme/app_theme.dart';
import 'package:wecare_newapp/core/bootstrap/role_home.dart';

class SosScreen extends StatefulWidget {
  const SosScreen({super.key});

  @override
  State<SosScreen> createState() => _SosScreenState();
}

class _SosScreenState extends State<SosScreen> {
  static const _holdDuration = Duration(seconds: 3);

  bool _holding = false;
  bool _sending = false;
  bool _sent = false;
  double _progress = 0;
  String? _error;
  DateTime? _holdStart;

  Future<void> _onHoldStart() async {
    if (_sending || _sent) return;
    setState(() {
      _holding = true;
      _progress = 0;
      _error = null;
      _holdStart = DateTime.now();
    });
    // progress ticker
    while (_holding && mounted) {
      final elapsed = DateTime.now().difference(_holdStart!);
      setState(
          () => _progress = (elapsed.inMilliseconds /
                  _holdDuration.inMilliseconds)
              .clamp(0.0, 1.0));
      if (elapsed >= _holdDuration) {
        setState(() => _holding = false);
        await _trigger();
        return;
      }
      await Future<void>.delayed(const Duration(milliseconds: 50));
    }
  }

  void _onHoldEnd() {
    if (_sent || _sending) return;
    setState(() {
      _holding = false;
      _progress = 0;
    });
  }

  Future<void> _trigger() async {
    setState(() => _sending = true);
    double? lat;
    double? lng;
    try {
      var perm = await Geolocator.checkPermission();
      if (perm == LocationPermission.denied) {
        perm = await Geolocator.requestPermission();
      }
      if (perm != LocationPermission.denied &&
          perm != LocationPermission.deniedForever) {
        final pos = await Geolocator.getCurrentPosition(
          locationSettings: const LocationSettings(
            accuracy: LocationAccuracy.high,
            timeLimit: Duration(seconds: 8),
          ),
        );
        lat = pos.latitude;
        lng = pos.longitude;
      }
    } catch (_) {
      // location optional
    }
    try {
      await ApiClient.post('/sos/trigger', body: {
        if (lat != null) 'latitude': lat,
        if (lng != null) 'longitude': lng,
        'message': 'SOS — patient needs immediate help',
      });
      if (!mounted) return;
      setState(() {
        _sending = false;
        _sent = true;
      });
    } on ApiError catch (e) {
      if (mounted) {
        setState(() {
          _sending = false;
          _error = e.message;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _sending = false;
          _error = 'SOS failed — check connection';
        });
      }
    }
  }

  void _reset() {
    setState(() {
      _sent = false;
      _progress = 0;
      _error = null;
    });
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    return RoleHomeFrame(
      title: 'SOS',
      child: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              if (_sent) ...[
                const Icon(Icons.check_circle_outline,
                    size: 72, color: AppColors.success),
                const SizedBox(height: 16),
                Text('SOS SENT', style: text.headlineMedium),
                const SizedBox(height: 8),
                const Text(
                  'Help team ko alert bhej diya gaya hai. '
                  'Apne paas rahein.',
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: 20),
                FilledButton(
                  onPressed: _reset,
                  child: const Text('Done'),
                ),
              ] else ...[
                Text('Emergency', style: text.headlineSmall),
                const SizedBox(height: 8),
                const Text(
                  '3 second TAK DABAYE RAKHEIN — SOS alert jayega',
                  textAlign: TextAlign.center,
                  style: TextStyle(color: AppColors.textSecondary),
                ),
                const SizedBox(height: 28),
                // hold button with progress
                GestureDetector(
                  onLongPressStart: (_) => _onHoldStart(),
                  onLongPressEnd: (_) => _onHoldEnd(),
                  onLongPressCancel: _onHoldEnd,
                  child: Container(
                    width: 220,
                    height: 220,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: _sent
                          ? AppColors.successSoft
                          : _holding
                              ? AppColors.danger
                              : AppColors.dangerSoft,
                      border: Border.all(
                        color: AppColors.danger,
                        width: 3,
                      ),
                    ),
                    child: Stack(
                      alignment: Alignment.center,
                      children: [
                        SizedBox(
                          width: 220,
                          height: 220,
                          child: CircularProgressIndicator(
                            value: _progress,
                            strokeWidth: 6,
                            color: Colors.white,
                            backgroundColor: Colors.transparent,
                          ),
                        ),
                        Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(
                              _sending
                                  ? Icons.hourglass_top
                                  : Icons.emergency,
                              size: 48,
                              color: _holding
                                  ? Colors.white
                                  : AppColors.danger,
                            ),
                            const SizedBox(height: 6),
                            Text(
                              _sending
                                  ? 'Sending...'
                                  : _holding
                                      ? 'Hold...'
                                      : 'HOLD3s',
                              style: TextStyle(
                                fontWeight: FontWeight.w700,
                                fontSize: 16,
                                color: _holding
                                    ? Colors.white
                                    : AppColors.danger,
                              ),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 20),
                if (_error != null)
                  Text(_error!,
                      style: const TextStyle(color: AppColors.danger)),
                TextButton(
                  onPressed: _sending ? null : _reset,
                  child: const Text('Cancel'),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
