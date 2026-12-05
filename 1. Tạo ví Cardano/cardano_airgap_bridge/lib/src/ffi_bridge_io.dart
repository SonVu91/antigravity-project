import 'cardano_pure.dart';
import 'bip39_pure.dart';
import 'dart:convert';
import 'dart:ffi';
import 'dart:io';
import 'package:ffi/ffi.dart';
import 'models.dart';

typedef _CardanoGenMnemonicC = Pointer<Utf8> Function(Uint32 wordCount);
typedef _CardanoGenMnemonicDart = Pointer<Utf8> Function(int wordCount);

typedef _CardanoValMnemonicC = Bool Function(Pointer<Utf8> phrase);
typedef _CardanoValMnemonicDart = bool Function(Pointer<Utf8> phrase);

typedef _CardanoCreateWalletC = Pointer<Utf8> Function(Pointer<Utf8> phrase, Pointer<Utf8> passphrase, Bool isTestnet, Uint32 accountIndex, Uint32 addressIndex);
typedef _CardanoCreateWalletDart = Pointer<Utf8> Function(Pointer<Utf8> phrase, Pointer<Utf8> passphrase, bool isTestnet, int accountIndex, int addressIndex);

typedef _CardanoCreateWalletExtC = Pointer<Utf8> Function(Pointer<Utf8> phrase, Pointer<Utf8> passphrase, Bool isTestnet, Uint32 accountIndex, Uint32 addressIndex, Bool useIcarus);
typedef _CardanoCreateWalletExtDart = Pointer<Utf8> Function(Pointer<Utf8> phrase, Pointer<Utf8> passphrase, bool isTestnet, int accountIndex, int addressIndex, bool useIcarus);

typedef _CardanoDeriveFromXpubC = Pointer<Utf8> Function(Pointer<Utf8> accountXpubHex, Uint32 addressIndex, Bool isTestnet);
typedef _CardanoDeriveFromXpubDart = Pointer<Utf8> Function(Pointer<Utf8> accountXpubHex, int addressIndex, bool isTestnet);

typedef _CardanoParseTxC = Pointer<Utf8> Function(Pointer<Utf8> cborHex, Pointer<Utf8> accountXpubHex, Bool isTestnet);
typedef _CardanoParseTxDart = Pointer<Utf8> Function(Pointer<Utf8> cborHex, Pointer<Utf8> accountXpubHex, bool isTestnet);

typedef _CardanoParseTxExtC = Pointer<Utf8> Function(Pointer<Utf8> cborHex, Pointer<Utf8> accountXpubHex, Bool isTestnet, Pointer<Utf8> knownActiveAddress);
typedef _CardanoParseTxExtDart = Pointer<Utf8> Function(Pointer<Utf8> cborHex, Pointer<Utf8> accountXpubHex, bool isTestnet, Pointer<Utf8> knownActiveAddress);

typedef _CardanoSignTxC = Pointer<Utf8> Function(Pointer<Utf8> cborHex, Pointer<Utf8> mnemonic, Pointer<Utf8> passphrase, Bool signStake, Uint32 accountIndex, Uint32 addressIndex);
typedef _CardanoSignTxDart = Pointer<Utf8> Function(Pointer<Utf8> cborHex, Pointer<Utf8> mnemonic, Pointer<Utf8> passphrase, bool signStake, int accountIndex, int addressIndex);

typedef _CardanoSignTxExtC = Pointer<Utf8> Function(Pointer<Utf8> cborHex, Pointer<Utf8> mnemonic, Pointer<Utf8> passphrase, Bool signStake, Uint32 accountIndex, Uint32 addressIndex, Bool useIcarus);
typedef _CardanoSignTxExtDart = Pointer<Utf8> Function(Pointer<Utf8> cborHex, Pointer<Utf8> mnemonic, Pointer<Utf8> passphrase, bool signStake, int accountIndex, int addressIndex, bool useIcarus);

typedef _CardanoSignTxV2C = Pointer<Utf8> Function(Pointer<Utf8> cborHex, Pointer<Utf8> mnemonic, Pointer<Utf8> passphrase, Bool signStake, Uint32 accountIndex, Uint32 addressIndex, Bool isTestnet, Bool useIcarus);
typedef _CardanoSignTxV2Dart = Pointer<Utf8> Function(Pointer<Utf8> cborHex, Pointer<Utf8> mnemonic, Pointer<Utf8> passphrase, bool signStake, int accountIndex, int addressIndex, bool isTestnet, bool useIcarus);

typedef _CardanoVerifySignedTxC = Pointer<Utf8> Function(Pointer<Utf8> signedCborHex);
typedef _CardanoVerifySignedTxDart = Pointer<Utf8> Function(Pointer<Utf8> signedCborHex);

typedef _CardanoVerifyChangeC = Pointer<Utf8> Function(Pointer<Utf8> changeAddr, Pointer<Utf8> accountXpubHex, Bool isTestnet);
typedef _CardanoVerifyChangeDart = Pointer<Utf8> Function(Pointer<Utf8> changeAddr, Pointer<Utf8> accountXpubHex, bool isTestnet);

typedef _CardanoSampleTxC = Pointer<Utf8> Function(Pointer<Utf8> recipientAddr, Uint64 sendLovelace, Uint64 feeLovelace);
typedef _CardanoSampleTxDart = Pointer<Utf8> Function(Pointer<Utf8> recipientAddr, int sendLovelace, int feeLovelace);

typedef _CardanoArgon2idDeriveC = Pointer<Utf8> Function(
  Pointer<Utf8> password,
  Pointer<Utf8> saltHex,
  Uint32 mCostKib,
  Uint32 tCost,
  Uint32 pCost,
  Uint32 outputLen,
);
typedef _CardanoArgon2idDeriveDart = Pointer<Utf8> Function(
  Pointer<Utf8> password,
  Pointer<Utf8> saltHex,
  int mCostKib,
  int tCost,
  int pCost,
  int outputLen,
);

typedef _CardanoFreeStrC = Void Function(Pointer<Utf8> ptr);
typedef _CardanoFreeStrDart = void Function(Pointer<Utf8> ptr);

class CardanoCoreBridge {
  static DynamicLibrary? _lib;
  static bool _initialized = false;

  /// Ghi đè toàn bộ vùng nhớ C-Heap chứa dữ liệu nhạy cảm bằng 0x00 trước khi giải phóng (Zeroization)
  static void _secureFreeUtf8(Pointer<Utf8> ptr, [int? knownByteLen]) {
    if (ptr == nullptr) return;
    try {
      final len = knownByteLen ?? ptr.length;
      final bytePtr = ptr.cast<Uint8>();
      for (int i = 0; i < len; i++) {
        bytePtr[i] = 0;
      }
    } catch (_) {}
    malloc.free(ptr);
  }

  static void init([String? customPath]) {
    if (_initialized && _lib != null) return;

    if (customPath != null && File(customPath).existsSync()) {
      _lib = DynamicLibrary.open(customPath);
      _initialized = true;
      return;
    }

    if (Platform.isWindows) {
      final exeDir = File(Platform.resolvedExecutable).parent.path;
      String? scriptDir;
      try {
        scriptDir = File(Platform.script.toFilePath()).parent.path;
      } catch (_) {}
      final cwd = Directory.current.path;

      final possiblePaths = [
        // 1. Thư mục chứa tệp thực thi ứng dụng (An toàn cao nhất)
        '$exeDir\\rust_cardano_core.dll',
        if (scriptDir != null) '$scriptDir\\rust_cardano_core.dll',
        // 2. Thư mục cục bộ của dự án trong môi trường phát triển / kiểm thử
        '$cwd\\rust_cardano_core.dll',
        '$cwd\\..\\rust_cardano_core.dll',
        '$cwd\\cardano_airgap_bridge\\rust_cardano_core.dll',
        '$cwd\\..\\cardano_airgap_bridge\\rust_cardano_core.dll',
        '$cwd\\rust_cardano_core\\target\\release\\rust_cardano_core.dll',
      ];
      for (final p in possiblePaths) {
        if (File(p).existsSync()) {
          try {
            _lib = DynamicLibrary.open(p);
            _initialized = true;
            return;
          } catch (_) {}
        }
      }
    } else if (Platform.isAndroid) {
      try {
        _lib = DynamicLibrary.open('librust_cardano_core.so');
        _initialized = true;
        return;
      } catch (_) {}
    } else if (Platform.isIOS || Platform.isMacOS) {
      try {
        _lib = DynamicLibrary.process();
        _initialized = true;
        return;
      } catch (_) {}
    }
  }

  static bool get isNativeAvailable {
    if (!_initialized) init();
    return _lib != null;
  }

  static String generateMnemonic(int wordCount) {
    init();
    if (_lib != null) {
      final fn = _lib!.lookupFunction<_CardanoGenMnemonicC, _CardanoGenMnemonicDart>('cardano_core_generate_mnemonic');
      final freeFn = _lib!.lookupFunction<_CardanoFreeStrC, _CardanoFreeStrDart>('cardano_core_free_string');
      final ptr = fn(wordCount);
      final jsonStr = ptr.toDartString();
      freeFn(ptr);
      final map = jsonDecode(jsonStr);
      if (map['success'] == true) {
        return map['data'] as String;
      } else {
        throw Exception(map['error']);
      }
    }
    // Fallback Pure-Dart BIP-39 cho thiết bị 32-bit (armeabi-v7a) và môi trường không có C-FFI
    return Bip39Pure.generateMnemonic(wordCount);
  }

  static bool validateMnemonic(String phrase) {
    init();
    if (_lib != null) {
      final fn = _lib!.lookupFunction<_CardanoValMnemonicC, _CardanoValMnemonicDart>('cardano_core_validate_mnemonic');
      final pPhrase = phrase.toNativeUtf8();
      try {
        return fn(pPhrase);
      } finally {
        _secureFreeUtf8(pPhrase);
      }
    }
    // Fallback Pure-Dart BIP-39
    return Bip39Pure.validateMnemonic(phrase);
  }

  /// Kiểm tra một từ riêng lẻ có thuộc từ điển BIP-39 hay không
  static bool isWordValid(String word) => Bip39Pure.isWordValid(word);

  /// Trích xuất danh sách các từ bị sai (không thuộc BIP-39) từ chuỗi phrase
  static List<String> findInvalidWords(String phrase) => Bip39Pure.findInvalidWords(phrase);

  /// Lấy danh sách gợi ý từ nhanh dựa trên tiền tố (prefix) đang gõ
  static List<String> getSuggestions(String prefix, {int limit = 6}) => Bip39Pure.getSuggestions(prefix, limit: limit);

  /// Gợi ý từ đúng gần giống nhất cho từ gõ sai
  static String? suggestClosestWord(String invalidWord) => Bip39Pure.suggestClosestWord(invalidWord);


  static WalletKeysInfo createWallet(
    String phrase, {
    String passphrase = '',
    bool isTestnet = true,
    int accountIndex = 0,
    int addressIndex = 0,
    bool useIcarus = false,
  }) {
    init();
    if (_lib != null) {
      final freeFn = _lib!.lookupFunction<_CardanoFreeStrC, _CardanoFreeStrDart>('cardano_core_free_string');
      final pPhrase = phrase.toNativeUtf8();
      final pPass = passphrase.toNativeUtf8();
      Pointer<Utf8> ptr = nullptr;
      String jsonStr = '';

      try {
        try {
          final fnExt = _lib!.lookupFunction<_CardanoCreateWalletExtC, _CardanoCreateWalletExtDart>('cardano_core_create_wallet_ext');
          ptr = fnExt(pPhrase, pPass, isTestnet, accountIndex, addressIndex, useIcarus);
        } catch (_) {
          final fn = _lib!.lookupFunction<_CardanoCreateWalletC, _CardanoCreateWalletDart>('cardano_core_create_wallet');
          ptr = fn(pPhrase, pPass, isTestnet, accountIndex, addressIndex);
        }
        jsonStr = ptr.toDartString();
      } finally {
        if (ptr != nullptr) freeFn(ptr);
        _secureFreeUtf8(pPhrase);
        _secureFreeUtf8(pPass);
      }

      final map = jsonDecode(jsonStr);
      if (map['success'] == true) {
        final data = Map<String, dynamic>.from(map['data'] as Map);
        data['use_icarus'] = useIcarus;
        data['mnemonic'] = phrase;
        return WalletKeysInfo.fromJson(data);
      } else {
        throw Exception(map['error']);
      }
    }
    // Fallback Pure-Dart Cardano CIP-1852 Derivation cho thiet bi 32-bit (armeabi-v7a)
    return CardanoPure.createWallet(
      phrase,
      passphrase: passphrase,
      isTestnet: isTestnet,
      accountIndex: accountIndex,
      addressIndex: addressIndex,
      useIcarus: useIcarus,
    );
  }

  /// Dẫn xuất lại Payment & Stake Address thuần từ Account XPub (KHÔNG cần Mnemonic hay PIN)
  static XpubDerivedAddresses deriveAddressesFromXpub(
    String accountXpubHex, {
    int addressIndex = 0,
    bool isTestnet = true,
  }) {
    init();
    if (_lib != null) {
      final freeFn = _lib!.lookupFunction<_CardanoFreeStrC, _CardanoFreeStrDart>('cardano_core_free_string');
      final pXpub = accountXpubHex.trim().toNativeUtf8();
      Pointer<Utf8> ptr = nullptr;
      String jsonStr = '';
      try {
        final _CardanoDeriveFromXpubDart fn;
        try {
          fn = _lib!.lookupFunction<_CardanoDeriveFromXpubC, _CardanoDeriveFromXpubDart>('cardano_core_derive_from_xpub');
        } catch (_) {
          return CardanoPure.deriveAddressesFromXpub(
            accountXpubHex,
            addressIndex: addressIndex,
            isTestnet: isTestnet,
          );
        }
        ptr = fn(pXpub, addressIndex, isTestnet);
        jsonStr = ptr.toDartString();
      } finally {
        if (ptr != nullptr) freeFn(ptr);
        _secureFreeUtf8(pXpub);
      }
      final map = jsonDecode(jsonStr);
      if (map['success'] == true) {
        return XpubDerivedAddresses.fromJson(Map<String, dynamic>.from(map['data'] as Map));
      } else {
        throw Exception(map['error']);
      }
    }
    return CardanoPure.deriveAddressesFromXpub(
      accountXpubHex,
      addressIndex: addressIndex,
      isTestnet: isTestnet,
    );
  }

  static ParsedTransaction parseTransaction(
    String cborHex, {
    String? accountXpubHex,
    bool isTestnet = true,
    String? knownAddress,
  }) {
    init();
    if (_lib != null) {
      final freeFn = _lib!.lookupFunction<_CardanoFreeStrC, _CardanoFreeStrDart>('cardano_core_free_string');
      final cborPart = cborHex.contains("|inputs:") ? cborHex.split("|inputs:").first : cborHex;
      final inputsSuffix = cborHex.contains("|inputs:") ? "|inputs:${cborHex.split("|inputs:").last}" : "";
      final cleanHex = cborPart
          .replaceAll("TxBodyConwayWithdrawal:", "")
          .replaceAll("TxBodyConwayDelegation:", "")
          .replaceAll("TxBodyConway:", "")
          .replaceAll("TxConwayEra:", "")
          .replaceAll("TxConway:", "")
          .trim();
      final payloadForCore = "$cleanHex$inputsSuffix";
      final pCbor = payloadForCore.toNativeUtf8();
      final pXpub = (accountXpubHex ?? '').toNativeUtf8();
      Pointer<Utf8> ptr = nullptr;
      String jsonStr = '';

      _CardanoParseTxExtDart? fnExt;
      try {
        fnExt = _lib!.lookupFunction<_CardanoParseTxExtC, _CardanoParseTxExtDart>('cardano_core_parse_transaction_ext');
      } catch (_) {}

      try {
        if (fnExt != null) {
          final pKnown = (knownAddress ?? '').toNativeUtf8();
          try {
            ptr = fnExt(pCbor, pXpub, isTestnet, pKnown);
            jsonStr = ptr.toDartString();
          } finally {
            _secureFreeUtf8(pKnown);
          }
        } else {
          final fn = _lib!.lookupFunction<_CardanoParseTxC, _CardanoParseTxDart>('cardano_core_parse_transaction');
          ptr = fn(pCbor, pXpub, isTestnet);
          jsonStr = ptr.toDartString();
        }
      } finally {
        if (ptr != nullptr) freeFn(ptr);
        _secureFreeUtf8(pCbor);
        _secureFreeUtf8(pXpub);
      }

      final map = jsonDecode(jsonStr);
      if (map['success'] == true) {
        // STRICT FAIL-CLOSED (Đã xóa hoàn toàn bộ lọc chuỗi cảnh báo phía Dart gây lỗ hổng C2;
        // mọi kiểm định Fast-Path O(1) & Change Guard đều thực thi độc lập trên từng Output trong nhân Rust)
        return ParsedTransaction.fromJson(map['data'] as Map<String, dynamic>);
      } else {
        throw Exception(map['error']);
      }
    }
    throw UnimplementedError('Native library not loaded for parseTransaction');
  }

  static String signTransaction(
    String cborHex,
    String mnemonic, {
    String passphrase = '',
    bool signStake = false,
    int accountIndex = 0,
    int addressIndex = 0,
    bool isTestnet = true,
    bool useIcarus = false,
  }) {
    init();
    if (_lib != null) {
      final freeFn = _lib!.lookupFunction<_CardanoFreeStrC, _CardanoFreeStrDart>('cardano_core_free_string');
      final pCbor = cborHex.toNativeUtf8();
      final pPhrase = mnemonic.toNativeUtf8();
      final pPass = passphrase.toNativeUtf8();
      Pointer<Utf8> ptr = nullptr;
      String jsonStr = '';
      try {
        try {
          final fnV2 = _lib!.lookupFunction<_CardanoSignTxV2C, _CardanoSignTxV2Dart>('cardano_core_sign_transaction_v2');
          ptr = fnV2(pCbor, pPhrase, pPass, signStake, accountIndex, addressIndex, isTestnet, useIcarus);
        } catch (_) {
          try {
            final fnExt = _lib!.lookupFunction<_CardanoSignTxExtC, _CardanoSignTxExtDart>('cardano_core_sign_transaction_ext');
            ptr = fnExt(pCbor, pPhrase, pPass, signStake, accountIndex, addressIndex, useIcarus);
          } catch (_) {
            final fn = _lib!.lookupFunction<_CardanoSignTxC, _CardanoSignTxDart>('cardano_core_sign_transaction');
            ptr = fn(pCbor, pPhrase, pPass, signStake, accountIndex, addressIndex);
          }
        }
        jsonStr = ptr.toDartString();
      } finally {
        if (ptr != nullptr) freeFn(ptr);
        _secureFreeUtf8(pCbor);
        _secureFreeUtf8(pPhrase);
        _secureFreeUtf8(pPass);
      }

      final map = jsonDecode(jsonStr);
      if (map['success'] == true) {
        return map['data'] as String;
      } else {
        final err = map['error']?.toString() ?? '';
        if (err.contains("Invalid character '|'") && cborHex.contains("|inputs:")) {
          return signTransaction(
            cborHex.split("|inputs:").first,
            mnemonic,
            passphrase: passphrase,
            signStake: signStake,
            accountIndex: accountIndex,
            addressIndex: addressIndex,
            isTestnet: isTestnet,
            useIcarus: useIcarus,
          );
        }
        throw Exception(map['error']);
      }
    }
    throw UnimplementedError('Native library not loaded for signTransaction');
  }

  static bool verifySignedTransaction(String signedCborHex) {
    init();
    if (_lib != null) {
      final fn = _lib!.lookupFunction<_CardanoVerifySignedTxC, _CardanoVerifySignedTxDart>('cardano_core_verify_signed_tx');
      final freeFn = _lib!.lookupFunction<_CardanoFreeStrC, _CardanoFreeStrDart>('cardano_core_free_string');
      final pSigned = signedCborHex.toNativeUtf8();
      Pointer<Utf8> ptr = nullptr;
      String jsonStr = '';
      try {
        ptr = fn(pSigned);
        jsonStr = ptr.toDartString();
      } finally {
        if (ptr != nullptr) freeFn(ptr);
        _secureFreeUtf8(pSigned);
      }

      final map = jsonDecode(jsonStr);
      if (map['success'] == true) {
        return map['data'] as bool;
      } else {
        return false;
      }
    }
    return false;
  }

  static bool verifyChange(String changeAddress, String accountXpubHex, {bool isTestnet = true}) {
    init();
    if (_lib != null) {
      final fn = _lib!.lookupFunction<_CardanoVerifyChangeC, _CardanoVerifyChangeDart>('cardano_core_verify_change');
      final freeFn = _lib!.lookupFunction<_CardanoFreeStrC, _CardanoFreeStrDart>('cardano_core_free_string');
      final pAddr = changeAddress.toNativeUtf8();
      final pXpub = accountXpubHex.toNativeUtf8();
      Pointer<Utf8> ptr = nullptr;
      String jsonStr = '';
      try {
        ptr = fn(pAddr, pXpub, isTestnet);
        jsonStr = ptr.toDartString();
      } finally {
        if (ptr != nullptr) freeFn(ptr);
        _secureFreeUtf8(pAddr);
        _secureFreeUtf8(pXpub);
      }

      final map = jsonDecode(jsonStr);
      if (map['success'] == true) {
        return map['data'] as bool;
      } else {
        return false;
      }
    }
    return false;
  }

  static String createSampleConwayTx(String recipientAddress, int sendLovelace, int feeLovelace) {
    init();
    if (_lib != null) {
      final fn = _lib!.lookupFunction<_CardanoSampleTxC, _CardanoSampleTxDart>('cardano_core_create_sample_conway_tx');
      final freeFn = _lib!.lookupFunction<_CardanoFreeStrC, _CardanoFreeStrDart>('cardano_core_free_string');
      final pAddr = recipientAddress.toNativeUtf8();
      Pointer<Utf8> ptr = nullptr;
      String jsonStr = '';
      try {
        ptr = fn(pAddr, sendLovelace, feeLovelace);
        jsonStr = ptr.toDartString();
      } finally {
        if (ptr != nullptr) freeFn(ptr);
        _secureFreeUtf8(pAddr);
      }

      final map = jsonDecode(jsonStr);
      if (map['success'] == true) {
        return map['data'] as String;
      } else {
        throw Exception(map['error']);
      }
    }
    throw UnimplementedError('Native library not loaded for createSampleConwayTx');
  }

  /// Dẫn xuất khóa Argon2id (RFC 9106 v0x13) qua lõi Rust Native FFI.
  /// Trả về chuỗi hex 64 ký tự (32 bytes) nếu thư viện native sẵn sàng, ngược lại trả về null để caller dùng fallback Pure Dart.
  static String? deriveArgon2idHex(
    String password,
    String saltHex, {
    int memoryKiB = 65536,
    int iterations = 3,
    int parallelism = 1,
    int outputLength = 32,
  }) {
    init();
    if (_lib == null) return null;

    _CardanoArgon2idDeriveDart fn;
    _CardanoFreeStrDart freeFn;
    try {
      fn = _lib!.lookupFunction<_CardanoArgon2idDeriveC, _CardanoArgon2idDeriveDart>('cardano_core_argon2id_derive');
      freeFn = _lib!.lookupFunction<_CardanoFreeStrC, _CardanoFreeStrDart>('cardano_core_free_string');
    } catch (_) {
      return null;
    }

    final pPass = password.toNativeUtf8();
    final pSalt = saltHex.toNativeUtf8();
    Pointer<Utf8> ptr = nullptr;
    String jsonStr = '';
    try {
      ptr = fn(pPass, pSalt, memoryKiB, iterations, parallelism, outputLength);
      jsonStr = ptr.toDartString();
    } finally {
      if (ptr != nullptr) freeFn(ptr);
      _secureFreeUtf8(pPass);
      _secureFreeUtf8(pSalt);
    }

    final map = jsonDecode(jsonStr) as Map<String, dynamic>;
    if (map['success'] == true && map['data'] is String) {
      return map['data'] as String;
    }
    throw Exception(map['error'] ?? 'Argon2id native derivation failed');
  }
}
