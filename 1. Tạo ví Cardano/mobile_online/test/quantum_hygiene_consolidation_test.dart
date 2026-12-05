import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:cardano_airgap_bridge/cardano_airgap_bridge.dart';
import 'package:mobile_online/core/network/blockfrost_client.dart';
import 'package:mobile_online/core/tx/tx_builder.dart';
import 'package:mobile_online/presentation/providers/hot_wallet_provider.dart';

class _MockQuantumBlockfrostClient extends BlockfrostClient {
  final Map<String, List<Map<String, dynamic>>> utxosByAddress;
  final Map<String, bool> spentByAddress;

  _MockQuantumBlockfrostClient({
    required this.utxosByAddress,
    required this.spentByAddress,
  });

  @override
  Future<List<Map<String, dynamic>>> getUtxos(String address) async {
    return utxosByAddress[address] ?? [];
  }

  @override
  Future<List<String>> getAccountAddresses(String stakeAddress) async {
    return utxosByAddress.keys.toList();
  }

  @override
  Future<bool?> hasAddressSpent(String address) async {
    return spentByAddress[address] ?? false;
  }

  @override
  Future<int> getLatestSlot() async => 145000000;
}

void main() {
  const testMnemonic = 'test walk nut penalty hip pave soap entry language right filter choice';
  late WalletKeysInfo w0;
  late WalletKeysInfo w1;
  late WalletKeysInfo w2;
  late WalletKeysInfo recipient;

  setUpAll(() {
    TestWidgetsFlutterBinding.ensureInitialized();
    SharedPreferences.setMockInitialValues({});
    w0 = CardanoCoreBridge.createWallet(testMnemonic, isTestnet: true, accountIndex: 0, addressIndex: 0, useIcarus: true);
    w1 = CardanoCoreBridge.createWallet(testMnemonic, isTestnet: true, accountIndex: 0, addressIndex: 1, useIcarus: true);
    w2 = CardanoCoreBridge.createWallet(testMnemonic, isTestnet: true, accountIndex: 0, addressIndex: 2, useIcarus: true);
    recipient = CardanoCoreBridge.createWallet(
      'abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about',
      isTestnet: true,
      accountIndex: 0,
      addressIndex: 0,
      useIcarus: true,
    );
  });

  test('Single-Address UTxO isolation: mỗi địa chỉ cùng Account chỉ hiện số dư riêng, không cộng trùng portfolio', () async {
    final mockClient = _MockQuantumBlockfrostClient(
      utxosByAddress: {
        w0.paymentAddress: [
          {
            'tx_hash': '11' * 32,
            'tx_index': 0,
            'amount': [
              {'unit': 'lovelace', 'quantity': '10000000'},
            ],
          }
        ],
        w1.paymentAddress: [
          {
            'tx_hash': '22' * 32,
            'tx_index': 0,
            'amount': [
              {'unit': 'lovelace', 'quantity': '25000000'},
            ],
          }
        ],
      },
      spentByAddress: {
        w0.paymentAddress: true,
        w1.paymentAddress: false,
      },
    );

    final notifier = HotWalletNotifier(client: mockClient);
    notifier.addWatchedWallet(w0.paymentAddress, name: 'Nhánh 0/0');
    await notifier.fetchBalance();
    expect(notifier.state.totalLovelace, 10000000);
    expect(notifier.state.utxos.length, 1);
    expect(notifier.state.utxos.first['source_address'], w0.paymentAddress);

    notifier.addWatchedWallet(w1.paymentAddress, name: 'Nhánh 0/1 Ngủ Đông');
    await notifier.fetchBalance();
    await notifier.fetchAllBalances();

    expect(notifier.state.totalLovelace, 25000000);
    // Tổng danh mục phải là 10 + 25 = 35 ADA (KHÔNG bị cộng trùng thành 70 ADA!)
    expect(notifier.state.totalPortfolioAda, closeTo(35.0, 0.0001));
  });

  test('Tích chọn gom đa địa chỉ & xoay địa chỉ nhận tiền thừa (Change Address)', () async {
    final mockClient = _MockQuantumBlockfrostClient(
      utxosByAddress: {
        w0.paymentAddress: [
          {
            'tx_hash': 'aa' * 32,
            'tx_index': 0,
            'amount': [
              {'unit': 'lovelace', 'quantity': '10000000'},
            ],
          }
        ],
        w1.paymentAddress: [
          {
            'tx_hash': 'bb' * 32,
            'tx_index': 0,
            'amount': [
              {'unit': 'lovelace', 'quantity': '50000000'}, // Ngủ đông - không tích chọn!
            ],
          }
        ],
        w2.paymentAddress: [
          {
            'tx_hash': 'cc' * 32,
            'tx_index': 0,
            'amount': [
              {'unit': 'lovelace', 'quantity': '12000000'},
            ],
          }
        ],
      },
      spentByAddress: {
        w0.paymentAddress: true,
        w1.paymentAddress: false,
        w2.paymentAddress: false,
      },
    );

    final branches = await mockClient.getAccountBranchSummaries(w0.paymentAddress);
    expect(branches.length, 3);
    expect(branches.first.address, w0.paymentAddress);
    expect(branches.first.isVkeyExposed, isTrue);

    // Người dùng CHỈ tích chọn 0/0 và 0/2 (bỏ qua 0/1 ngủ đông) và xoay tiền thừa sang w1 (sạch)
    final selectedUtxos = [
      ...branches.firstWhere((b) => b.address == w0.paymentAddress).utxos,
      ...branches.firstWhere((b) => b.address == w2.paymentAddress).utxos,
    ];

    final built = TransactionBuilder.buildTransaction(
      senderAddress: w0.paymentAddress,
      recipientAddress: recipient.paymentAddress,
      sendLovelace: 15000000, // 15 ADA (bắt buộc cần cả 0/0 + 0/2)
      tokensToSend: const [],
      utxos: selectedUtxos,
      changeAddress: w1.paymentAddress,
    );

    expect(built.rawCborHex.contains('|inputs:'), isTrue);
    final inputsPart = built.rawCborHex.split('|inputs:').last;
    expect(inputsPart.contains(w0.paymentAddress), isTrue);
    expect(inputsPart.contains(w2.paymentAddress), isTrue);
    // Địa chỉ ngủ đông w1 KHÔNG được nằm trong danh sách input ký!
    expect(inputsPart.contains(w1.paymentAddress), isFalse);
    expect(built.changeLovelace, greaterThan(6000000));
  });
}
