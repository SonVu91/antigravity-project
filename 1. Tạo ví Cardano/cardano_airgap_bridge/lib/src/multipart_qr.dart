import 'dart:convert';
import 'package:archive/archive.dart';

/// OutputStream giới hạn cứng dung lượng giải nén ngay trong luồng (Streaming Guard),
/// chặn đứng tức thì tấn công Zlib Decompression Bomb trước khi cấp phát tràn RAM (OOM).
class _BoundedOutputStream extends OutputStream {
  final int maxBytes;

  _BoundedOutputStream(this.maxBytes) : super(size: 4096);

  @override
  void writeByte(int value) {
    if (length + 1 > maxBytes) {
      throw FormatException('Decompressed payload exceeds safety limit ($maxBytes bytes)');
    }
    super.writeByte(value);
  }

  @override
  void writeBytes(List<int> bytes, [int? len]) {
    final writeLen = len ?? bytes.length;
    if (length + writeLen > maxBytes) {
      throw FormatException('Decompressed payload exceeds safety limit ($maxBytes bytes)');
    }
    super.writeBytes(bytes, writeLen);
  }
}

class MultipartQrEncoder {
  final int chunkSize;

  MultipartQrEncoder({this.chunkSize = 180});

  /// Tính mã kiểm tra CRC-32 (8 hex chars) làm Session ID và Checksum bảo vệ toàn vẹn
  static String computeChecksum(String input) {
    int crc = 0xFFFFFFFF;
    final bytes = utf8.encode(input);
    for (final b in bytes) {
      crc ^= b;
      for (int i = 0; i < 8; i++) {
        crc = (crc & 1 != 0) ? (crc >>> 1) ^ 0xEDB88320 : (crc >>> 1);
      }
    }
    final val = (crc ^ 0xFFFFFFFF) & 0xFFFFFFFF;
    return val.toRadixString(16).padLeft(8, '0');
  }

  /// Nén chuỗi bằng Zlib Deflate và xuất chuỗi Base64
  static String compressZlibBase64(String input) {
    final rawBytes = utf8.encode(input);
    final compressedBytes = ZLibEncoder().encode(rawBytes);
    return base64.encode(compressedBytes);
  }

  /// Giải nén chuỗi Base64 Zlib Inflate theo luồng giới hạn cứng (mặc định 64 KB) chống Decompression Bomb
  static String decompressZlibBase64(String b64Input, {int maxDecompressedBytes = 65536}) {
    if (b64Input.length > 131072) {
      throw FormatException('Base64 input exceeds safety limit (128 KB)');
    }
    final compressedBytes = base64.decode(b64Input);
    if (compressedBytes.length < 6) {
      throw const FormatException('Invalid Zlib stream: too short');
    }

    // Kiểm tra header Zlib RFC 1950 (2 bytes CMF + FLG)
    final cmf = compressedBytes[0];
    final flg = compressedBytes[1];
    if ((cmf & 0x0f) != 8 || ((cmf << 8) + flg) % 31 != 0) {
      throw const FormatException('Invalid Zlib header');
    }
    final hasDict = (flg & 0x20) != 0;
    final headerLen = hasDict ? 6 : 2;
    if (compressedBytes.length <= headerLen + 4) {
      throw const FormatException('Invalid Zlib payload length');
    }

    // Cắt phần Deflate raw (bỏ 2/6 byte header Zlib và 4 byte Adler-32 cuối)
    final deflateSlice = compressedBytes.sublist(headerLen, compressedBytes.length - 4);
    final boundedOut = _BoundedOutputStream(maxDecompressedBytes);
    Inflate.stream(InputStream(deflateSlice), boundedOut);

    final decompressedBytes = boundedOut.getBytes();
    if (decompressedBytes.length > maxDecompressedBytes) {
      throw FormatException('Decompressed payload exceeds safety limit ($maxDecompressedBytes bytes)');
    }

    // Xác minh checksum Adler-32 của Zlib RFC 1950
    final expectedAdler = (compressedBytes[compressedBytes.length - 4] << 24) |
        (compressedBytes[compressedBytes.length - 3] << 16) |
        (compressedBytes[compressedBytes.length - 2] << 8) |
        compressedBytes[compressedBytes.length - 1];
    final actualAdler = getAdler32(decompressedBytes);
    if ((expectedAdler & 0xFFFFFFFF) != (actualAdler & 0xFFFFFFFF)) {
      throw const FormatException('Zlib Adler-32 integrity check failed');
    }

    return utf8.decode(decompressedBytes);
  }

  /// Chuyển đổi payload (txRaw hoặc txSigned) thành danh sách các frame mã QR
  /// Áp dụng cơ chế Thích ứng (Adaptive Dual-Mode):
  /// - Dưới 300 bytes: QR tĩnh thông thường
  /// - 300 - 499 bytes: Base64 thuần với prefix UR:CARDANO-TX/
  /// - Từ 500 bytes trở lên: Nén Zlib với prefix UR:CARDANO-TX-Z/
  List<String> encode(String payload) {
    final cleanPayload = payload.trim();
    if (cleanPayload.length < 300) {
      // Dưới 300 ký tự: Sử dụng 1 mã QR tĩnh duy nhất
      return [cleanPayload];
    }

    final bool useZlib = cleanPayload.length >= 500;
    final String streamData = useZlib ? compressZlibBase64(cleanPayload) : cleanPayload;
    final String prefix = useZlib ? 'UR:CARDANO-TX-Z' : 'UR:CARDANO-TX';
    final sessionId = computeChecksum(cleanPayload);

    final List<String> chunks = [];
    for (int i = 0; i < streamData.length; i += chunkSize) {
      final end = (i + chunkSize < streamData.length) ? i + chunkSize : streamData.length;
      chunks.add(streamData.substring(i, end));
    }

    final total = chunks.length;
    final List<String> frames = [];
    for (int i = 0; i < total; i++) {
      final seq = i + 1;
      frames.add('$prefix/${seq}OF$total/$sessionId:${chunks[i]}');
    }
    return frames;
  }
}

class MultipartQrDecoder {
  final Map<int, String> _receivedChunks = {};
  int _totalChunks = 0;
  String? _currentSessionId;
  bool _isZlib = false;

  bool get isComplete => _totalChunks > 0 && _receivedChunks.length == _totalChunks;
  int get receivedCount => _receivedChunks.length;
  int get totalCount => _totalChunks;
  double get progress => _totalChunks == 0 ? 0.0 : (_receivedChunks.length / _totalChunks);
  String? get currentSessionId => _currentSessionId;
  bool get isZlibCompressed => _isZlib;

  void reset() {
    _receivedChunks.clear();
    _totalChunks = 0;
    _currentSessionId = null;
    _isZlib = false;
  }

  /// Tiếp nhận frame vừa quét được qua camera
  /// Trả về chuỗi payload đầy đủ nếu đã thu thập xong 100%, hoặc null nếu đang tiếp tục gom
  String? feed(String rawScanned) {
    final trimmed = rawScanned.trim();

    // Trường hợp 1: Mã QR tĩnh đơn lẻ (không có header multipart)
    if (!trimmed.startsWith('UR:CARDANO-TX/') && !trimmed.startsWith('UR:CARDANO-TX-Z/')) {
      reset();
      _totalChunks = 1;
      _receivedChunks[1] = trimmed;
      return trimmed;
    }

    final bool frameIsZlib = trimmed.startsWith('UR:CARDANO-TX-Z/');
    final prefix = frameIsZlib ? 'UR:CARDANO-TX-Z' : 'UR:CARDANO-TX';

    // Trường hợp 2: Frame thuộc Animated QR
    // Cấu trúc: UR:CARDANO-TX[-Z]/<seq>OF<total>/[<sessionId>:]<data>
    final regex = RegExp('^$prefix/(\\d+)OF(\\d+)/(.+)\$', dotAll: true);
    final match = regex.firstMatch(trimmed);
    if (match == null) return null;

    final seq = int.tryParse(match.group(1) ?? '');
    final total = int.tryParse(match.group(2) ?? '');
    var chunkData = match.group(3);

    if (seq == null || total == null || chunkData == null) return null;
    if (seq < 1 || total < 1 || seq > total || total > 500) return null;
    if (chunkData.length > 4096) return null; // Chặn frame đơn quá khổ bất thường

    // BẮT BUỘC phải có Session ID (8 ký tự hex CRC-32 + ':') trên mọi frame QR động để chống giả mạo/trộn gói
    if (chunkData.length <= 9 || chunkData[8] != ':') {
      return null;
    }
    final candidate = chunkData.substring(0, 8);
    if (!RegExp(r'^[0-9a-fA-F]{8}$').hasMatch(candidate)) {
      return null;
    }
    final String frameSessionId = candidate.toLowerCase();
    chunkData = chunkData.substring(9);

    // Chống Frame Collision: Reset nếu đổi giao dịch khác hoặc đổi chế độ nén
    if (_totalChunks != 0 && (
      _totalChunks != total ||
      _isZlib != frameIsZlib ||
      (_currentSessionId != null && _currentSessionId != frameSessionId)
    )) {
      reset();
    }

    _totalChunks = total;
    _isZlib = frameIsZlib;
    _currentSessionId = frameSessionId;
    _receivedChunks[seq] = chunkData;

    if (isComplete) {
      final buffer = StringBuffer();
      for (int i = 1; i <= _totalChunks; i++) {
        buffer.write(_receivedChunks[i] ?? '');
        if (buffer.length > 131072) {
          reset();
          return null;
        }
      }
      final assembledStream = buffer.toString();

      String fullPayload;
      if (_isZlib) {
        try {
          fullPayload = MultipartQrEncoder.decompressZlibBase64(assembledStream);
        } catch (_) {
          reset();
          return null;
        }
      } else {
        if (assembledStream.length > 65536) {
          reset();
          return null;
        }
        fullPayload = assembledStream;
      }

      // Xác thực tính toàn vẹn bắt buộc (Mandatory Checksum / Session Verification)
      final calculatedChecksum = MultipartQrEncoder.computeChecksum(fullPayload).toLowerCase();
      if (_currentSessionId == null || calculatedChecksum != _currentSessionId!) {
        reset();
        return null;
      }

      return fullPayload;
    }

    return null;
  }
}
