use cml_chain::transaction::{Transaction, TransactionBody};
use cml_chain::address::BaseAddress;
use cml_chain::certs::{Certificate, StakeCredential};
use cml_core::serialization::{Deserialize, Serialize as CmlSerialize};
use serde::{Serialize, Deserialize as SerdeDeserialize};
use std::collections::HashMap;
use crate::change_guard::ChangeGuard;
use cml_crypto::{blake2b256, Bip32PublicKey, RawBytesEncoding};

/// Ngưỡng cảnh báo vàng phí mạng cao bất thường: 0.50 ADA (500,000 Lovelace)
pub const WARN_FEE_LOVELACE: u64 = 500_000;
/// Ngưỡng KHÓA CỨNG (Fail-Closed) chống tấn công đốt phí (Fee Burn Attack): 2.00 ADA (2,000,000 Lovelace)
pub const MAX_SAFE_FEE_LOVELACE: u64 = 2_000_000;

#[derive(Debug, Serialize, SerdeDeserialize, Clone)]
pub struct ParsedTokenItem {
    pub policy_id: String,
    pub asset_name_hex: String,
    pub asset_name_utf8: String,
    pub quantity: u64,
}

#[derive(Debug, Serialize, SerdeDeserialize, Clone)]
pub struct ParsedOutput {
    pub address: String,
    pub lovelace: u64,
    pub is_change: bool,
    pub is_change_verified: bool,
    #[serde(default)]
    pub tokens: Vec<ParsedTokenItem>,
}

#[derive(Debug, Serialize, SerdeDeserialize, Clone)]
pub struct ParsedSigningInput {
    pub address: String,
    pub role: Option<u32>,
    pub address_index: Option<u32>,
    pub is_owned: bool,
}

#[derive(Debug, Serialize, SerdeDeserialize, Clone)]
pub struct ParsedTransaction {
    pub fee_lovelace: u64,
    pub ttl: Option<u64>,
    pub inputs_count: usize,
    pub outputs: Vec<ParsedOutput>,
    pub recipient_address: String,
    pub send_lovelace: u64,
    pub change_lovelace: u64,
    pub is_change_safe: bool,
    pub security_warning: Option<String>,
    #[serde(default)]
    pub security_warnings: Vec<String>,
    #[serde(default)]
    pub is_fee_warning: bool,
    #[serde(default)]
    pub fee_warning: Option<String>,
    #[serde(default)]
    pub tx_hash_hex: String,
    #[serde(default)]
    pub has_certs: bool,
    #[serde(default)]
    pub certs_count: usize,
    #[serde(default)]
    pub certificates_summary: Vec<String>,
    #[serde(default)]
    pub has_withdrawals: bool,
    #[serde(default)]
    pub withdrawals_total_lovelace: u64,
    #[serde(default)]
    pub withdrawals_summary: Vec<String>,
    #[serde(default)]
    pub requires_stake_signing: bool,
    #[serde(default)]
    pub requires_drep_signing: bool,
    #[serde(default)]
    pub required_signing_inputs: Vec<ParsedSigningInput>,
}

pub struct TransactionParser;

impl TransactionParser {
    pub fn parse_raw_cbor(
        cbor_hex: &str,
        account_xpub_hex: Option<&str>,
        is_testnet: bool,
    ) -> Result<ParsedTransaction, String> {
        Self::parse_raw_cbor_dynamic(cbor_hex, account_xpub_hex, is_testnet, None)
    }

    pub fn parse_raw_cbor_dynamic(
        cbor_hex: &str,
        account_xpub_hex: Option<&str>,
        is_testnet: bool,
        known_active_address: Option<&str>,
    ) -> Result<ParsedTransaction, String> {
        let trimmed_input = cbor_hex.trim();
        let (cbor_part, inputs_part) = match trimmed_input.split_once("|inputs:") {
            Some((cbor, inputs)) => (cbor, Some(inputs)),
            None => (trimmed_input, None),
        };

        let clean_hex = cbor_part
            .trim_start_matches("TxBodyConway:")
            .trim_start_matches("TxBodyConwayWithdrawal:")
            .trim_start_matches("TxBodyConwayDelegation:")
            .trim_start_matches("TxConwayEra:")
            .trim_start_matches("TxConway:")
            .trim();

        let bytes = hex::decode(clean_hex).map_err(|e| format!("Lỗi giải mã CBOR Hex: {}", e))?;

        // Hỗ trợ phân tích cả TransactionBody (txRaw) lẫn full Transaction (txSigned đối chiếu trước phát sóng)
        let (tx_body, has_tx_auxiliary_data) = match TransactionBody::from_cbor_bytes(&bytes) {
            Ok(body) => (body, false),
            Err(body_err) => match Transaction::from_cbor_bytes(&bytes) {
                Ok(full_tx) => (full_tx.body, full_tx.auxiliary_data.is_some()),
                Err(_) => return Err(format!("Lỗi phân tích cú pháp TransactionBody Conway: {}", body_err)),
            },
        };

        // Đồng bộ hóa tx_hash chuẩn xác với TransactionBody canonical bytes
        let canonical_body_bytes = tx_body.to_cbor_bytes();
        let tx_hash_hex = hex::encode(blake2b256(&canonical_body_bytes));
        let fee_lovelace = tx_body.fee;
        let ttl = tx_body.ttl;
        let inputs_count = tx_body.inputs.len();

        let account_xpub = if let Some(xpub_str) = account_xpub_hex {
            if !xpub_str.trim().is_empty() {
                let xpub_bytes = hex::decode(xpub_str.trim()).map_err(|e| format!("Lỗi xpub hex: {}", e))?;
                Some(Bip32PublicKey::from_raw_bytes(&xpub_bytes).map_err(|e| format!("Lỗi Bip32PublicKey: {:?}", e))?)
            } else {
                None
            }
        } else {
            None
        };

        // Trích xuất stake key hash dự kiến của ví nếu có account_xpub (m/1852'/1815'/account'/2/0)
        let expected_stake_hash = if let Some(ref xpub) = account_xpub {
            match xpub.derive(2).and_then(|r| r.derive(0)) {
                Ok(stake_pub) => Some(stake_pub.to_raw_key().hash()),
                Err(_) => None,
            }
        } else {
            None
        };

        let mut is_change_safe = true;
        let mut security_warnings: Vec<String> = Vec::new();
        let mut is_fee_warning = false;
        let mut fee_warning: Option<String> = None;

        // 0. Chốt chặn Phí mạng bất thường (Fee Guard - Chống tấn công đốt phí Fee Burn Attack)
        if fee_lovelace > MAX_SAFE_FEE_LOVELACE {
            is_change_safe = false;
            is_fee_warning = true;
            let msg = format!(
                "SECURITY_ALERT_EXCESSIVE_FEE: Phí mạng bất thường ({:.6} ADA) vượt trần an toàn tối đa 2.000000 ADA! Đã khóa ký để chống tấn công đốt phí.",
                fee_lovelace as f64 / 1_000_000.0
            );
            fee_warning = Some(msg.clone());
            security_warnings.push(msg);
        } else if fee_lovelace > WARN_FEE_LOVELACE {
            is_fee_warning = true;
            fee_warning = Some(format!(
                "CẢNH BÁO PHÍ MẠNG CAO: Phí giao dịch hiện tại là {:.6} ADA (> 0.50 ADA). Vui lòng kiểm tra kỹ trước khi ký duyệt!",
                fee_lovelace as f64 / 1_000_000.0
            ));
        }

        // Chốt chặn giao dịch không có đầu ra
        if tx_body.outputs.is_empty() {
            is_change_safe = false;
            security_warnings.push(
                "SECURITY_ALERT_EMPTY_OUTPUTS: Giao dịch không có bất kỳ đầu ra (Outputs) nào!".to_string(),
            );
        }

        // 1. Phân tích toàn diện Certificates (Chống ký mù chứng chỉ Conway)
        let mut has_certs = false;
        let mut certs_count = 0usize;
        let mut certificates_summary = Vec::new();
        let mut has_unauthorized_cert = false;

        if let Some(ref certs) = tx_body.certs {
            has_certs = !certs.is_empty();
            certs_count = certs.len();
            for cert in certs.iter() {
                match cert {
                    Certificate::StakeRegistration(sr) => {
                        if let Some(ref expected_hash) = expected_stake_hash {
                            if sr.stake_credential != cml_chain::certs::StakeCredential::new_pub_key(*expected_hash) {
                                is_change_safe = false;
                                security_warnings.push("SECURITY_ALERT_UNAUTHORIZED_CERTIFICATE: Chứng chỉ đăng ký Stake Key không thuộc ví của bạn!".to_string());
                            }
                        }
                        certificates_summary.push("Đăng ký Khóa Stake (StakeRegistration)".to_string());
                    }
                    Certificate::RegCert(reg) => {
                        if let Some(ref expected_hash) = expected_stake_hash {
                            if reg.stake_credential != cml_chain::certs::StakeCredential::new_pub_key(*expected_hash) {
                                is_change_safe = false;
                                security_warnings.push("SECURITY_ALERT_UNAUTHORIZED_CERTIFICATE: Chứng chỉ đăng ký Stake Key không thuộc ví của bạn!".to_string());
                            }
                        }
                        certificates_summary.push(format!(
                            "Đăng ký Khóa Stake Conway (RegCert - Cọc: {:.2} ADA)",
                            reg.deposit as f64 / 1_000_000.0
                        ));
                    }
                    Certificate::StakeDelegation(del) => {
                        if let Some(ref expected_hash) = expected_stake_hash {
                            if del.stake_credential != cml_chain::certs::StakeCredential::new_pub_key(*expected_hash) {
                                is_change_safe = false;
                                security_warnings.push("SECURITY_ALERT_UNAUTHORIZED_CERTIFICATE: Chứng chỉ ủy thác Stake Pool không thuộc ví của bạn!".to_string());
                            }
                        }
                        let pool_hex = hex::encode(del.pool.to_raw_bytes());
                        certificates_summary.push(format!("Ủy thác Stake Pool (Pool Hash: {}...)", &pool_hex[..16.min(pool_hex.len())]));
                    }
                    Certificate::VoteDelegCert(vd) => {
                        if let Some(ref expected_hash) = expected_stake_hash {
                            if vd.stake_credential != cml_chain::certs::StakeCredential::new_pub_key(*expected_hash) {
                                is_change_safe = false;
                                security_warnings.push("SECURITY_ALERT_UNAUTHORIZED_CERTIFICATE: Chứng chỉ ủy thác DRep không thuộc ví của bạn!".to_string());
                            }
                        }
                        certificates_summary.push("Ủy quyền Biểu quyết Quản trị DRep (VoteDelegCert)".to_string());
                    }
                    Certificate::StakeVoteDelegCert(sv) => {
                        if let Some(ref expected_hash) = expected_stake_hash {
                            if sv.stake_credential != cml_chain::certs::StakeCredential::new_pub_key(*expected_hash) {
                                is_change_safe = false;
                                security_warnings.push("SECURITY_ALERT_UNAUTHORIZED_CERTIFICATE: Chứng chỉ ủy thác Kép không thuộc ví của bạn!".to_string());
                            }
                        }
                        let pool_hex = hex::encode(sv.pool.to_raw_bytes());
                        certificates_summary.push(format!(
                            "Ủy thác Kép Stake Pool ({}...) & DRep (StakeVoteDelegCert)",
                            &pool_hex[..16.min(pool_hex.len())]
                        ));
                    }
                    Certificate::StakeRegDelegCert(srd) => {
                        if let Some(ref expected_hash) = expected_stake_hash {
                            if srd.stake_credential != cml_chain::certs::StakeCredential::new_pub_key(*expected_hash) {
                                is_change_safe = false;
                                security_warnings.push("SECURITY_ALERT_UNAUTHORIZED_CERTIFICATE: Chứng chỉ đăng ký & ủy thác không thuộc ví của bạn!".to_string());
                            }
                        }
                        let pool_hex = hex::encode(srd.pool.to_raw_bytes());
                        certificates_summary.push(format!(
                            "Đăng ký & Ủy thác Stake Pool ({}..., Cọc: {:.2} ADA)",
                            &pool_hex[..16.min(pool_hex.len())],
                            srd.deposit as f64 / 1_000_000.0
                        ));
                    }
                    Certificate::VoteRegDelegCert(vrd) => {
                        if let Some(ref expected_hash) = expected_stake_hash {
                            if vrd.stake_credential != cml_chain::certs::StakeCredential::new_pub_key(*expected_hash) {
                                is_change_safe = false;
                                security_warnings.push("SECURITY_ALERT_UNAUTHORIZED_CERTIFICATE: Chứng chỉ đăng ký & ủy quyền DRep không thuộc ví của bạn!".to_string());
                            }
                        }
                        certificates_summary.push(format!(
                            "Đăng ký & Ủy quyền DRep (Cọc: {:.2} ADA)",
                            vrd.deposit as f64 / 1_000_000.0
                        ));
                    }
                    Certificate::StakeVoteRegDelegCert(svrd) => {
                        if let Some(ref expected_hash) = expected_stake_hash {
                            if svrd.stake_credential != cml_chain::certs::StakeCredential::new_pub_key(*expected_hash) {
                                is_change_safe = false;
                                security_warnings.push("SECURITY_ALERT_UNAUTHORIZED_CERTIFICATE: Chứng chỉ đăng ký & ủy thác Kép không thuộc ví của bạn!".to_string());
                            }
                        }
                        certificates_summary.push(format!(
                            "Đăng ký & Ủy thác Kép Pool + DRep (Cọc: {:.2} ADA)",
                            svrd.deposit as f64 / 1_000_000.0
                        ));
                    }
                    Certificate::UnregCert(unreg) => {
                        if let Some(ref expected_hash) = expected_stake_hash {
                            if unreg.stake_credential != cml_chain::certs::StakeCredential::new_pub_key(*expected_hash) {
                                is_change_safe = false;
                                security_warnings.push("SECURITY_ALERT_UNAUTHORIZED_CERTIFICATE: Chứng chỉ Hủy đăng ký Stake Key không thuộc ví của bạn!".to_string());
                            }
                        }
                        certificates_summary.push(format!(
                            "Hủy đăng ký Khóa Stake Conway (UnregCert - Thu hồi cọc: {:.2} ADA)",
                            unreg.deposit as f64 / 1_000_000.0
                        ));
                    }
                    Certificate::StakeDeregistration(sdr) => {
                        if let Some(ref expected_hash) = expected_stake_hash {
                            if sdr.stake_credential != cml_chain::certs::StakeCredential::new_pub_key(*expected_hash) {
                                is_change_safe = false;
                                security_warnings.push("SECURITY_ALERT_UNAUTHORIZED_CERTIFICATE: Chứng chỉ Hủy đăng ký Stake Key không thuộc ví của bạn!".to_string());
                            }
                        }
                        certificates_summary.push("Hủy đăng ký Khóa Stake (StakeDeregistration - Thu hồi cọc: 2.00 ADA)".to_string());
                    }
                    _ => {
                        has_unauthorized_cert = true;
                        certificates_summary.push("CẢNH BÁO: Chứng chỉ quản trị/hệ thống đặc biệt".to_string());
                    }
                }
            }
        }

        // 2. Phân tích toàn diện Withdrawals (Rút thưởng Staking)
        let mut has_withdrawals = false;
        let mut withdrawals_total_lovelace = 0u64;
        let mut withdrawals_summary = Vec::new();

        if let Some(ref withdrawals) = tx_body.withdrawals {
            has_withdrawals = !withdrawals.is_empty();
            for (reward_acc, &coin) in withdrawals.iter() {
                withdrawals_total_lovelace = withdrawals_total_lovelace.saturating_add(coin);
                let stake_bech32 = reward_acc
                    .clone()
                    .to_address()
                    .to_bech32(None)
                    .unwrap_or_else(|_| hex::encode(reward_acc.clone().to_address().to_raw_bytes()));
                withdrawals_summary.push(format!(
                    "Rút {:.6} ADA từ {}",
                    coin as f64 / 1_000_000.0,
                    stake_bech32
                ));

                // Chốt chặn xác thực quyền sở hữu địa chỉ Stake rút thưởng (Anti-Foreign Stake Drain)
                if let Some(ref expected_hash) = expected_stake_hash {
                    let expected_cred = cml_chain::certs::StakeCredential::new_pub_key(*expected_hash);
                    if reward_acc.payment != expected_cred {
                        is_change_safe = false;
                        security_warnings.push(format!(
                            "SECURITY_ALERT_UNAUTHORIZED_WITHDRAWAL: Địa chỉ Stake rút thưởng '{}' KHÔNG thuộc ví của bạn!",
                            stake_bech32
                        ));
                    }
                }
            }
        }

        // TUYỆT ĐỐI KHÔNG tin tưởng tiền tố văn bản QR: chỉ xác định từ nội dung CBOR mật mã thực tế
        let requires_stake_signing = has_certs || has_withdrawals;
        let requires_drep_signing = tx_body.voting_procedures.is_some() || tx_body.proposal_procedures.is_some();

        let mut outputs = Vec::new();
        let mut recipient_address = String::new();
        let mut send_lovelace = 0u64;
        let mut change_lovelace = 0u64;

        // 3. Kiểm tra các trường Conway nhạy cảm chống Blind Signing (Mint, Treasury Donation, Collateral, Scripts, AuxData, RefInputs)
        if let Some(donation) = tx_body.donation {
            let donation_val: u64 = donation.into();
            if donation_val > 0 {
                is_change_safe = false;
                security_warnings.push(format!(
                    "SECURITY_ALERT_BLIND_SIGNING: Phát hiện lệnh quyên góp ngầm (Treasury Donation: {} Lovelace) trong giao dịch!",
                    donation_val
                ));
            }
        }
        if tx_body.mint.is_some() {
            is_change_safe = false;
            security_warnings.push(
                "SECURITY_ALERT_BLIND_SIGNING: Giao dịch chứa lệnh đúc/đốt tài sản (Mint/Burn) không được phép!".to_string(),
            );
        }
        if has_unauthorized_cert {
            is_change_safe = false;
            security_warnings.push(
                "SECURITY_ALERT_BLIND_SIGNING: Giao dịch chứa chứng chỉ lạ hoặc không được cấp phép!".to_string(),
            );
        }
        if tx_body.collateral_inputs.is_some() || tx_body.collateral_return.is_some() || tx_body.total_collateral.is_some() {
            is_change_safe = false;
            security_warnings.push(
                "SECURITY_ALERT_BLIND_SIGNING: Giao dịch chứa trường Thế chấp (Collateral) Smart Contract không được phép!".to_string(),
            );
        }
        if tx_body.script_data_hash.is_some() {
            is_change_safe = false;
            security_warnings.push(
                "SECURITY_ALERT_BLIND_SIGNING: Giao dịch chứa mã băm Plutus ScriptDataHash không được phép!".to_string(),
            );
        }
        if tx_body.auxiliary_data_hash.is_some() || has_tx_auxiliary_data {
            is_change_safe = false;
            security_warnings.push(
                "SECURITY_ALERT_BLIND_SIGNING: Giao dịch đính kèm dữ liệu phụ ẩn (AuxiliaryData / Metadata) không được phép!".to_string(),
            );
        }
        if tx_body.reference_inputs.as_ref().map_or(false, |r| !r.is_empty()) {
            is_change_safe = false;
            security_warnings.push(
                "SECURITY_ALERT_BLIND_SIGNING: Giao dịch chứa đầu vào tham chiếu (ReferenceInputs) không được phép!".to_string(),
            );
        }
        if tx_body.proposal_procedures.is_some() {
            is_change_safe = false;
            security_warnings.push(
                "SECURITY_ALERT_BLIND_SIGNING: Giao dịch chứa đề xuất Quản trị (Governance Proposal) không được phép!".to_string(),
            );
        }
        if tx_body.voting_procedures.is_some() {
            is_change_safe = false;
            security_warnings.push(
                "SECURITY_ALERT_BLIND_SIGNING: Giao dịch chứa quy trình Biểu quyết Quản trị (VotingProcedures) không được phép!".to_string(),
            );
        }
        if tx_body.required_signers.is_some() {
            is_change_safe = false;
            security_warnings.push(
                "SECURITY_ALERT_BLIND_SIGNING: Giao dịch chứa danh sách chữ ký phụ bắt buộc (RequiredSigners) không được phép!".to_string(),
            );
        }

        let is_single_output_self_tx = tx_body.outputs.len() == 1 && (has_certs || has_withdrawals);

        for (idx, out) in tx_body.outputs.iter().enumerate() {
            let addr_str = out.address().to_bech32(None).unwrap_or_else(|_| "Unknown Address".to_string());
            let coin = out.amount().coin;

            // Chốt chặn Output chứa Datum hoặc ScriptRef gây nguy cơ khóa kẹt ADA vĩnh viễn
            if out.datum().is_some() || out.script_ref().is_some() {
                is_change_safe = false;
                security_warnings.push(format!(
                    "SECURITY_ALERT_OUTPUT_SCRIPT_LOCK: Đầu ra #{} ('{}') đính kèm Datum hoặc ScriptRef có nguy cơ khóa kẹt tài sản!",
                    idx + 1,
                    addr_str
                ));
            }

            // Kiểm tra Network Tag của địa chỉ đầu ra (Mainnet = addr1, Testnet = addr_test1)
            let addr_is_testnet = addr_str.starts_with("addr_test1") || addr_str.starts_with("stake_test1");
            let addr_is_mainnet = addr_str.starts_with("addr1") || addr_str.starts_with("stake1");
            if (is_testnet && addr_is_mainnet) || (!is_testnet && addr_is_testnet) {
                is_change_safe = false;
                security_warnings.push(format!(
                    "SECURITY_ALERT_NETWORK_MISMATCH: Địa chỉ đầu ra '{}' không khớp với mạng lưới hiện tại (Testnet={})!",
                    addr_str, is_testnet
                ));
            } else if !addr_is_testnet && !addr_is_mainnet {
                is_change_safe = false;
                security_warnings.push(format!(
                    "SECURITY_ALERT_INVALID_ADDRESS_FORMAT: Địa chỉ đầu ra '{}' không đúng định dạng Bech32 chuẩn (Shelley/Conway)!",
                    addr_str
                ));
            }

            let is_change = idx > 0 || is_single_output_self_tx;
            let mut is_verified = false;

            if is_change {
                change_lovelace = change_lovelace.saturating_add(coin);
                if let Some(ref xpub) = account_xpub {
                    match ChangeGuard::verify_change_address_dynamic(&addr_str, xpub, is_testnet, known_active_address) {
                        Ok(true) => {
                            is_verified = true;
                        }
                        Ok(false) => {
                            is_change_safe = false;
                            security_warnings.push(format!(
                                "SECURITY_ALERT_CHANGE_HIJACKING: Địa chỉ nhận tiền thừa/ủy thác '{}' KHÔNG thuộc danh sách quản lý của ví!",
                                addr_str
                            ));
                        }
                        Err(warning) => {
                            is_change_safe = false;
                            security_warnings.push(warning);
                        }
                    }
                } else {
                    is_change_safe = false;
                    security_warnings.push(format!(
                        "SECURITY_ALERT_UNVERIFIED_CHANGE: Không có khóa công khai mở rộng (xpub) để xác minh địa chỉ tiền thừa '{}'!",
                        addr_str
                    ));
                }
            } else {
                recipient_address = addr_str.clone();
                send_lovelace = send_lovelace.saturating_add(coin);
            }

            let mut tokens = Vec::new();
            for (policy, assets) in out.amount().multiasset.iter() {
                let policy_hex = hex::encode(policy.to_raw_bytes());
                for (asset_name, &quantity) in assets.iter() {
                    let name_bytes = asset_name.to_raw_bytes();
                    let asset_name_hex = hex::encode(&name_bytes);
                    let asset_name_utf8 = String::from_utf8(name_bytes.to_vec())
                        .unwrap_or_else(|_| asset_name_hex.clone());
                    tokens.push(ParsedTokenItem {
                        policy_id: policy_hex.clone(),
                        asset_name_hex,
                        asset_name_utf8,
                        quantity,
                    });
                }
            }

            outputs.push(ParsedOutput {
                address: addr_str,
                lovelace: coin,
                is_change,
                is_change_verified: is_verified,
                tokens,
            });
        }

        // 4. Phân tích & Xác minh danh sách địa chỉ nguồn sắp ký (|inputs:addr1,addr2,...) cho Quantum Hygiene & Per-Key Approval
        let mut required_signing_inputs: Vec<ParsedSigningInput> = Vec::new();
        if let Some(inputs_str) = inputs_part {
            let mut seen_addrs: Vec<String> = Vec::new();
            for raw_addr in inputs_str.split(',') {
                let clean_addr = raw_addr.trim();
                if !clean_addr.is_empty() && !seen_addrs.iter().any(|a| a == clean_addr) {
                    seen_addrs.push(clean_addr.to_string());
                }
            }

            if !seen_addrs.is_empty() {
                if let (Some(ref xpub), Some(stake_hash)) = (&account_xpub, expected_stake_hash) {
                    let network_id = if is_testnet { 0u8 } else { 1u8 };
                    let mut addr_map: HashMap<String, (u32, u32)> = HashMap::new();
                    for role in [0u32, 1u32] {
                        if let Ok(role_pub) = xpub.derive(role) {
                            for idx in 0..101 {
                                if let Ok(k_pub) = role_pub.derive(idx) {
                                    let pay_hash = k_pub.to_raw_key().hash();
                                    let base = BaseAddress::new(
                                        network_id,
                                        StakeCredential::new_pub_key(pay_hash),
                                        StakeCredential::new_pub_key(stake_hash),
                                    );
                                    if let Ok(bech) = base.to_address().to_bech32(None) {
                                        addr_map.insert(bech, (role, idx));
                                    }
                                }
                            }
                        }
                    }

                    for in_addr in seen_addrs {
                        if let Some(&(role, idx)) = addr_map.get(&in_addr) {
                            required_signing_inputs.push(ParsedSigningInput {
                                address: in_addr,
                                role: Some(role),
                                address_index: Some(idx),
                                is_owned: true,
                            });
                        } else if known_active_address.map(|k| k.trim() == in_addr).unwrap_or(false)
                            && ChangeGuard::verify_change_address_dynamic(
                                &in_addr,
                                xpub,
                                is_testnet,
                                known_active_address,
                            ).unwrap_or(false)
                        {
                            required_signing_inputs.push(ParsedSigningInput {
                                address: in_addr,
                                role: Some(0),
                                address_index: None,
                                is_owned: true,
                            });
                        } else {
                            is_change_safe = false;
                            security_warnings.push(format!(
                                "SECURITY_BLOCKED_FOREIGN_INPUT: Địa chỉ đầu vào '{}' KHÔNG thuộc tài khoản ví này!",
                                in_addr
                            ));
                            required_signing_inputs.push(ParsedSigningInput {
                                address: in_addr,
                                role: None,
                                address_index: None,
                                is_owned: false,
                            });
                        }
                    }
                } else {
                    for in_addr in seen_addrs {
                        required_signing_inputs.push(ParsedSigningInput {
                            address: in_addr,
                            role: None,
                            address_index: None,
                            is_owned: false,
                        });
                    }
                }
            }
        }

        let security_warning = if security_warnings.is_empty() {
            None
        } else {
            Some(security_warnings.join("; "))
        };

        Ok(ParsedTransaction {
            fee_lovelace,
            ttl,
            inputs_count,
            outputs,
            recipient_address,
            send_lovelace,
            change_lovelace,
            is_change_safe,
            security_warning,
            security_warnings,
            is_fee_warning,
            fee_warning,
            tx_hash_hex,
            has_certs,
            certs_count,
            certificates_summary,
            has_withdrawals,
            withdrawals_total_lovelace,
            withdrawals_summary,
            requires_stake_signing,
            requires_drep_signing,
            required_signing_inputs,
        })
    }
}
