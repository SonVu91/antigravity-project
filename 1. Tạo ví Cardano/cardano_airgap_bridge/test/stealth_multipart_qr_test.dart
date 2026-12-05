import 'package:cardano_airgap_bridge/cardano_airgap_bridge.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('StealthMultipartQrEncoder & Decoder', () {
    test('encodes with zero crypto metadata and decodes out-of-order frames', () {
      final payload = List.generate(620, (i) => 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'[i % 64]).join();
      final encoder = StealthMultipartQrEncoder(chunkSize: 170);
      final frames = encoder.encode(payload);

      expect(frames.length, greaterThan(1));
      for (final f in frames) {
        final upper = f.toUpperCase();
        expect(upper.contains('CARDANO'), isFalse);
        expect(upper.contains('WALLET'), isFalse);
        expect(upper.contains('BACKUP'), isFalse);
        expect(upper.contains('UR:'), isFalse);
        expect(StealthMultipartQrDecoder.isStealthFrame(f), isTrue);
      }

      // Decode in reverse / shuffled order
      final decoder = StealthMultipartQrDecoder();
      String? result;
      for (final f in frames.reversed) {
        result = decoder.feed(f);
      }
      expect(result, equals(payload));
      expect(decoder.isComplete, isTrue);
      expect(decoder.receivedCount, equals(frames.length));
    });

    test('rejects tampered frame checksum', () {
      final payload = 'A' * 400;
      final frames = StealthMultipartQrEncoder(chunkSize: 150).encode(payload);
      final tampered = List<String>.from(frames);
      tampered[0] = '${tampered[0].substring(0, tampered[0].length - 1)}B';

      final decoder = StealthMultipartQrDecoder();
      String? result;
      for (final f in tampered) {
        result = decoder.feed(f);
      }
      expect(result, isNull);
    });

    test('tryAssembleFromText reassembles multiline pasted Zalo chunks', () {
      final payload = 'Base64UrlPayload_' * 30;
      final frames = StealthMultipartQrEncoder(chunkSize: 160).encode(payload);
      final pasted = frames.reversed.join('\n\n');

      final assembled = StealthMultipartQrDecoder.tryAssembleFromText(pasted);
      expect(assembled, equals(payload));
    });
  });
}
