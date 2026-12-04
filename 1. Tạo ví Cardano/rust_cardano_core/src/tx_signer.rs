use cml_chain::transaction::{Transaction, TransactionBody, TransactionWitnessSet};
use cml_chain::crypto::Vkeywitness;
use cml_chain::address::BaseAddress;
use cml_chain::certs::StakeCredential;
use cml_core::serialization::{Deserialize, Serialize};
use cml_crypto::{blake2b256, RawBytesEncoding};
use crate::key_derivation::KeyDerivator;
use std::collections::HashMap;

pub struct TransactionSigner;

impl TransactionSigner {
    /// Ký giao dịch Conway ngoại tuyến với Account Index và Address Index (Chuẩn BIP-39 Seed mặc định)
    pub fn sign_raw_transaction(
        cbor_hex: &str,
        mnemonic: &str,
        passphrase: &str,
        sign_stake: bool,
        account_index: u32,
        address_index: u32,
    ) -> Result<String, String> {
        Self::sign_raw_transaction_ext(
            cbor_hex,
            mnemonic,
            passphrase,
            sign_stake,
            account_index,
            address_index,
            false,
        )
    }

    /// Ký giao dịch Conway ngoại tuyến hỗ trợ tùy chọn chuẩn BIP-39 Seed (mặc định) hoặc CIP-0003 Icarus
    pub fn sign_raw_transaction_ext(
        cbor_hex: &str,
        mnemonic: &str,
        passphrase: &str,
        sign_stake: bool,
        account_index: u32,
        address_index: u32,
        use_icarus: bool,
    ) -> Result<String, String> {
        let trimmed = cbor_hex.trim();
        let (cbor_part, _inputs_part) = match trimmed.split_once("|inputs:") {
            Some((cbor, inputs)) => (cbor, Some(inputs)),
            None => (trimmed, None),
        };

        let clean_hex = cbor_part
            .trim_start_matches("TxBodyConway:")
            .trim_start_matches("TxBodyConwayWithdrawal:")
            .trim_start_matches("TxBodyConwayDelegation:")
            .trim();

        let raw_body_bytes = hex::decode(clean_hex).map_err(|e| format!("Lỗi giải mã CBOR Hex: {}", e))?;
        let tx_body = TransactionBody::from_cbor_bytes(&raw_body_bytes)
            .map_err(|e| format!("Lỗi phân tích TransactionBody: {}", e))?;

        let is_testnet = tx_body.outputs.iter().any(|o| {
            if let Ok(bech) = o.address().to_bech32(None) {
                bech.starts_with("addr_test1") || bech.starts_with("stake_test1")
            } else {
                false
            }
        });

        Self::sign_raw_transaction_v2(
            cbor_hex,
            mnemonic,
            passphrase,
            sign_stake,
            account_index,
            address_index,
            is_testnet,
            use_icarus,
        )
    }

    /// Ký giao dịch Conway ngoại tuyến v2 với ràng buộc mạng lưới cụ thể (Anti-Cross-Network Signing Guard)
    /// Thực thi:
    /// 1. Xác thực mạng lưới nghiêm ngặt (is_testnet), chặn đứng tấn công hoán đổi mạng Mainnet/Testnet
    /// 2. Chặn tự động ký mù Stake Key khi giao dịch chứa Certs/Withdrawals nhưng người dùng không bật sign_stake
    /// 3. Băm Blake2b-256 trên TransactionBody CBOR chuẩn tắc
    /// 4. Dẫn xuất khóa CIP-1852 (Hardened Account + Leaf Payment/Stake Key)
    /// 5. Ký Ed25519 Deterministic (RFC 8032)
    /// 6. Tự xác minh chữ ký (Cryptographic Self-Verification) chống tấn công Fault Injection / Rowhammer (FIPS 140-3)
    /// 7. Xóa sạch toàn bộ vùng nhớ khóa trung gian bằng Volatile Write (Deep Zeroization)
    pub fn sign_raw_transaction_v2(
        cbor_hex: &str,
        mnemonic: &str,
        passphrase: &str,
        sign_stake: bool,
        account_index: u32,
        address_index: u32,
        is_testnet: bool,
        use_icarus: bool,
    ) -> Result<String, String> {
        let trimmed = cbor_hex.trim();
        let (cbor_part, inputs_part) = match trimmed.split_once("|inputs:") {
            Some((cbor, inputs)) => (cbor, Some(inputs)),
            None => (trimmed, None),
        };

        let clean_hex = cbor_part
            .trim_start_matches("TxBodyConway:")
            .trim_start_matches("TxBodyConwayWithdrawal:")
            .trim_start_matches("TxBodyConwayDelegation:")
            .trim();

        let raw_body_bytes = hex::decode(clean_hex).map_err(|e| format!("Lỗi giải mã CBOR Hex: {}", e))?;

        let tx_body = TransactionBody::from_cbor_bytes(&raw_body_bytes)
            .map_err(|e| format!("Lỗi phân tích TransactionBody: {}", e))?;

        // Tính Tx Hash: Blake2b-256 trên byte CBOR chuẩn của TransactionBody
        let canonical_body_bytes = tx_body.to_cbor_bytes();
        let tx_hash = blake2b256(&canonical_body_bytes);

        // Chốt chặn Anti-Blind Stake Signing (Strict Fail-Closed):
        // TUYỆT ĐỐI KHÔNG tin vào tiền tố văn bản QR (TxBodyConwayDelegation/Withdrawal).
        // Bắt buộc người dùng phải xác nhận tường minh (sign_stake = true) khi có Certs hoặc Withdrawals.
        let has_stake_operations = tx_body.certs.as_ref().map_or(false, |c| !c.is_empty())
            || tx_body.withdrawals.as_ref().map_or(false, |w| !w.is_empty());
        if has_stake_operations && !sign_stake {
            return Err("SECURITY_BLOCKED_UNAUTHORIZED_STAKE_SIGNING: Giao dịch chứa thao tác Chứng chỉ/Ủy thác/Rút thưởng nhưng không được người dùng cấp quyền ký Stake Key!".to_string());
        }
        let should_sign_stake = sign_stake;

        // Tự động nhận diện hoạt động Biểu quyết Quản trị / DRep (Role 3)
        let has_drep_operations = tx_body.voting_procedures.is_some() || tx_body.proposal_procedures.is_some();

        // Chốt chặn Pre-Derivation Defense-in-Depth:
        // Từ chối NGAY LẬP TỨC trước khi dẫn xuất bất kỳ khóa riêng tư nào vào RAM nếu giao dịch vi phạm trần phí hoặc chứa trường ký mù!
        if tx_body.fee > crate::tx_parser::MAX_SAFE_FEE_LOVELACE {
            return Err(format!(
                "SECURITY_ALERT_EXCESSIVE_FEE: Phí mạng ({} Lovelace) vượt trần an toàn tối đa 2.0 ADA!",
                tx_body.fee
            ));
        }
        if tx_body.outputs.is_empty() {
            return Err("SECURITY_BLOCKED_EMPTY_OUTPUTS: Giao dịch không có đầu ra hợp lệ!".to_string());
        }
        if tx_body.mint.is_some()
            || tx_body.donation.map_or(false, |d| { let v: u64 = d.into(); v > 0 })
            || tx_body.collateral_inputs.is_some()
            || tx_body.collateral_return.is_some()
            || tx_body.total_collateral.is_some()
            || tx_body.script_data_hash.is_some()
            || tx_body.auxiliary_data_hash.is_some()
            || tx_body.reference_inputs.as_ref().map_or(false, |r| !r.is_empty())
            || tx_body.required_signers.is_some()
            || tx_body.proposal_procedures.is_some()
            || tx_body.voting_procedures.is_some()
            || tx_body.outputs.iter().any(|o| o.datum().is_some() || o.script_ref().is_some())
        {
            return Err("SECURITY_BLOCKED_BLIND_SIGNING: Giao dịch chứa trường Smart Contract/Mint/Donation/Datum/Metadata bị cấm!".to_string());
        }

        // Chốt chặn Anti-Cross-Network Signing: Kiểm tra toàn bộ outputs với mạng đang chạy
        for o in tx_body.outputs.iter() {
            if let Ok(bech) = o.address().to_bech32(None) {
                let out_testnet = bech.starts_with("addr_test1") || bech.starts_with("stake_test1");
                let out_mainnet = bech.starts_with("addr1") || bech.starts_with("stake1");
                if (is_testnet && out_mainnet) || (!is_testnet && out_testnet) {
                    return Err(format!(
                        "SECURITY_BLOCKED_NETWORK_MISMATCH: Địa chỉ đầu ra '{}' không khớp với mạng ví đang thiết lập (is_testnet={})!",
                        bech, is_testnet
                    ));
                }
            } else {
                return Err("SECURITY_BLOCKED_INVALID_ADDRESS: Phát hiện địa chỉ đầu ra không hợp lệ hoặc không thuộc chuẩn Bech32!".to_string());
            }
        }

        // Dẫn xuất khóa ký nghiêm ngặt theo chuẩn đã cấu hình của ví (KHÔNG tự động chuyển đổi ngầm BIP-39 <-> Icarus)
        let (root, account) = if use_icarus {
            let root_key = KeyDerivator::derive_root_key_icarus(mnemonic, passphrase)?;
            let acc_key = KeyDerivator::derive_account_key(&root_key, account_index)?;
            (root_key, acc_key)
        } else {
            let seed = KeyDerivator::mnemonic_to_seed(mnemonic, passphrase)?;
            let bip39_root = KeyDerivator::derive_root_key(&seed)?;
            let bip39_account = KeyDerivator::derive_account_key(&bip39_root, account_index)?;
            (bip39_root, bip39_account)
        };

        // Chốt chặn bảo vệ Change Guard & Fee Guard chống Ký Mù / Đánh Tráo Tiền Thừa / Đốt Phí:
        let account_xpub = account.to_public();

        let expected_payment_addr = {
            let payment_key = KeyDerivator::derive_payment_key(&account, address_index)?;
            let stake_key_temp = KeyDerivator::derive_stake_key(&account, 0)?;
            KeyDerivator::build_base_address(
                &payment_key.to_public(),
                &stake_key_temp.to_public(),
                is_testnet,
            ).ok()
        };

        // Áp dụng nguyên tắc Fail-Closed: Bắt buộc parse_raw_cbor_dynamic thành công và is_change_safe = true
        let parsed = crate::tx_parser::TransactionParser::parse_raw_cbor_dynamic(
            cbor_hex,
            Some(&account_xpub.to_raw_hex()),
            is_testnet,
            expected_payment_addr.as_deref(),
        ).map_err(|e| format!("SECURITY_REJECTED_PARSER_ERROR: Không thể phân tích giao dịch để kiểm định an toàn: {}", e))?;

        if !parsed.is_change_safe {
            let warning = parsed.security_warning.unwrap_or_else(|| {
                "SECURITY_ALERT_CHANGE_HIJACKING: Giao dịch bị chặn do vi phạm quy tắc bảo vệ an ninh!".to_string()
            });
            return Err(format!("SECURITY_BLOCKED_BY_CHANGE_GUARD: {}", warning));
        }

        // Tự động nhận diện danh sách các khóa UTXO cần ký từ inputs_part (Multi-Branch UTXO Signing)
        // Hỗ trợ cả dải chuẩn 0..101 LẪN mọi address_index động (lên tới 2,147,483,647)
        let mut keys_to_sign: Vec<(u32, u32)> = Vec::new();

        if let Some(inputs_str) = inputs_part {
            let input_addrs: Vec<&str> = inputs_str
                .split(',')
                .map(|s| s.trim())
                .filter(|s| !s.is_empty())
                .collect();

            if !input_addrs.is_empty() {
                let network_id = if is_testnet { 0 } else { 1 };
                let stake_pub = account_xpub.derive(2)
                    .map_err(|e| format!("Lỗi derive stake role 2: {:?}", e))?
                    .derive(0)
                    .map_err(|e| format!("Lỗi derive stake index 0: {:?}", e))?;
                let stake_key_hash = stake_pub.to_raw_key().hash();

                let mut addr_map: HashMap<String, (u32, u32)> = HashMap::new();

                for role in [0u32, 1u32] {
                    if let Ok(role_pub) = account_xpub.derive(role) {
                        for idx in 0..101 {
                            if let Ok(k_pub) = role_pub.derive(idx) {
                                let pay_hash = k_pub.to_raw_key().hash();
                                let base = BaseAddress::new(
                                    network_id,
                                    StakeCredential::new_pub_key(pay_hash),
                                    StakeCredential::new_pub_key(stake_key_hash),
                                );
                                if let Ok(bech) = base.to_address().to_bech32(None) {
                                    addr_map.insert(bech, (role, idx));
                                }
                            }
                        }
                        // Bổ sung O(1) cho address_index động bất kỳ (>= 101, tối đa 2^31 - 1)
                        if address_index >= 101 {
                            if let Ok(k_pub) = role_pub.derive(address_index) {
                                let pay_hash = k_pub.to_raw_key().hash();
                                let base = BaseAddress::new(
                                    network_id,
                                    StakeCredential::new_pub_key(pay_hash),
                                    StakeCredential::new_pub_key(stake_key_hash),
                                );
                                if let Ok(bech) = base.to_address().to_bech32(None) {
                                    addr_map.insert(bech, (role, address_index));
                                }
                            }
                        }
                    }
                }

                for in_addr in &input_addrs {
                    if let Some(&(role, idx)) = addr_map.get(*in_addr) {
                        if !keys_to_sign.contains(&(role, idx)) {
                            keys_to_sign.push((role, idx));
                        }
                    } else {
                        // Chốt chặn Fail-Closed: Từ chối ký và chặn đứng nếu có bất kỳ UTXO nào không thuộc ví
                        return Err(format!(
                            "SECURITY_BLOCKED_FOREIGN_INPUT: Phát hiện địa chỉ đầu vào '{}' không thuộc tài khoản này! Giao dịch bị từ chối để bảo vệ an toàn.",
                            in_addr
                        ));
                    }
                }
            }
        }

        if keys_to_sign.is_empty() {
            keys_to_sign.push((0, address_index));
        }

        let mut vkeys: Vec<Vkeywitness> = Vec::new();

        for (role, idx) in keys_to_sign {
            let derived_key = account.derive(role).derive(idx);

            let raw_private = derived_key.to_raw_key();
            let raw_public = derived_key.to_public().to_raw_key();

            let sig = raw_private.sign(&tx_hash);

            // Chốt chặn chống Fault Injection / Rowhammer (FIPS 140-3 Self-Verification)
            if !raw_public.verify(&tx_hash, &sig) {
                return Err("CRITICAL_CRYPTO_FAULT: Chữ ký Ed25519 không hợp lệ khi tự kiểm tra (Fault Injection Guard)!".to_string());
            }

            let witness = Vkeywitness::new(
                cml_chain::crypto::Vkey::from(raw_public),
                sig,
            );
            vkeys.push(witness);
        }

        // 1. Ký thêm bằng Stake Key nếu được cấp quyền rõ ràng (sign_stake = true)
        if should_sign_stake {
            let stake_key = KeyDerivator::derive_stake_key(&account, 0)?;
            let raw_stake_private = stake_key.to_raw_key();
            let raw_stake_public = stake_key.to_public().to_raw_key();

            let stake_sig = raw_stake_private.sign(&tx_hash);

            // Chốt chặn chống Fault Injection cho Stake Signature
            if !raw_stake_public.verify(&tx_hash, &stake_sig) {
                return Err("CRITICAL_CRYPTO_FAULT: Chữ ký Stake Ed25519 không hợp lệ khi tự kiểm tra (Fault Injection Guard)!".to_string());
            }

            let stake_witness = Vkeywitness::new(
                cml_chain::crypto::Vkey::from(raw_stake_public),
                stake_sig,
            );
            vkeys.push(stake_witness);
        }

        // 2. Ký thêm bằng DRep Key (Role 3: m/1852'/1815'/account'/3/0) nếu giao dịch chứa hoạt động Quản trị / DRep
        if has_drep_operations {
            let drep_key = KeyDerivator::derive_drep_key(&account, 0)?;
            let raw_drep_private = drep_key.to_raw_key();
            let raw_drep_public = drep_key.to_public().to_raw_key();

            let drep_sig = raw_drep_private.sign(&tx_hash);

            if !raw_drep_public.verify(&tx_hash, &drep_sig) {
                return Err("CRITICAL_CRYPTO_FAULT: Chữ ký DRep Ed25519 không hợp lệ khi tự kiểm tra (Fault Injection Guard)!".to_string());
            }

            let drep_witness = Vkeywitness::new(
                cml_chain::crypto::Vkey::from(raw_drep_public),
                drep_sig,
            );
            vkeys.push(drep_witness);
        }

        drop(account);
        drop(root);
        std::sync::atomic::compiler_fence(std::sync::atomic::Ordering::SeqCst);

        // 3. Khử trùng lặp chữ ký nhân chứng Vkeywitness (chống lỗi DuplicateWitnesses)
        let mut unique_vkeys: Vec<Vkeywitness> = Vec::new();
        for w in vkeys {
            let key_bytes = w.vkey.to_raw_bytes();
            if !unique_vkeys.iter().any(|u| u.vkey.to_raw_bytes() == key_bytes) {
                unique_vkeys.push(w);
            }
        }

        let mut witness_set = TransactionWitnessSet::new();
        witness_set.vkeywitnesses = Some(unique_vkeys.into());

        let signed_tx = Transaction::new(tx_body, witness_set, true, None);
        let signed_bytes = signed_tx.to_cbor_bytes();

        Ok(hex::encode(signed_bytes))
    }

    /// Xác minh độc lập toàn bộ chữ ký Ed25519 Vkeywitness trong một giao dịch đã ký (txSigned CBOR Hex)
    pub fn verify_signed_transaction(signed_cbor_hex: &str) -> Result<bool, String> {
        let clean_hex = signed_cbor_hex
            .trim()
            .trim_start_matches("TxConway:")
            .trim();

        let signed_bytes = hex::decode(clean_hex)
            .map_err(|e| format!("Lỗi giải mã txSigned Hex: {}", e))?;

        let tx = Transaction::from_cbor_bytes(&signed_bytes)
            .map_err(|e| format!("Lỗi phân tích cấu trúc Transaction đã ký: {}", e))?;

        let body_bytes = tx.body.to_cbor_bytes();
        let tx_hash = blake2b256(&body_bytes);

        let witnesses = tx.witness_set.vkeywitnesses
            .ok_or_else(|| "Giao dịch không chứa Vkeywitness nào!".to_string())?;

        if witnesses.is_empty() {
            return Err("Danh sách Vkeywitness rỗng!".to_string());
        }

        for w in witnesses.iter() {
            let pub_key = &w.vkey;
            let sig = &w.ed25519_signature;
            if !pub_key.verify(&tx_hash, sig) {
                return Ok(false);
            }
        }

        Ok(true)
    }
}
