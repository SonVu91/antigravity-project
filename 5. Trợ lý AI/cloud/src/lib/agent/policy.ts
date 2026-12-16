export type RiskLevel = "SAFE_AUTO" | "CONFIRM_REQUIRED" | "FORBIDDEN";

export interface PolicyDecision {
  riskLevel: RiskLevel;
  reason: string;
  matchedRule?: string;
}

const FORBIDDEN_RULES: Array<{ pattern: RegExp; ruleLabel: string }> = [
  { pattern: /c:\/windows/i, ruleLabel: "Thư mục hệ thống Windows (C:/Windows)" },
  { pattern: /c:\/program files/i, ruleLabel: "Thư mục cài đặt (C:/Program Files)" },
  { pattern: /c:\/programdata/i, ruleLabel: "Thư mục hệ thống (C:/ProgramData)" },
  { pattern: /\/appdata\//i, ruleLabel: "Thư mục dữ liệu ứng dụng (/AppData/)" },
  { pattern: /\.skey\b/i, ruleLabel: "Khóa ký ví (.skey)" },
  { pattern: /root\.xprv/i, ruleLabel: "Khóa gốc ví (root.xprv)" },
  { pattern: /\bwallets\//i, ruleLabel: "Thư mục ví (wallets/)" },
  { pattern: /(^|[\s"'/])\.env(\.local)?\b/i, ruleLabel: "Tệp biến môi trường (.env)" },
  { pattern: /seed\s*phrase|mnemonic|private\s*key/i, ruleLabel: "Cụm từ khôi phục / Khóa bí mật" },
];

const CONFIRM_REQUIRED_JOB_TYPES = new Set([
  "build_3d",
  "edit_3d",
  "clean_temp",
  "run_ruby",
  "run_maxscript",
  "modify_files",
  "delete_files",
  "trade_action",
  "orchestrator_mutation",
]);

const SAFE_AUTO_JOB_TYPES = new Set([
  "sync_index",
  "status_check",
  "scan_projects",
  "read_summary",
  "orchestrator_readonly",
]);

export function evaluateJobPolicy(params: {
  jobType: string;
  title?: string;
  payload?: Record<string, unknown>;
}): PolicyDecision {
  const raw = `${params.jobType} ${params.title ?? ""} ${JSON.stringify(params.payload ?? {})}`;
  // Normalize JSON-escaped backslashes (\\) and single backslashes (\) into forward slashes (/)
  let serialized = raw.replace(/\\+/g, "/");
  if (params.jobType === "clean_temp") {
    // Allow only exact safe temp folder references for clean_temp (other C:/Windows or /AppData/ paths remain FORBIDDEN)
    serialized = serialized
      .replace(/c:\/windows\/temp\b/gi, "SAFE_WIN_TEMP")
      .replace(/\/appdata\/local\/temp\b/gi, "/SAFE_LOCAL_TEMP");
  }

  for (const rule of FORBIDDEN_RULES) {
    if (rule.pattern.test(serialized)) {
      return {
        riskLevel: "FORBIDDEN",
        reason: `Bị chặn bởi quy chuẩn bảo mật bất biến (${rule.ruleLabel}).`,
        matchedRule: rule.ruleLabel,
      };
    }
  }

  if (CONFIRM_REQUIRED_JOB_TYPES.has(params.jobType)) {
    return {
      riskLevel: "CONFIRM_REQUIRED",
      reason: "Thao tác có tác động ghi/sửa file 3D trên PC hoặc dự án nhạy cảm — bắt buộc anh bấm Duyệt trên Telegram.",
    };
  }

  if (SAFE_AUTO_JOB_TYPES.has(params.jobType)) {
    return {
      riskLevel: "SAFE_AUTO",
      reason: "Tác vụ chỉ đọc / đồng bộ chỉ mục an toàn — tự động đẩy hàng đợi.",
    };
  }

  // Fail-safe default: any unknown PC execution requires user approval
  return {
    riskLevel: "CONFIRM_REQUIRED",
    reason: "Tác vụ PC chưa nằm trong danh sách chỉ đọc — yêu cầu anh xác nhận trước khi thực thi.",
  };
}
