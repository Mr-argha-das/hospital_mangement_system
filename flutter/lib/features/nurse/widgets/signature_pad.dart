/// Drawn signature pad — screen par sign → PNG data-URI.
/// Spec: the nurse does NOT upload an IMAGE; it is drawn and saved here.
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
  final _key = GlobalKey();
  Offset? _current;

  bool get isEmpty => _strokes.isEmpty;

  void clear() {
    setState(() {
      _strokes.clear();
      _current = null;
    });
    widget.onChanged(null);
  }

  /// Strokes -> PNG data-URI (transparent background, ≤2MB easily).
  Future<String?> toDataUri() async {
    if (_strokes.isEmpty) return null;
    final boundary =
        _key.currentContext?.findRenderObject() as RenderRepaintBoundary?;
    if (boundary == null) return null;
    final ui.Image image = await boundary.toImage(pixelRatio: 3);
    final byteData = await image.toByteData(format: ui.ImageByteFormat.png);
    if (byteData == null) return null;
    return 'data:image/png;base64,${base64Encode(byteData.buffer.asUint8List())}';
  }

  void _onStart(Offset p) => setState(() {
        _current = p;
        _strokes.add([p]);
      });

  void _onMove(Offset p) => setState(() => _current = p);

  void _onEnd() {
    _current = null;
    _emit();
  }

  Future<void> _emit() async {
    widget.onChanged(await toDataUri());
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Container(
          key: _key,
          height: 180,
          decoration: BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: AppColors.cardBorder, width: 1.5),
          ),
          child: GestureDetector(
            behavior: HitTestBehavior.opaque,
            onPanStart: (d) => _onStart(d.localPosition),
            onPanUpdate: (d) => _onMove(d.localPosition),
            onPanEnd: (_) => _onEnd(),
            child: CustomPaint(painter: _SigPainter(_strokes, _current)),
          ),
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            const Text('Sign above with your finger',
                style: TextStyle(fontSize: 13, color: AppColors.textSecondary)),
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

class _SigPainter extends CustomPainter {
  _SigPainter(this.strokes, this.current);

  final List<List<Offset>> strokes;
  final Offset? current;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = AppColors.textPrimary
      ..strokeWidth = 2.5
      ..strokeCap = StrokeCap.round
      ..style = PaintingStyle.stroke;
    for (final stroke in strokes) {
      if (stroke.length == 1) {
        canvas.drawCircle(stroke.first, 1.5, paint..style = PaintingStyle.fill);
      } else {
        final path = Path()..moveTo(stroke.first.dx, stroke.first.dy);
        for (final p in stroke.skip(1)) {
          path.lineTo(p.dx, p.dy);
        }
        canvas.drawPath(path, paint);
      }
    }
    if (current != null && strokes.isNotEmpty && strokes.last.isNotEmpty) {
      final last = strokes.last;
      final path = Path()..moveTo(last.last.dx, last.last.dy);
      path.lineTo(current!.dx, current!.dy);
      canvas.drawPath(path, paint);
    }
  }

  @override
  bool shouldRepaint(_SigPainter old) => true;
}
