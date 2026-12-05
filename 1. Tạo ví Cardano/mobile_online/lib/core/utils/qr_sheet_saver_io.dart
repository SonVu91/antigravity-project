import 'dart:io';
import 'dart:typed_data';

/// Lưu tệp nhị phân (ảnh PNG lưới QR hoặc tệp .dat) trên Android / Desktop
Future<String?> saveBytesFile(Uint8List bytes, String fileName, String mimeType) async {
  final safeName = fileName.replaceAll(RegExp(r'[\\/:\*\?"<>\|]'), '_').replaceAll('..', '_');

  final candidateDirs = <Directory>[
    if (Platform.isAndroid) ...[
      Directory('/storage/emulated/0/Download'),
      Directory('/sdcard/Download'),
      Directory('/storage/emulated/0/Pictures'),
      Directory('/sdcard/Pictures'),
      Directory('/storage/emulated/0/Documents'),
    ],
    Directory.current,
  ];

  for (final dir in candidateDirs) {
    try {
      if (await dir.exists()) {
        final file = File('${dir.path}${Platform.pathSeparator}$safeName');
        await file.writeAsBytes(bytes, flush: true);
        return file.path;
      }
    } catch (_) {}
  }
  return null;
}
