import 'dart:typed_data';

/// Bộ băm Blake2b-256 & Bóc tách CBOR TransactionBody đa nền tảng (100% tương thích JavaScript dart2js, WASM & Native ARMv7/ARM64).
/// Sử dụng số nguyên lớn BigInt chuẩn 64-bit để không bao giờ tràn 53-bit IEEE-754 trên trình duyệt Web PWA.
class CardanoTxBodyHasher {
  static final BigInt _mask64 = (BigInt.one << 64) - BigInt.one;

  static final List<BigInt> _iv = [
    BigInt.parse('6a09e667f3bcc908', radix: 16),
    BigInt.parse('bb67ae8584caa73b', radix: 16),
    BigInt.parse('3c6ef372fe94f82b', radix: 16),
    BigInt.parse('a54ff53a5f1d36f1', radix: 16),
    BigInt.parse('510e527fade682d1', radix: 16),
    BigInt.parse('9b05688c2b3e6c1f', radix: 16),
    BigInt.parse('1f83d9abfb41bd6b', radix: 16),
    BigInt.parse('5be0cd19137e2179', radix: 16),
  ];

  static const List<List<int>> _sigma = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
    [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
    [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4],
    [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8],
    [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13],
    [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9],
    [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11],
    [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10],
    [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5],
    [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0],
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
    [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
  ];

  static BigInt _rotr64(BigInt x, int n) {
    final v = x & _mask64;
    return ((v >> n) | ((v << (64 - n)) & _mask64)) & _mask64;
  }

  /// Băm chuẩn RFC 7693 Blake2b-256 (32 bytes = 64 ký tự hex)
  static String blake2b256Hex(Uint8List data) {
    const outlen = 32;
    final h = List<BigInt>.from(_iv);
    h[0] = (h[0] ^ BigInt.parse('01010020', radix: 16)) & _mask64;

    int offset = 0;
    BigInt t0 = BigInt.zero;

    while (data.length - offset > 128) {
      t0 = (t0 + BigInt.from(128)) & _mask64;
      _compress(h, data, offset, 128, t0, false);
      offset += 128;
    }

    final remaining = data.length - offset;
    t0 = (t0 + BigInt.from(remaining)) & _mask64;
    _compress(h, data, offset, remaining, t0, true);

    final out = Uint8List(outlen);
    for (int i = 0; i < 4; i++) {
      var word = h[i];
      for (int b = 0; b < 8; b++) {
        out[i * 8 + b] = (word & BigInt.from(0xff)).toInt();
        word = word >> 8;
      }
    }
    return _toHex(out);
  }

  static void _compress(
    List<BigInt> h,
    Uint8List data,
    int offset,
    int blockBytes,
    BigInt t0,
    bool isLast,
  ) {
    final block = Uint8List(128);
    for (int i = 0; i < blockBytes; i++) {
      block[i] = data[offset + i];
    }

    final m = List<BigInt>.filled(16, BigInt.zero);
    for (int i = 0; i < 16; i++) {
      BigInt w = BigInt.zero;
      for (int b = 7; b >= 0; b--) {
        w = (w << 8) | BigInt.from(block[i * 8 + b]);
      }
      m[i] = w;
    }

    final v = List<BigInt>.filled(16, BigInt.zero);
    for (int i = 0; i < 8; i++) {
      v[i] = h[i];
      v[i + 8] = _iv[i];
    }
    v[12] = (v[12] ^ t0) & _mask64;
    if (isLast) {
      v[14] = (v[14] ^ _mask64) & _mask64;
    }

    void g(int a, int b, int c, int d, BigInt x, BigInt y) {
      v[a] = (v[a] + v[b] + x) & _mask64;
      v[d] = _rotr64(v[d] ^ v[a], 32);
      v[c] = (v[c] + v[d]) & _mask64;
      v[b] = _rotr64(v[b] ^ v[c], 24);
      v[a] = (v[a] + v[b] + y) & _mask64;
      v[d] = _rotr64(v[d] ^ v[a], 16);
      v[c] = (v[c] + v[d]) & _mask64;
      v[b] = _rotr64(v[b] ^ v[c], 63);
    }

    for (int r = 0; r < 12; r++) {
      final s = _sigma[r];
      g(0, 4, 8, 12, m[s[0]], m[s[1]]);
      g(1, 5, 9, 13, m[s[2]], m[s[3]]);
      g(2, 6, 10, 14, m[s[4]], m[s[5]]);
      g(3, 7, 11, 15, m[s[6]], m[s[7]]);
      g(0, 5, 10, 15, m[s[8]], m[s[9]]);
      g(1, 6, 11, 12, m[s[10]], m[s[11]]);
      g(2, 7, 8, 13, m[s[12]], m[s[13]]);
      g(3, 4, 9, 14, m[s[14]], m[s[15]]);
    }

    for (int i = 0; i < 8; i++) {
      h[i] = (h[i] ^ v[i] ^ v[i + 8]) & _mask64;
    }
  }

  /// Bóc tách chính xác các byte của TransactionBody từ chuỗi CBOR của Transaction đầy đủ ([body, witness_set, ...]) hoặc TransactionBody
  static Uint8List extractTxBodyBytesFromCborHex(String cborHex) {
    final cborPart = cborHex.contains('|inputs:') ? cborHex.split('|inputs:').first : cborHex;
    final clean = cborPart
        .trim()
        .replaceAll('TxBodyConwayWithdrawal:', '')
        .replaceAll('TxBodyConwayDelegation:', '')
        .replaceAll('TxBodyConway:', '')
        .replaceAll('TxConwayEra:', '')
        .replaceAll('TxConway:', '')
        .trim();
    if (clean.isEmpty || clean.length.isOdd || !RegExp(r'^[0-9a-fA-F]+$').hasMatch(clean)) {
      throw const FormatException('Chuỗi CBOR Hex không hợp lệ.');
    }
    final bytes = _fromHex(clean);
    if (bytes.isEmpty) throw const FormatException('Dữ liệu CBOR rỗng.');

    final first = bytes[0];
    final major = first >> 5;
    // CBOR Map (major type 5: 0xa0..0xbf) -> toàn bộ chuỗi là TransactionBody
    if (major == 5) {
      return bytes;
    }
    // CBOR Array (major type 4: 0x83, 0x84, 0x9f) -> phần tử 0 là TransactionBody
    if (major == 4) {
      int offset = 1;
      final info = first & 0x1f;
      if (info == 24) {
        offset = 2;
      } else if (info == 25) {
        offset = 3;
      }
      if (offset >= bytes.length) {
        throw const FormatException('Cấu trúc mảng Transaction CBOR bị cắt cụt.');
      }
      final bodyEnd = _skipCborItem(bytes, offset);
      return bytes.sublist(offset, bodyEnd);
    }
    throw const FormatException('Header CBOR không phải Transaction hoặc TransactionBody hợp lệ.');
  }

  /// Tính mã băm Blake2b-256 (64 hex chars) của TransactionBody từ cả txRaw hoặc txSigned
  static String computeTxBodyHashHex(String cborHex) {
    final bodyBytes = extractTxBodyBytesFromCborHex(cborHex);
    return blake2b256Hex(bodyBytes);
  }

  static int _skipCborItem(Uint8List bytes, int offset) {
    if (offset >= bytes.length) throw const FormatException('Unexpected EOF in CBOR');
    final initial = bytes[offset];
    final major = initial >> 5;
    final info = initial & 0x1f;
    int pos = offset + 1;

    if (major == 7 && info == 31) {
      return pos;
    }

    int length = 0;
    bool indefinite = false;
    if (info < 24) {
      length = info;
    } else if (info == 24) {
      if (pos >= bytes.length) throw const FormatException('EOF reading uint8');
      length = bytes[pos];
      pos += 1;
    } else if (info == 25) {
      if (pos + 1 >= bytes.length) throw const FormatException('EOF reading uint16');
      length = (bytes[pos] << 8) | bytes[pos + 1];
      pos += 2;
    } else if (info == 26) {
      if (pos + 3 >= bytes.length) throw const FormatException('EOF reading uint32');
      length = ((bytes[pos] & 0x7f) * 16777216) +
          (bytes[pos + 1] << 16) +
          (bytes[pos + 2] << 8) +
          bytes[pos + 3];
      pos += 4;
    } else if (info == 27) {
      if (pos + 7 >= bytes.length) throw const FormatException('EOF reading uint64');
      // Chỉ dùng độ dài byte/phần tử nếu là chuỗi/mảng; số nguyên uint64 (major 0/1) chỉ nhảy qua 8 byte
      length = (bytes[pos + 4] * 16777216) +
          (bytes[pos + 5] << 16) +
          (bytes[pos + 6] << 8) +
          bytes[pos + 7];
      pos += 8;
    } else if (info == 31 && (major == 2 || major == 3 || major == 4 || major == 5)) {
      indefinite = true;
    } else if (major != 7) {
      throw const FormatException('Unsupported CBOR additional info');
    }

    switch (major) {
      case 0:
      case 1:
      case 7:
        return pos;
      case 2:
      case 3:
        if (indefinite) {
          while (pos < bytes.length && bytes[pos] != 0xff) {
            pos = _skipCborItem(bytes, pos);
          }
          if (pos >= bytes.length) throw const FormatException('Unclosed indefinite string');
          return pos + 1;
        }
        if (pos + length > bytes.length) throw const FormatException('EOF in byte/text string');
        return pos + length;
      case 4:
        if (indefinite) {
          while (pos < bytes.length && bytes[pos] != 0xff) {
            pos = _skipCborItem(bytes, pos);
          }
          if (pos >= bytes.length) throw const FormatException('Unclosed indefinite array');
          return pos + 1;
        }
        for (int i = 0; i < length; i++) {
          pos = _skipCborItem(bytes, pos);
        }
        return pos;
      case 5:
        if (indefinite) {
          while (pos < bytes.length && bytes[pos] != 0xff) {
            pos = _skipCborItem(bytes, pos);
            pos = _skipCborItem(bytes, pos);
          }
          if (pos >= bytes.length) throw const FormatException('Unclosed indefinite map');
          return pos + 1;
        }
        for (int i = 0; i < length; i++) {
          pos = _skipCborItem(bytes, pos);
          pos = _skipCborItem(bytes, pos);
        }
        return pos;
      case 6:
        return _skipCborItem(bytes, pos);
      default:
        throw const FormatException('Invalid CBOR major type');
    }
  }

  static Uint8List _fromHex(String hexStr) {
    final out = Uint8List(hexStr.length ~/ 2);
    for (int i = 0; i < out.length; i++) {
      out[i] = int.parse(hexStr.substring(i * 2, i * 2 + 2), radix: 16);
    }
    return out;
  }

  static String _toHex(Uint8List bytes) {
    final sb = StringBuffer();
    for (final b in bytes) {
      sb.write(b.toRadixString(16).padLeft(2, '0'));
    }
    return sb.toString();
  }
}
