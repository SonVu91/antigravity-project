import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:cardano_airgap_bridge/cardano_airgap_bridge.dart';
import 'package:mobile_online/main.dart';
import 'package:mobile_online/core/tx/tx_builder.dart';
import 'package:mobile_online/core/network/token_asset.dart';
import 'package:mobile_online/core/network/blockfrost_client.dart';
import 'package:mobile_online/core/migration/hot_migration_service.dart';
import 'package:mobile_online/core/update/hot_update_service.dart';
import 'package:mobile_online/presentation/providers/hot_wallet_provider.dart';
import 'package:mobile_online/presentation/screens/withdraw_reward_screen.dart';
import 'package:mobile_online/presentation/screens/deregister_stake_screen.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  group('Hot Wallet TxBuilder Unit Tests', () {
    test('Build simple ADA transaction with change', () {
      final mockUtxos = [
        {
          "tx_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
          "tx_index": 0,
          "amount": [
            {"unit": "lovelace", "quantity": "25000000"} // 25 ADA
          ]
        }
      ];

      const validSender = "addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73";
      const validRec = "addr_test1qz2fxv2umyhttkxyxp8x0dlpdt3k6cwng5pxj3jhsydzer3pnzms9xmg9faasgytqqr30g0055g7s63kllcfv3w56v2qae5wrx";

      final result = TransactionBuilder.buildSimpleAdaTx(
        senderAddress: validSender,
        recipientAddress: validRec,
        sendLovelace: 5000000, // 5 ADA
        utxos: mockUtxos,
      );

      expect(result.sendLovelace, 5000000);
      expect(result.sendAda, 5.0);
      expect(result.feeLovelace, greaterThan(155381));
      expect(result.changeLovelace, 25000000 - 5000000 - result.feeLovelace);
      expect(result.rawCborHex.startsWith("TxBodyConway:"), isTrue);
    });

    test('Preserves exact Bech32 recipient and change address in CBOR', () {
      const senderAddr = "addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73";
      const recAddr = "addr_test1qz2fxv2umyhttkxyxp8x0dlpdt3k6cwng5pxj3jhsydzer3pnzms9xmg9faasgytqqr30g0055g7s63kllcfv3w56v2qae5wrx";
      final mockUtxos = [
        {
          "tx_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
          "tx_index": 0,
          "amount": [
            {"unit": "lovelace", "quantity": "50000000"} // 50 ADA
          ]
        }
      ];

      final result = TransactionBuilder.buildSimpleAdaTx(
        senderAddress: senderAddr,
        recipientAddress: recAddr,
        sendLovelace: 20000000, // 20 ADA
        utxos: mockUtxos,
      );

      if (!CardanoCoreBridge.isNativeAvailable) return;
      final parsed = CardanoCoreBridge.parseTransaction(result.rawCborHex, isTestnet: true);
      expect(parsed.recipientAddress, recAddr);
      expect(parsed.sendLovelace, 20000000);
      expect(parsed.outputs.length, 2);
      expect(parsed.outputs[1].address, senderAddr);
    });

    test('Throws error if UTXO balance is insufficient', () {
      final mockUtxos = [
        {
          "tx_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
          "tx_index": 0,
          "amount": [
            {"unit": "lovelace", "quantity": "2000000"} // 2 ADA
          ]
        }
      ];

      expect(
        () => TransactionBuilder.buildSimpleAdaTx(
          senderAddress: "addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73",
          recipientAddress: "addr_test1qz2fxv2umyhttkxyxp8x0dlpdt3k6cwng5pxj3jhsydzer3pnzms9xmg9faasgytqqr30g0055g7s63kllcfv3w56v2qae5wrx",
          sendLovelace: 10000000, // 10 ADA (exceeds balance)
          utxos: mockUtxos,
        ),
        throwsA(predicate((e) => e.toString().contains("không đủ"))),
      );
    });

    test('Build multi-asset transaction with multiple tokens and verify parsing', () {
      const senderAddr = "addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73";
      const recAddr = "addr_test1qz2fxv2umyhttkxyxp8x0dlpdt3k6cwng5pxj3jhsydzer3pnzms9xmg9faasgytqqr30g0055g7s63kllcfv3w56v2qae5wrx";

      final hosky = TokenAsset.fromUnit(
        unit: "a0028f350aaabe0545fdcb56b039dbb01871b6330ebe111f2dc26960484f534b59",
        quantity: BigInt.from(1000000),
        ticker: "HOSKY",
      );
      final snek = TokenAsset.fromUnit(
        unit: "279c909f348e533da5808898f87f9a14bb2c3dfbbacccd631d927a3f534e454b",
        quantity: BigInt.from(50000),
        ticker: "SNEK",
      );

      final mockUtxos = [
        {
          "tx_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
          "tx_index": 0,
          "amount": [
            {"unit": "lovelace", "quantity": "50000000"}, // 50 ADA
            {"unit": hosky.unit, "quantity": "1000000"},
            {"unit": snek.unit, "quantity": "50000"},
          ]
        }
      ];

      final itemsToSend = [
        TokenTransferItem(asset: hosky, sendQuantity: BigInt.from(300000)),
        TokenTransferItem(asset: snek, sendQuantity: BigInt.from(20000)),
      ];

      // Min-ADA for 2 tokens: 1,300,000 Lovelace (1.3 ADA)
      final expectedMinAda = TransactionBuilder.calculateMinUtxoLovelace(2);
      expect(expectedMinAda, 1300000);

      final result = TransactionBuilder.buildTransaction(
        senderAddress: senderAddr,
        recipientAddress: recAddr,
        sendLovelace: 0, // Should auto-elevate to min ADA
        tokensToSend: itemsToSend,
        utxos: mockUtxos,
      );

      // ignore: avoid_print
      print("SAMPLE_TOKEN_CBOR: " + result.rawCborHex);

      expect(result.sendLovelace, expectedMinAda);
      expect(result.sentTokens.length, 2);
      expect(result.changeTokens.length, 2);

      // Verify change tokens: 700k HOSKY and 30k SNEK
      final hoskyChange = result.changeTokens.firstWhere((t) => t.unit == hosky.unit);
      expect(hoskyChange.sendQuantity, BigInt.from(700000));
      final snekChange = result.changeTokens.firstWhere((t) => t.unit == snek.unit);
      expect(snekChange.sendQuantity, BigInt.from(30000));

      // Phân tích cú pháp CBOR bằng Bridge Core
      if (!CardanoCoreBridge.isNativeAvailable) return;
      final parsed = CardanoCoreBridge.parseTransaction(result.rawCborHex, isTestnet: true);
      expect(parsed.outputs.length, 2);
      expect(parsed.outputs[0].address, recAddr);
      expect(parsed.outputs[0].tokens.length, 2);
      expect(parsed.outputs[0].tokens.any((t) => t.assetNameUtf8 == "HOSKY" && t.quantity == 300000), isTrue);
      expect(parsed.outputs[0].tokens.any((t) => t.assetNameUtf8 == "SNEK" && t.quantity == 20000), isTrue);

      expect(parsed.outputs[1].address, senderAddr);
      expect(parsed.outputs[1].tokens.length, 2);
      expect(parsed.outputs[1].tokens.any((t) => t.assetNameUtf8 == "HOSKY" && t.quantity == 700000), isTrue);
      expect(parsed.outputs[1].tokens.any((t) => t.assetNameUtf8 == "SNEK" && t.quantity == 30000), isTrue);
    });

    test('Throws error if token balance is insufficient', () {
      final hosky = TokenAsset.fromUnit(
        unit: "a0028f350aaabe0545fdcb56b039dbb01871b6330ebe111f2dc26960484f534b59",
        quantity: BigInt.from(100),
        ticker: "HOSKY",
      );
      final mockUtxos = [
        {
          "tx_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
          "tx_index": 0,
          "amount": [
            {"unit": "lovelace", "quantity": "50000000"},
            {"unit": hosky.unit, "quantity": "100"},
          ]
        }
      ];

      expect(
        () => TransactionBuilder.buildTransaction(
          senderAddress: "addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73",
          recipientAddress: "addr_test1qz2fxv2umyhttkxyxp8x0dlpdt3k6cwng5pxj3jhsydzer3pnzms9xmg9faasgytqqr30g0055g7s63kllcfv3w56v2qae5wrx",
          sendLovelace: 2000000,
          tokensToSend: [TokenTransferItem(asset: hosky, sendQuantity: BigInt.from(500))],
          utxos: mockUtxos,
        ),
        throwsA(predicate((e) => e.toString().contains("không đủ"))),
      );
    });

    test('Security M4: Rejects truncated Bech32 addresses containing ellipsis (...)', () {
      final mockUtxos = [
        {
          "tx_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
          "tx_index": 0,
          "amount": [
            {"unit": "lovelace", "quantity": "25000000"}
          ]
        }
      ];
      expect(
        () => TransactionBuilder.buildSimpleAdaTx(
          senderAddress: "addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73",
          recipientAddress: "addr_test1vp8d92...",
          sendLovelace: 5000000,
          utxos: mockUtxos,
        ),
        throwsA(predicate((e) => e.toString().contains("bị cắt rút gọn"))),
      );
    });
  });

  group('Hot Wallet Migration & Persistence Tests', () {
    test('Preserves existing watched address and auto-migrates to Schema v2', () async {
      final migration = HotMigrationService();
      const testAddr = "addr_test1qrx982347923749823749823479";

      // 1. Simulate existing v1 install with saved watched address but no schema version
      SharedPreferences.setMockInitialValues({
        HotMigrationService.keyWatchedAddress: testAddr,
      });

      final vBefore = await migration.getSchemaVersion();
      expect(vBefore, 1);

      // 2. Run migration
      final migrated = await migration.runMigrationIfNeeded();
      expect(migrated, isTrue);

      final vAfter = await migration.getSchemaVersion();
      expect(vAfter, HotMigrationService.currentSchemaVersion);

      // 3. Verify watched address is 100% preserved
      final state = await migration.loadSavedState();
      expect(state['watchedAddress'], testAddr);
      expect(state['network'], CardanoNetwork.preprod);
    });

    test('Exports backup and successfully restores watch config', () async {
      final migration = HotMigrationService();
      await migration.saveState(
        watchedAddress: "addr_test1qqqqqqqqqqqqqqqqqqqqqqqqq",
        network: CardanoNetwork.mainnet,
        apiKey: "mainnet_key_12345",
        balanceAda: 100.5,
      );

      // Default exportBackup() MUST omit api_key for privacy
      final defaultBackup = await migration.exportBackup();
      expect(defaultBackup.contains("mainnet_key_12345"), isFalse);

      final backupStr = await migration.exportBackup(includeApiKey: true);
      expect(backupStr, contains("CARDANO_HOT_BACKUP"));
      expect(backupStr, contains("mainnet_key_12345"));

      // Clear storage
      SharedPreferences.setMockInitialValues({});
      final stateBefore = await migration.loadSavedState();
      expect(stateBefore['watchedAddress'], isNull);

      // Restore
      final restored = await migration.importBackup(backupStr);
      expect(restored, isTrue);

      final stateAfter = await migration.loadSavedState();
      expect(stateAfter['watchedAddress'], "addr_test1qqqqqqqqqqqqqqqqqqqqqqqqq");
      expect(stateAfter['network'], CardanoNetwork.mainnet);
      expect(stateAfter['apiKey'], "mainnet_key_12345");
      expect(stateAfter['cachedBalance'], 100.5);
    });
  });

  group('Hot Update Service Tests', () {
    test('Accurately detects newer vs older versions', () {
      expect(HotUpdateService.isNewerVersion("1.2.0", "1.1.0"), isTrue);
      expect(HotUpdateService.isNewerVersion("v1.1.1", "1.1.0"), isTrue);
      expect(HotUpdateService.isNewerVersion("2.0.0", "1.9.9"), isTrue);
      expect(HotUpdateService.isNewerVersion("1.1.0", "1.1.0"), isFalse);
      expect(HotUpdateService.isNewerVersion("1.0.0", "1.1.0"), isFalse);
    });

    test('Check for update with mock release and simulate download', () async {
      final updateService = HotUpdateService();
      final update = await updateService.checkForUpdate(mockLatestVersion: "2.0.23");

      expect(update.hasUpdate, isTrue);
      expect(update.latestVersion, "2.0.23");
      expect(update.currentVersion, "2.0.22");

      final progressReports = <double>[];
      await updateService.downloadAndInstallUpdate(
        update,
        onProgress: (p, s) => progressReports.add(p),
      );

      expect(progressReports.isNotEmpty, isTrue);
      expect(progressReports.last, 1.0);
    });
  });

  group('Blockfrost Client Tests', () {
    test('Network base URLs', () {
      final clientPreprod = BlockfrostClient(network: CardanoNetwork.preprod);
      expect(clientPreprod.baseUrl, "https://cardano-preprod.blockfrost.io/api/v0");

      final clientMainnet = BlockfrostClient(network: CardanoNetwork.mainnet);
      expect(clientMainnet.baseUrl, "https://cardano-mainnet.blockfrost.io/api/v0");
    });
  });

  group('Hot Wallet Staking Reward & Withdrawal Tests', () {
    test('Query and parse staking rewards info from BlockfrostClient', () async {
      final client = BlockfrostClient(network: CardanoNetwork.preprod, allowMockFallback: true);
      final stakeAddr = await client.getStakeAddress("addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73");
      expect(stakeAddr, isNotNull);
      expect(stakeAddr!.startsWith("stake_test1"), isTrue);

      final accountInfo = await client.getAccountInfo(stakeAddr);
      expect(accountInfo, isNotNull);
      expect(accountInfo!['active'], isTrue);
      expect(accountInfo['withdrawable_amount'], isNotNull);
      final withdrawable = int.parse(accountInfo['withdrawable_amount'].toString());
      expect(withdrawable, greaterThan(0));
    });

    test('Build Conway Staking Reward Withdrawal transaction with auto-calculated fee', () {
      const senderAddr = "addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73";
      const stakeAddr = "stake_test1upxuru4u5twhwjxq5na0xtczckl85fgyxhplnn4jdmqrsaqm46y5m";
      final mockUtxos = [
        {
          "tx_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
          "tx_index": 0,
          "amount": [
            {"unit": "lovelace", "quantity": "10000000"} // 10 ADA UTXO
          ]
        }
      ];

      const rewardLovelace = 15800000; // 15.8 ADA rewards
      final result = TransactionBuilder.buildRewardWithdrawalTx(
        senderAddress: senderAddr,
        stakeAddress: stakeAddr,
        withdrawLovelace: rewardLovelace,
        utxos: mockUtxos,
      );

      expect(result.isWithdrawal, isTrue);
      expect(result.withdrawLovelace, rewardLovelace);
      expect(result.withdrawAda, 15.8);
      expect(result.feeLovelace, 195000); // Auto-calculated fee ~0.195 ADA
      expect(result.feeAda, 0.195);
      // Net reward = 15,800,000 - 195,000 = 15,605,000 Lovelace.
      // Total output = Input (10,000,000) + Net Reward (15,605,000) = 25,605,000 Lovelace
      expect(result.sendLovelace, 10000000 + (rewardLovelace - 195000));
      expect(result.rawCborHex.startsWith("TxBodyConwayWithdrawal:"), isTrue);
      print("SAMPLE_WITHDRAWAL_CBOR: ${result.rawCborHex}");
    });

    test('Reject withdrawal when reward amount is less than network fee', () {
      const senderAddr = "addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73";
      const stakeAddr = "stake_test1upxuru4u5twhwjxq5na0xtczckl85fgyxhplnn4jdmqrsaqm46y5m";
      final mockUtxos = [
        {
          "tx_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
          "tx_index": 0,
          "amount": [
            {"unit": "lovelace", "quantity": "10000000"}
          ]
        }
      ];

      // Small reward: 100,000 Lovelace (0.1 ADA) < 195,000 Lovelace fee
      expect(
        () => TransactionBuilder.buildRewardWithdrawalTx(
          senderAddress: senderAddr,
          stakeAddress: stakeAddr,
          withdrawLovelace: 100000,
          utxos: mockUtxos,
        ),
        throwsA(predicate((e) => e.toString().contains("không đủ chi trả phí"))),
      );
    });

    test('Withdraw reward to custom destination address', () {
      const senderAddr = "addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73";
      const stakeAddr = "stake_test1upxuru4u5twhwjxq5na0xtczckl85fgyxhplnn4jdmqrsaqm46y5m";
      const customDest = "addr_test1qz2fxv2umyhttkxyxp8x0dlpdt3k6cwng5pxj3jhsydzer3pnzms9xmg9faasgytqqr30g0055g7s63kllcfv3w56v2qae5wrx";
      final mockUtxos = [
        {
          "tx_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
          "tx_index": 0,
          "amount": [
            {"unit": "lovelace", "quantity": "5000000"}
          ]
        }
      ];

      final result = TransactionBuilder.buildRewardWithdrawalTx(
        senderAddress: senderAddr,
        stakeAddress: stakeAddr,
        withdrawLovelace: 20000000,
        utxos: mockUtxos,
        destinationAddress: customDest,
      );

      expect(result.inputsUsed.length, 1);
      expect(result.sendLovelace, 5000000 + 20000000 - 195000);
      expect(result.rawCborHex.contains("TxBodyConwayWithdrawal:"), isTrue);
    });

    test('HotWalletNotifier tracks reward and builds withdrawal transaction', () async {
      final client = BlockfrostClient(network: CardanoNetwork.preprod, allowMockFallback: true);
      final notifier = HotWalletNotifier(client: client);
      notifier.setWatchedAddress("addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73");

      await notifier.fetchBalance();
      await notifier.fetchRewardInfo();

      final state = notifier.state;
      expect(state.stakeAddress, isNotNull);
      expect(state.withdrawableRewardLovelace, greaterThan(0));
      expect(state.withdrawableRewardAda, greaterThan(0));

      final tx = await notifier.prepareRewardWithdrawalTransaction();
      expect(tx.isWithdrawal, isTrue);
      expect(tx.rawCborHex.startsWith("TxBodyConwayWithdrawal:"), isTrue);
      expect(notifier.state.lastBuiltTx, isNotNull);
    });

    test('Build Conway Stake Deregistration transaction with deposit refund and remaining rewards', () {
      const senderAddr = "addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73";
      const stakeAddr = "stake_test1upxuru4u5twhwjxq5na0xtczckl85fgyxhplnn4jdmqrsaqm46y5m";
      final mockUtxos = [
        {
          "tx_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
          "tx_index": 0,
          "amount": [
            {"unit": "lovelace", "quantity": "5000000"} // 5 ADA
          ]
        }
      ];

      const withdrawLovelace = 15780000; // 15.78 ADA
      final result = TransactionBuilder.buildStakeDeregistrationTx(
        senderAddress: senderAddr,
        stakeAddress: stakeAddr,
        withdrawLovelace: withdrawLovelace,
        utxos: mockUtxos,
      );

      expect(result.isDeregistration, isTrue);
      expect(result.depositRefundLovelace, 2000000);
      expect(result.depositRefundAda, 2.0);
      expect(result.withdrawLovelace, withdrawLovelace);
      expect(result.feeLovelace, 195000);
      // Net send = 5,000,000 + 15,780,000 + 2,000,000 - 195,000 = 22,585,000
      expect(result.sendLovelace, 5000000 + withdrawLovelace + 2000000 - 195000);
      expect(result.rawCborHex.startsWith("TxBodyConwayWithdrawal:"), isTrue);
      expect(result.inputsUsed.length, 1);
    });

    test('Build Conway Stake Deregistration transaction when reward is 0 (refund only 2 ADA deposit)', () {
      const senderAddr = "addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73";
      const stakeAddr = "stake_test1upxuru4u5twhwjxq5na0xtczckl85fgyxhplnn4jdmqrsaqm46y5m";
      final mockUtxos = [
        {
          "tx_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
          "tx_index": 0,
          "amount": [
            {"unit": "lovelace", "quantity": "3000000"} // 3 ADA
          ]
        }
      ];

      final result = TransactionBuilder.buildStakeDeregistrationTx(
        senderAddress: senderAddr,
        stakeAddress: stakeAddr,
        withdrawLovelace: 0,
        utxos: mockUtxos,
      );

      expect(result.isDeregistration, isTrue);
      expect(result.depositRefundLovelace, 2000000);
      expect(result.withdrawLovelace, 0);
      expect(result.feeLovelace, 195000);
      // Net send = 3,000,000 + 0 + 2,000,000 - 195,000 = 4,805,000
      expect(result.sendLovelace, 3000000 + 2000000 - 195000);
      expect(result.rawCborHex.startsWith("TxBodyConwayWithdrawal:"), isTrue);
    });

    test('Build Conway Stake Deregistration transaction to custom destination address', () {
      const senderAddr = "addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73";
      const stakeAddr = "stake_test1upxuru4u5twhwjxq5na0xtczckl85fgyxhplnn4jdmqrsaqm46y5m";
      const customDest = "addr_test1qz2fxv2umyhttkxyxp8x0dlpdt3k6cwng5pxj3jhsydzer3pnzms9xmg9faasgytqqr30g0055g7s63kllcfv3w56v2qae5wrx";
      final mockUtxos = [
        {
          "tx_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
          "tx_index": 0,
          "amount": [
            {"unit": "lovelace", "quantity": "4000000"}
          ]
        }
      ];

      final result = TransactionBuilder.buildStakeDeregistrationTx(
        senderAddress: senderAddr,
        stakeAddress: stakeAddr,
        withdrawLovelace: 5000000,
        utxos: mockUtxos,
        destinationAddress: customDest,
      );

      expect(result.isDeregistration, isTrue);
      expect(result.sendLovelace, 4000000 + 5000000 + 2000000 - 195000);
      expect(result.rawCborHex.startsWith("TxBodyConwayWithdrawal:"), isTrue);
    });

    test('Build Conway Stake Deregistration transaction correctly encodes 64-bit amounts (> 4294 ADA)', () {
      const senderAddr = "addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73";
      const stakeAddr = "stake_test1upxuru4u5twhwjxq5na0xtczckl85fgyxhplnn4jdmqrsaqm46y5m";
      // 28,000 ADA UTXO = 28,000,000,000 Lovelace (exceeds 32-bit int 4,294,967,295)
      final largeUtxos = [
        {
          "tx_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
          "tx_index": 0,
          "amount": [
            {"unit": "lovelace", "quantity": "28000000000"}
          ]
        }
      ];

      final result = TransactionBuilder.buildStakeDeregistrationTx(
        senderAddress: senderAddr,
        stakeAddress: stakeAddr,
        withdrawLovelace: 0,
        utxos: largeUtxos,
      );

      expect(result.isDeregistration, isTrue);
      // Net Output = 28,000,000,000 + 2,000,000 - 195,000 = 28,001,805,000 Lovelace
      expect(result.sendLovelace, 28001805000);
      // 28,001,805,000 in hex is 0x068509a2c8. In 64-bit CBOR: 1b 000000068509a2c8
      final hex = result.rawCborHex;
      expect(hex.contains("1b000000068509a2c8"), isTrue);
    });

    test('Throws error when trying to deregister stake with no UTXOs', () {
      const senderAddr = "addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73";
      const stakeAddr = "stake_test1upxuru4u5twhwjxq5na0xtczckl85fgyxhplnn4jdmqrsaqm46y5m";

      expect(
        () => TransactionBuilder.buildStakeDeregistrationTx(
          senderAddress: senderAddr,
          stakeAddress: stakeAddr,
          withdrawLovelace: 10000000,
          utxos: [],
        ),
        throwsA(predicate((e) => e.toString().contains("Ví không có UTXO khả dụng để tạo giao dịch."))),
      );
    });

    test('HotWalletNotifier prepares deregistration transaction', () async {
      final client = BlockfrostClient(network: CardanoNetwork.preprod, allowMockFallback: true);
      final notifier = HotWalletNotifier(client: client);
      notifier.setWatchedAddress("addr_test1qqe7la8397klhm56gnqz029da79jgz249fzemm7j2uu4st2dc8etegkawayvpf867vhs93d70gjsgdwrl88tymkq8p6qec0p73");

      await notifier.fetchBalance();
      await notifier.fetchRewardInfo();

      await notifier.prepareStakeDeregistrationTransaction();
      expect(notifier.state.lastBuiltTx, isNotNull);
    });

    test('Security M3 & M2: Preserves Native Tokens during withdrawal and blocks mismatched signed TxBody before broadcast', () async {
      const phrase = "test walk nut penalty hip pave soap entry language right filter choice";
      final coldWallet = CardanoCoreBridge.createWallet(phrase, isTestnet: true);
      final hoskyUnit = "a0028f350aaabe0545fdcb56b039dbb01871b6330ebe111f2dc26960484f534b59";

      final tokenUtxos = [
        {
          "tx_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0",
          "tx_index": 0,
          "amount": [
            {"unit": "lovelace", "quantity": "10000000"},
            {"unit": hoskyUnit, "quantity": "777000"},
          ]
        }
      ];

      final withdrawalTx = TransactionBuilder.buildRewardWithdrawalTx(
        senderAddress: coldWallet.paymentAddress,
        stakeAddress: coldWallet.stakeAddress,
        withdrawLovelace: 5000000,
        utxos: tokenUtxos,
      );

      // Must preserve 100% of HOSKY policyId & assetName in CBOR output
      expect(withdrawalTx.rawCborHex.toLowerCase(), contains("a0028f350aaabe0545fdcb56b039dbb01871b6330ebe111f2dc26960"));
      expect(withdrawalTx.rawCborHex.toLowerCase(), contains("484f534b59"));
      if (CardanoCoreBridge.isNativeAvailable) {
        final parsed = CardanoCoreBridge.parseTransaction(withdrawalTx.rawCborHex, isTestnet: true);
        expect(parsed.outputs.first.tokens.length, 1);
        expect(parsed.outputs.first.tokens.first.quantity, 777000);
      }

      // M2: Verify HotWalletNotifier.submitSignedTx rejects signed tx whose body hash != lastBuiltTx
      final client = BlockfrostClient(network: CardanoNetwork.preprod, allowMockFallback: true);
      final notifier = HotWalletNotifier(client: client);
      notifier.setWatchedAddress(coldWallet.paymentAddress);
      await notifier.fetchBalance();
      await notifier.prepareTransaction(recipient: coldWallet.paymentAddress, amountAda: 5.0);

      // Sign a DIFFERENT transaction (sending 8 ADA instead of 5 ADA)
      final forgedUnsigned = CardanoCoreBridge.createSampleConwayTx(coldWallet.paymentAddress, 8000000, 180000);
      final forgedSigned = CardanoCoreBridge.signTransaction(forgedUnsigned, phrase, isTestnet: true);

      await expectLater(
        () => notifier.submitSignedTx(forgedSigned),
        throwsA(predicate((e) => e.toString().contains("KHÔNG KHỚP"))),
      );
      expect(notifier.state.errorMessage, contains("CẢNH BÁO AN NINH NGHIÊM TRỌNG"));
    });
  });

  group('Hot Wallet UI Smoke Test', () {
    testWidgets('Hot Wallet App renders properly', (WidgetTester tester) async {
      await tester.pumpWidget(
        const ProviderScope(
          child: CardanoHotApp(),
        ),
      );

      await tester.pump();
      expect(find.byType(CardanoHotApp), findsOneWidget);
    });

    testWidgets('WithdrawRewardScreen renders properly', (WidgetTester tester) async {
      await tester.pumpWidget(
        const ProviderScope(
          child: MaterialApp(
            home: WithdrawRewardScreen(),
          ),
        ),
      );
      await tester.pump();
      expect(find.text("Rút Thưởng Staking"), findsOneWidget);
    });

    testWidgets('DeregisterStakeScreen renders properly', (WidgetTester tester) async {
      await tester.pumpWidget(
        const ProviderScope(
          child: MaterialApp(
            home: DeregisterStakeScreen(),
          ),
        ),
      );
      await tester.pump();
      expect(find.text("Hủy Stake & Hoàn Cọc"), findsOneWidget);
      expect(find.text("CẢNH BÁO QUAN TRỌNG VỀ HỦY STAKE"), findsOneWidget);
      expect(find.text("TỔNG DỰ KIẾN NHẬN VỀ"), findsOneWidget);
    });
  });
}
