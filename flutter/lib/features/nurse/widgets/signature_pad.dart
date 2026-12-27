/// Finger/stylus signature pad for the nurse consent form.
/// Drawn strokes are captured from a RepaintBoundary as a PNG data URI.
import 'dart:convert';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';

import 'package:wecare_newapp/core/theme/app_theme.dart';

class SignaturePad extends StatefulWidget {
  const SignaturePad({super.key, required this.onChanged});

  /// `data:image/png;base64,...` ya null (khali).
  final ValueChanged<String?> onChanged;

  @override
  State<SignaturePad> createState() => SignaturePadState();
}

class SignaturePadState extends State<SignaturePad> {
  final _strokes = <List<Offset>>[];
  final _boundaryKey = GlobalKey();

  bool get isEmpty => _strokes.isEmpty;

  void clear() {
    setState(_strokes.clear);
    widget.onChanged(null);
  }

  /// Capture the complete visible drawing, including the white signing sheet.
  Future<String?> toDataUri() async {
    if (_strokes.isEmpty) return null;
    await WidgetsBinding.instance.endOfFrame;
    final boundary = _boundaryKey.currentContext?.findRenderObject();
    if (boundary is! RenderRepaintBoundary) return null;

    final image = await boundary.toImage(pixelRatio: 3);
    try {
      final byteData = await image.toByteData(format: ui.ImageByteFormat.png);
      if (byteData == null) return null;
      final bytes = byteData.buffer.asUint8List(
        byteData.offsetInBytes,
        byteData.lengthInBytes,
      );
      return 'data:image/png;base64,${base64Encode(bytes)}';
    } finally {
      image.dispose();
    }
  }

  void _onStart(Offset point) {
    setState(() => _strokes.add([point]));
  }

  void _onMove(Offset point) {
    if (_strokes.isEmpty) return;
    setState(() => _strokes.last.add(point));
  }

  Future<void> _onEnd() async {
    if (!mounted) return;
    setState(() {}); // Schedule a final paint before snapshotting the strokes.
    final signature = await toDataUri();
    if (mounted) widget.onChanged(signature);
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        RepaintBoundary(
          key: _boundaryKey,
          child: Container(
            height: 180,
            decoration: BoxDecoration(
              color: Colors.white,
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: AppColors.cardBorder, width: 1.5),
            ),
            child: GestureDetector(
              behavior: HitTestBehavior.opaque,
              onPanStart: (details) => _onStart(details.localPosition),
              onPanUpdate: (details) => _onMove(details.localPosition),
              onPanEnd: (_) {
                _onEnd();
              },
              child: CustomPaint(painter: _SignaturePainter(_strokes)),
            ),
          ),
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            const Text(
              'Sign above with your finger or stylus',
              style: TextStyle(fontSize: 13, color: AppColors.textSecondary),
            ),
            const Spacer(),
            TextButton.icon(
              onPressed: clear,
              icon: const Icon(Icons.clear, size: 18),
              label: const Text('Clear'),
            ),
          ],
        ),
      ],
    );
  }
}

class _SignaturePainter extends CustomPainter {
  const _SignaturePainter(this.strokes);

  final List<List<Offset>> strokes;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = AppColors.textPrimary
      ..strokeWidth = 2.5
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round
      ..style = PaintingStyle.stroke;

    for (final stroke in strokes) {
      if (stroke.isEmpty) continue;
      if (stroke.length == 1) {
        canvas.drawCircle(
          stroke.first,
          1.5,
          Paint()
            ..color = AppColors.textPrimary
            ..style = PaintingStyle.fill,
        );
        continue;
      }

      final path = Path()..moveTo(stroke.first.dx, stroke.first.dy);
      for (final point in stroke.skip(1)) {
        path.lineTo(point.dx, point.dy);
      }
      canvas.drawPath(path, paint);
    }
  }

  @override
  bool shouldRepaint(_SignaturePainter oldDelegate) => true;
}
