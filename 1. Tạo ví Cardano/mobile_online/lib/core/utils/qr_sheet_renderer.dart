import 'dart:typed_data';
import 'dart:ui' as ui;
import 'package:flutter/material.dart';
import 'package:qr_flutter/qr_flutter.dart';

/// Vẽ danh sách các mảnh QR ẩn danh thành 1 ảnh PNG độ phân giải cao dạng lưới (1 hoặc 2 cột).
/// - Hoàn toàn trung tính: nền trắng, viền rõ, chỉ ghi nhãn số thứ tự `1/N`, `2/N`...
/// - KHÔNG in bất kỳ chữ CARDANO / WALLET / BACKUP nào lên ảnh để an toàn tuyệt đối khi lưu lên Zalo / Google Photos.
Future<Uint8List> renderStealthQrGridPng(List<String> frames) async {
  if (frames.isEmpty) {
    throw ArgumentError('Danh sách mã QR trống.');
  }

  final int count = frames.length;
  final int cols = count == 1 ? 1 : 2;
  final int rows = (count + cols - 1) ~/ cols;

  const double outerPadding = 48.0;
  const double cellGap = 40.0;
  const double qrSize = 420.0;
  const double qrQuietZone = 24.0;
  const double labelHeight = 46.0;
  const double cellWidth = qrSize + qrQuietZone * 2;
  const double cellHeight = qrSize + qrQuietZone * 2 + labelHeight;

  final double totalWidth = outerPadding * 2 + cols * cellWidth + (cols - 1) * cellGap;
  final double totalHeight = outerPadding * 2 + rows * cellHeight + (rows - 1) * cellGap;

  final recorder = ui.PictureRecorder();
  final canvas = Canvas(recorder, Rect.fromLTWH(0, 0, totalWidth, totalHeight));

  // Nền trắng tinh khiết độ tương phản cao
  final bgPaint = Paint()..color = const Color(0xFFFFFFFF);
  canvas.drawRect(Rect.fromLTWH(0, 0, totalWidth, totalHeight), bgPaint);

  final borderPaint = Paint()
    ..color = const Color(0xFFD0D5DD)
    ..style = PaintingStyle.stroke
    ..strokeWidth = 2.0;

  for (int i = 0; i < count; i++) {
    final int row = i ~/ cols;
    final int col = i % cols;
    final double cellX = outerPadding + col * (cellWidth + cellGap);
    final double cellY = outerPadding + row * (cellHeight + cellGap);

    // Khung mảnh QR trung tính
    final rrect = RRect.fromRectAndRadius(
      Rect.fromLTWH(cellX, cellY, cellWidth, cellHeight),
      const Radius.circular(14),
    );
    canvas.drawRRect(rrect, borderPaint);

    // Vẽ mã QR
    final painter = QrPainter(
      data: frames[i],
      version: QrVersions.auto,
      errorCorrectionLevel: QrErrorCorrectLevel.M,
      gapless: true,
      eyeStyle: const QrEyeStyle(
        eyeShape: QrEyeShape.square,
        color: Color(0xFF000000),
      ),
      dataModuleStyle: const QrDataModuleStyle(
        dataModuleShape: QrDataModuleShape.square,
        color: Color(0xFF000000),
      ),
    );

    canvas.save();
    canvas.translate(cellX + qrQuietZone, cellY + qrQuietZone);
    painter.paint(canvas, const Size(qrSize, qrSize));
    canvas.restore();

    // Nhãn trung tính chỉ gồm số thứ tự (ví dụ: "1 / 4")
    final labelText = count == 1 ? '1 / 1' : '${i + 1} / $count';
    final textPainter = TextPainter(
      text: TextSpan(
        text: labelText,
        style: const TextStyle(
          color: Color(0xFF1D2939),
          fontSize: 22,
          fontWeight: FontWeight.w700,
          letterSpacing: 1.0,
        ),
      ),
      textDirection: TextDirection.ltr,
    )..layout(maxWidth: cellWidth);

    final double textX = cellX + (cellWidth - textPainter.width) / 2;
    final double textY = cellY + qrQuietZone * 2 + qrSize + (labelHeight - textPainter.height) / 2 - 4;
    textPainter.paint(canvas, Offset(textX, textY));
  }

  final picture = recorder.endRecording();
  final image = await picture.toImage(totalWidth.ceil(), totalHeight.ceil());
  final byteData = await image.toByteData(format: ui.ImageByteFormat.png);
  image.dispose();

  if (byteData == null) {
    throw StateError('Không thể kết xuất ảnh PNG mã QR.');
  }
  return byteData.buffer.asUint8List();
}
