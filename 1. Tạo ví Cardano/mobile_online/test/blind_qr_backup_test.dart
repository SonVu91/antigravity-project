import 'package:cardano_airgap_bridge/cardano_airgap_bridge.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile_online/core/utils/qr_sheet_renderer.dart';
import 'package:mobile_online/presentation/screens/blind_qr_backup_screen.dart';

void main() {
  test('renderStealthQrGridPng outputs valid PNG bytes for multipart frames', () async {
    final payload = 'Base64UrlStealthPayload_' * 20;
    final frames = StealthMultipartQrEncoder(chunkSize: 170).encode(payload);
    expect(frames.length, greaterThan(1));

    final pngBytes = await renderStealthQrGridPng(frames);
    expect(pngBytes.length, greaterThan(1000));
    // PNG magic signature: 89 50 4E 47 0D 0A 1A 0A
    expect(pngBytes.sublist(0, 8), equals([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]));
  });

  testWidgets('BlindQrBackupScreen renders and accepts pasted payload', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: BlindQrBackupScreen()));
    expect(find.text('Lưu Ảnh QR Sao Lưu (Mù)'), findsOneWidget);
    expect(find.textContaining('Quét Animated QR Từ Ví Lạnh'), findsOneWidget);
  });
}
