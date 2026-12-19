/// Payslip/PDF open — temp save + open_filex (Android7+ FileProvider
/// in-package aata hai; FileUriExposedException nahi).
import 'dart:io';

import 'package:open_filex/open_filex.dart';
import 'package:path_provider/path_provider.dart';

class PdfOpener {
  PdfOpener._();

  static Future<bool> openBytes(List<int> bytes, String filename) async {
    try {
      final dir = await getTemporaryDirectory();
      final safe = filename.replaceAll(RegExp(r'[^A-Za-z0-9._-]'), '_');
      final file = File('${dir.path}/$safe');
      await file.writeAsBytes(bytes, flush: true);
      final result = await OpenFilex.open(file.path);
      return result.type == ResultType.done;
    } catch (_) {
      return false;
    }
  }
}
