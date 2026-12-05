import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';
import 'package:cardano_airgap_bridge/cardano_airgap_bridge.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:qr_flutter/qr_flutter.dart';
import '../../core/qr/qr_scanner_helper.dart';
import '../../core/theme/hot_theme.dart';
import '../../core/utils/qr_sheet_renderer.dart';
import '../../core/utils/qr_sheet_saver.dart';

/// Tiện ích Lưu Ảnh QR Sao Lưu (Zero-Knowledge / Mù hoàn toàn):
/// - Quét gom Animated QR nhiều mảnh từ Ví Lạnh (KHÔNG hỏi mật khẩu, KHÔNG giải mã).
/// - Kết xuất ảnh PNG độ phân giải cao chứa lưới các mã QR trung tính (không chữ Cardano) để tải lên Zalo / Google Photos / Drive.
/// - Lưu tệp `.dat` hoặc phát lại Animated QR (3.5 FPS) để Ví Lạnh quét khôi phục bất kỳ lúc nào.
class BlindQrBackupScreen extends StatefulWidget {
  const BlindQrBackupScreen({super.key});

  @override
  State<BlindQrBackupScreen> createState() => _BlindQrBackupScreenState();
}

class _BlindQrBackupScreenState extends State<BlindQrBackupScreen> {
  final TextEditingController _inputCtrl = TextEditingController();
  final StealthMultipartQrDecoder _decoder = StealthMultipartQrDecoder();

  String? _assembledPayload;
  List<String> _qrFrames = [];
  Uint8List? _renderedPngBytes;
  bool _isRenderingPng = false;
  bool _isPlayingReplay = false;
  int _replayIndex = 0;
  Timer? _replayTimer;
  String? _statusMessage;

  @override
  void dispose() {
    _replayTimer?.cancel();
    _inputCtrl.dispose();
    super.dispose();
  }

  static String _timestampSuffix() {
    final now = DateTime.now();
    final yyyy = now.year.toString().padLeft(4, '0');
    final mm = now.month.toString().padLeft(2, '0');
    final dd = now.day.toString().padLeft(2, '0');
    final hh = now.hour.toString().padLeft(2, '0');
    final min = now.minute.toString().padLeft(2, '0');
    final ss = now.second.toString().padLeft(2, '0');
    return '${yyyy}${mm}${dd}_${hh}${min}${ss}';
  }

  void _applyPayload(String rawPayload, {String? sourceNote}) {
    final assembled = StealthMultipartQrDecoder.tryAssembleFromText(rawPayload) ?? rawPayload.trim();
    if (assembled.isEmpty) return;

    final encoder = StealthMultipartQrEncoder(chunkSize: 170);
    final frames = encoder.encode(assembled, forceMultipart: assembled.length > 170);

    _replayTimer?.cancel();
    setState(() {
      _assembledPayload = assembled;
      _qrFrames = frames.isNotEmpty ? frames : [assembled];
      _renderedPngBytes = null;
      _replayIndex = 0;
      _isPlayingReplay = _qrFrames.length > 1;
      _statusMessage = sourceNote ?? 'Đã nạp dữ liệu (${assembled.length} ký tự · ${_qrFrames.length} mảnh QR)';
    });
    _startOrStopReplayTimer();
  }

  void _startOrStopReplayTimer() {
    _replayTimer?.cancel();
    if (_isPlayingReplay && _qrFrames.length > 1) {
      _replayTimer = Timer.periodic(const Duration(milliseconds: 285), (_) {
        if (mounted) {
          setState(() {
            _replayIndex = (_replayIndex + 1) % _qrFrames.length;
          });
        }
      });
    }
  }

  void _startScanFromColdWallet() {
    _decoder.reset();
    WebQrScannerBridge.startLiveCamera(
      (scannedText) {
        final assembled = _decoder.feed(scannedText);
        if (_decoder.totalCount > 1) {
          WebQrScannerBridge.updateMultipartProgress(
            _decoder.receivedCount,
            _decoder.totalCount,
          );
        }
        if (assembled != null) {
          WebQrScannerBridge.stopLiveCamera();
          _inputCtrl.text = assembled;
          _applyPayload(
            assembled,
            sourceNote: _decoder.totalCount > 1
                ? 'Đã gom đủ ${_decoder.totalCount}/${_decoder.totalCount} mảnh QR từ Ví Lạnh!'
                : 'Đã quét xong mã QR từ Ví Lạnh!',
          );
        }
      },
      onError: (err) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(backgroundColor: Colors.red.shade800, content: Text('Lỗi Camera QR: $err')),
          );
        }
      },
    );
  }

  Future<void> _generateAndSavePng() async {
    if (_qrFrames.isEmpty) return;
    setState(() => _isRenderingPng = true);
    try {
      final pngBytes = await renderStealthQrGridPng(_qrFrames);
      final fileName = 'archive_${_timestampSuffix()}.png';
      final savedPath = await saveBytesFile(pngBytes, fileName, 'image/png');
      if (mounted) {
        setState(() {
          _renderedPngBytes = pngBytes;
          _isRenderingPng = false;
        });
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            backgroundColor: Colors.green.shade800,
            content: Text(
              savedPath != null
                  ? 'Đã lưu ảnh lưới QR trung tính: $savedPath'
                  : 'Đã tạo ảnh lưới QR (xem trước bên dưới).',
            ),
          ),
        );
      }
    } catch (e) {
      if (mounted) {
        setState(() => _isRenderingPng = false);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(backgroundColor: Colors.red.shade800, content: Text('Lỗi tạo ảnh PNG: $e')),
        );
      }
    }
  }

  Future<void> _saveDatFile() async {
    if (_assembledPayload == null || _assembledPayload!.isEmpty) return;
    final fileName = 'archive_${_timestampSuffix()}.dat';
    final bytes = Uint8List.fromList(utf8.encode(_assembledPayload!));
    final savedPath = await saveBytesFile(bytes, fileName, 'application/octet-stream');
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          backgroundColor: Colors.green.shade800,
          content: Text(
            savedPath != null
                ? 'Đã lưu tệp sao lưu trung tính: $savedPath'
                : 'Không thể lưu tệp trên thiết bị này.',
          ),
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Lưu Ảnh QR Sao Lưu (Mù)'),
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: Colors.blue.withOpacity(0.1),
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: Colors.blue.withOpacity(0.35)),
              ),
              child: const Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(Icons.visibility_off_outlined, color: Colors.lightBlueAccent, size: 20),
                  SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      'Tiện ích hoạt động hoàn toàn mù (Zero-Knowledge): KHÔNG yêu cầu mật khẩu, KHÔNG đọc được dữ liệu bên trong. Dùng để gom Animated QR từ Ví Lạnh rồi lưu thành 1 ảnh PNG trung tính (không chữ Cardano) cất lên Zalo / Google Photos, hoặc phát lại Animated QR khi cần khôi phục.',
                      style: TextStyle(fontSize: 12, color: Colors.white70, height: 1.4),
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 14),

            // Nút Quét Animated QR từ Ví Lạnh
            ElevatedButton.icon(
              style: ElevatedButton.styleFrom(
                backgroundColor: HotTheme.accent,
                foregroundColor: Colors.black,
                padding: const EdgeInsets.symmetric(vertical: 14),
                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
              ),
              icon: const Icon(Icons.qr_code_scanner_rounded, size: 22),
              label: const Text(
                '📷 Quét Animated QR Từ Ví Lạnh',
                style: TextStyle(fontWeight: FontWeight.bold, fontSize: 14),
              ),
              onPressed: _startScanFromColdWallet,
            ),
            const SizedBox(height: 12),

            // Ô dán chuỗi đã lưu (để tạo lại ảnh PNG hoặc phát lại Animated QR cho Cold Wallet quét)
            TextField(
              controller: _inputCtrl,
              maxLines: 3,
              autocorrect: false,
              enableSuggestions: false,
              enableIMEPersonalizedLearning: false,
              style: const TextStyle(fontSize: 12, fontFamily: 'monospace'),
              decoration: InputDecoration(
                labelText: 'Hoặc dán chuỗi mã hóa (.dat / các mảnh 1/N:...) để tạo ảnh / phát lại QR',
                border: OutlineInputBorder(borderRadius: BorderRadius.circular(10)),
                isDense: true,
                suffixIcon: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    IconButton(
                      tooltip: 'Dán từ bộ nhớ tạm',
                      icon: const Icon(Icons.paste_rounded, color: HotTheme.accent),
                      onPressed: () async {
                        final clip = await Clipboard.getData(Clipboard.kTextPlain);
                        final text = clip?.text?.trim();
                        if (text != null && text.isNotEmpty) {
                          _inputCtrl.text = text;
                          _applyPayload(text);
                        }
                      },
                    ),
                    IconButton(
                      tooltip: 'Nạp chuỗi',
                      icon: const Icon(Icons.check_circle_outline, color: Colors.greenAccent),
                      onPressed: () {
                        if (_inputCtrl.text.trim().isNotEmpty) {
                          _applyPayload(_inputCtrl.text.trim());
                        }
                      },
                    ),
                  ],
                ),
              ),
            ),

            if (_statusMessage != null) ...[
              const SizedBox(height: 12),
              Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Colors.green.withOpacity(0.12),
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(color: Colors.green.withOpacity(0.5)),
                ),
                child: Row(
                  children: [
                    const Icon(Icons.check_circle, color: Colors.greenAccent, size: 18),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        _statusMessage!,
                        style: const TextStyle(fontSize: 12, color: Colors.greenAccent, fontWeight: FontWeight.w600),
                      ),
                    ),
                  ],
                ),
              ),
            ],

            if (_assembledPayload != null && _qrFrames.isNotEmpty) ...[
              const SizedBox(height: 16),
              // Nhóm nút Lưu Ảnh PNG / Lưu .dat / Copy
              ElevatedButton.icon(
                style: ElevatedButton.styleFrom(
                  backgroundColor: Colors.teal.shade600,
                  foregroundColor: Colors.white,
                  padding: const EdgeInsets.symmetric(vertical: 13),
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                ),
                icon: _isRenderingPng
                    ? const SizedBox(
                        width: 18,
                        height: 18,
                        child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                      )
                    : const Icon(Icons.image_outlined, size: 22),
                label: Text(
                  _isRenderingPng
                      ? 'Đang vẽ ảnh PNG lưới QR...'
                      : '🖼️ Lưu Ảnh PNG Lưới ${_qrFrames.length} Mã QR (Zalo / Google Photos)',
                  style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 13),
                ),
                onPressed: _isRenderingPng ? null : _generateAndSavePng,
              ),
              const SizedBox(height: 8),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton.icon(
                      icon: const Icon(Icons.save_alt, size: 18),
                      label: const Text('Lưu tệp .dat', style: TextStyle(fontSize: 12.5)),
                      onPressed: _saveDatFile,
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: OutlinedButton.icon(
                      icon: const Icon(Icons.copy, size: 18),
                      label: const Text('Copy chuỗi', style: TextStyle(fontSize: 12.5)),
                      onPressed: () {
                        final copied = _assembledPayload!;
                        Clipboard.setData(ClipboardData(text: copied));
                        ScaffoldMessenger.of(context).showSnackBar(
                          const SnackBar(
                            content: Text('Đã sao chép chuỗi mã hóa! (Tự xóa sau 60 giây)'),
                          ),
                        );
                        Future.delayed(const Duration(seconds: 60), () async {
                          try {
                            final cur = await Clipboard.getData(Clipboard.kTextPlain);
                            if (cur?.text == copied) {
                              await Clipboard.setData(const ClipboardData(text: ''));
                            }
                          } catch (_) {}
                        });
                      },
                    ),
                  ),
                ],
              ),

              // Xem trước ảnh PNG vừa kết xuất (tiện nhấn giữ lưu ảnh trên iOS/Android Web)
              if (_renderedPngBytes != null) ...[
                const SizedBox(height: 16),
                const Text(
                  'Xem trước ảnh PNG lưới QR (nhấn giữ để lưu nếu trình duyệt chặn tải tự động):',
                  style: TextStyle(fontSize: 12, fontWeight: FontWeight.bold, color: Colors.white70),
                ),
                const SizedBox(height: 8),
                ClipRRect(
                  borderRadius: BorderRadius.circular(10),
                  child: Image.memory(_renderedPngBytes!, fit: BoxFit.contain),
                ),
              ],

              const SizedBox(height: 20),
              // Khu vực Phát Lại Animated QR để đưa Cold Wallet quét khôi phục
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    children: [
                      const Row(
                        children: [
                          Icon(Icons.play_circle_outline, color: HotTheme.accent, size: 20),
                          SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              'Phát Lại Animated QR Cho Ví Lạnh Quét Khôi Phục',
                              style: TextStyle(fontWeight: FontWeight.bold, fontSize: 13),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 12),
                      Container(
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: Colors.white,
                          borderRadius: BorderRadius.circular(12),
                        ),
                        child: QrImageView(
                          data: _qrFrames[_replayIndex],
                          size: 230,
                          version: QrVersions.auto,
                          gapless: true,
                          errorCorrectionLevel: QrErrorCorrectLevel.M,
                        ),
                      ),
                      if (_qrFrames.length > 1) ...[
                        const SizedBox(height: 10),
                        Row(
                          mainAxisAlignment: MainAxisAlignment.center,
                          children: [
                            IconButton(
                              icon: const Icon(Icons.chevron_left, color: HotTheme.accent),
                              onPressed: () {
                                _replayTimer?.cancel();
                                setState(() {
                                  _isPlayingReplay = false;
                                  _replayIndex = (_replayIndex - 1 + _qrFrames.length) % _qrFrames.length;
                                });
                              },
                            ),
                            Text(
                              'Mảnh ${_replayIndex + 1} / ${_qrFrames.length}',
                              style: const TextStyle(fontWeight: FontWeight.bold, color: HotTheme.accent),
                            ),
                            IconButton(
                              icon: const Icon(Icons.chevron_right, color: HotTheme.accent),
                              onPressed: () {
                                _replayTimer?.cancel();
                                setState(() {
                                  _isPlayingReplay = false;
                                  _replayIndex = (_replayIndex + 1) % _qrFrames.length;
                                });
                              },
                            ),
                          ],
                        ),
                        OutlinedButton.icon(
                          icon: Icon(_isPlayingReplay ? Icons.pause : Icons.play_arrow, size: 18),
                          label: Text(_isPlayingReplay ? 'Tạm dừng' : 'Chạy tự động'),
                          onPressed: () {
                            setState(() => _isPlayingReplay = !_isPlayingReplay);
                            _startOrStopReplayTimer();
                          },
                        ),
                      ],
                    ],
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
