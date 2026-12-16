export type RiskLevel = "SAFE_AUTO" | "CONFIRM_REQUIRED" | "FORBIDDEN";

export interface PolicyDecision {
  riskLevel: RiskLevel;
  reason: string;
}

const FORBIDDEN_PATTERNS = [
  /c:\/windows/i,
  /c:\/program files/i,
  /c:\/programdata/i,
  /\/appdata\//i,
  /\.skey\b/i,
  /root\.xprv/i,
  /\bwallets\//i,
  /(^|[\s"'/])\.env(\.local)?\b/i,
  /seed\s*phrase|mnemonic|private\s*key/i,
];

const CONFIRM_REQUIRED_JOB_TYPES = new Set([
  "build_3d",
  "edit_3d",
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
  const serialized = raw.replace(/\\+/g, "/");

  for (const pattern of FORBIDDEN_PATTERNS) {
    if (pattern.test(serialized)) {
      return {
        riskLevel: "FORBIDDEN",
        reason: "Bị chặn bởi quy chuẩn bảo mật bất biến (liên quan thư mục hệ thống, .env hoặc khóa ví).",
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
