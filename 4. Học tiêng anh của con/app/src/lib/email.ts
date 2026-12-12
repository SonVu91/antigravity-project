import nodemailer from "nodemailer";
import type { Account } from "@/lib/types";
import { AGE_GROUPS } from "@/lib/avatars";

export interface EmailSendResult {
  sent: boolean;
  skipped?: boolean;
  reason?: string;
}

export function isEmailConfigured(): boolean {
  return Boolean(
    process.env.SMTP_GMAIL_USER?.trim() &&
      process.env.SMTP_GMAIL_APP_PASSWORD?.trim()
  );
}

export function getAdminNotifyEmail(): string {
  return (
    process.env.ADMIN_NOTIFY_EMAIL?.trim() ||
    process.env.SMTP_GMAIL_USER?.trim() ||
    ""
  );
}

export function getAppBaseUrl(request?: Request): string {
  const envUrl = process.env.APP_BASE_URL?.trim();
  if (envUrl) {
    return envUrl.replace(/\/+$/, "");
  }
  if (request) {
    const forwardedHost = request.headers.get("x-forwarded-host")?.trim();
    const forwardedProto =
      request.headers.get("x-forwarded-proto")?.trim() || "https";
    if (forwardedHost) {
      return `${forwardedProto}://${forwardedHost}`.replace(/\/+$/, "");
    }
    try {
      const url = new URL(request.url);
      return url.origin.replace(/\/+$/, "");
    } catch {
      // Fallback below
    }
  }
  return "http://localhost:3000";
}

export function escapeHtml(input: string): string {
  return input
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function getAgeGroupLabel(ageGroup: Account["ageGroup"]): string {
  return AGE_GROUPS.find((g) => g.id === ageGroup)?.label ?? ageGroup;
}

function createTransporter() {
  const user = process.env.SMTP_GMAIL_USER?.trim();
  const pass = process.env.SMTP_GMAIL_APP_PASSWORD?.trim();
  if (!user || !pass) {
    return null;
  }
  return nodemailer.createTransport({
    service: "gmail",
    auth: { user, pass },
  });
}

export async function sendAdminRegistrationNotification(params: {
  account: Account;
  approvalUrl: string;
  adminUrl: string;
}): Promise<EmailSendResult> {
  const { account, approvalUrl, adminUrl } = params;
  const to = getAdminNotifyEmail();
  const transporter = createTransporter();

  if (!transporter || !to) {
    console.info(
      `[Email skipped - SMTP not configured] Admin notification for ${account.name} (${account.email}). Approval URL: ${approvalUrl}`
    );
    return {
      sent: false,
      skipped: true,
      reason:
        "SMTP_GMAIL_USER hoặc SMTP_GMAIL_APP_PASSWORD chưa được cấu hình.",
    };
  }

  const fromUser = process.env.SMTP_GMAIL_USER!.trim();
  const ageLabel = getAgeGroupLabel(account.ageGroup);
  const safeName = escapeHtml(account.name);
  const safeEmail = escapeHtml(account.email || "(không có)");
  const safeAge = escapeHtml(ageLabel);
  const safeNote = escapeHtml(account.registerNote || "(không có ghi chú)");
  const safeApprovalUrl = escapeHtml(approvalUrl);
  const safeAdminUrl = escapeHtml(adminUrl);

  const subject = `[AI English Teacher] Yêu cầu đăng ký mới: ${account.name}`;
  const text = [
    `Có yêu cầu đăng ký tài khoản học tiếng Anh mới:`,
    `- Tên người học: ${account.name}`,
    `- Email nhận mã: ${account.email || "(không có)"}`,
    `- Nhóm tuổi: ${ageLabel}`,
    `- Ghi chú: ${account.registerNote || "(không có)"}`,
    ``,
    `Duyệt nhanh (1 chạm): ${approvalUrl}`,
    `Mở trang Quản trị (/admin): ${adminUrl}`,
  ].join("\n");

  const html = `
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 560px; margin: 0 auto; padding: 24px; background: #f8fafc; color: #0f172a;">
      <div style="background: #ffffff; border-radius: 16px; border: 1px solid #e2e8f0; padding: 28px;">
        <h2 style="margin: 0 0 8px; font-size: 20px; color: #1e293b;">Yêu cầu đăng ký tài khoản mới</h2>
        <p style="margin: 0 0 20px; font-size: 14px; color: #64748b;">
          Có người vừa đăng ký sử dụng <strong>Daily AI English Teacher</strong> và đang chờ bạn xác nhận.
        </p>

        <table style="width: 100%; border-collapse: collapse; margin-bottom: 24px; font-size: 14px;">
          <tr>
            <td style="padding: 8px 0; color: #64748b; width: 130px;">Tên người học</td>
            <td style="padding: 8px 0; font-weight: 700; color: #0f172a;">${safeName}</td>
          </tr>
          <tr>
            <td style="padding: 8px 0; color: #64748b;">Email nhận mã</td>
            <td style="padding: 8px 0; font-weight: 600; color: #0f172a;">${safeEmail}</td>
          </tr>
          <tr>
            <td style="padding: 8px 0; color: #64748b;">Nhóm tuổi</td>
            <td style="padding: 8px 0; color: #0f172a;">${safeAge}</td>
          </tr>
          <tr>
            <td style="padding: 8px 0; color: #64748b;">Ghi chú</td>
            <td style="padding: 8px 0; color: #0f172a;">${safeNote}</td>
          </tr>
        </table>

        <div style="margin-bottom: 16px;">
          <a href="${safeApprovalUrl}" style="display: inline-block; background: #059669; color: #ffffff; text-decoration: none; font-weight: 700; font-size: 14px; padding: 12px 22px; border-radius: 12px;">
            Xác nhận duyệt nhanh
          </a>
          <a href="${safeAdminUrl}" style="display: inline-block; margin-left: 10px; background: #eef2ff; color: #4338ca; text-decoration: none; font-weight: 700; font-size: 14px; padding: 12px 18px; border-radius: 12px;">
            Mở trang Quản trị
          </a>
        </div>

        <p style="margin: 16px 0 0; font-size: 12px; color: #94a3b8;">
          Link duyệt nhanh có hiệu lực trong 7 ngày. Sau khi bạn bấm xác nhận, hệ thống sẽ tự động gửi Mã đăng nhập về email của người dùng.
        </p>
      </div>
    </div>
  `;

  try {
    await transporter.sendMail({
      from: `"Daily AI English Teacher" <${fromUser}>`,
      to,
      subject,
      text,
      html,
    });
    return { sent: true };
  } catch (error) {
    console.error("Failed to send admin registration notification:", error);
    return {
      sent: false,
      reason: error instanceof Error ? error.message : "SMTP send error",
    };
  }
}

export async function sendLearnerAccessCodeEmail(params: {
  account: Account;
  loginUrl: string;
  isCodeRotated?: boolean;
}): Promise<EmailSendResult> {
  const { account, loginUrl, isCodeRotated = false } = params;
  const to = account.email?.trim();
  const transporter = createTransporter();

  if (!to) {
    return {
      sent: false,
      skipped: true,
      reason: "Tài khoản chưa có địa chỉ email.",
    };
  }

  if (!transporter) {
    console.info(
      `[Email skipped - SMTP not configured] Learner access code for ${account.name} (${to}): ${account.accessCode} | ${loginUrl}`
    );
    return {
      sent: false,
      skipped: true,
      reason:
        "SMTP_GMAIL_USER hoặc SMTP_GMAIL_APP_PASSWORD chưa được cấu hình.",
    };
  }

  const fromUser = process.env.SMTP_GMAIL_USER!.trim();
  const safeName = escapeHtml(account.name);
  const safeCode = escapeHtml(account.accessCode);
  const safeLoginUrl = escapeHtml(loginUrl);

  const subject = isCodeRotated
    ? `[AI English Teacher] Mã đăng nhập mới của ${account.name}`
    : `[AI English Teacher] Tài khoản của ${account.name} đã được duyệt!`;

  const introText = isCodeRotated
    ? `Quản trị viên vừa cấp lại mã đăng nhập mới cho hồ sơ ${account.name}. Mã cũ sẽ không còn hiệu lực.`
    : `Tài khoản học tiếng Anh cho ${account.name} đã được xác nhận! Bạn có thể dùng mã dưới đây để bắt đầu giao tiếp tiếng Anh ngay.`;

  const text = [
    `Xin chào,`,
    ``,
    introText,
    ``,
    `Mã đăng nhập (Access Code): ${account.accessCode}`,
    `Mở ứng dụng & tự điền mã: ${loginUrl}`,
    ``,
    `Chúc ${account.name} học tiếng Anh thật vui mỗi ngày!`,
  ].join("\n");

  const html = `
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 560px; margin: 0 auto; padding: 24px; background: #f8fafc; color: #0f172a;">
      <div style="background: #ffffff; border-radius: 16px; border: 1px solid #e2e8f0; padding: 28px;">
        <h2 style="margin: 0 0 8px; font-size: 20px; color: #1e293b;">
          ${isCodeRotated ? "Mã đăng nhập mới của bạn" : "Chào mừng đến với Daily AI English Teacher!"}
        </h2>
        <p style="margin: 0 0 20px; font-size: 14px; color: #475569; line-height: 1.6;">
          ${escapeHtml(introText)}
        </p>

        <div style="background: #eef2ff; border: 2px dashed #818cf8; border-radius: 14px; padding: 18px; text-align: center; margin-bottom: 22px;">
          <div style="font-size: 11px; text-transform: uppercase; letter-spacing: 1px; font-weight: 700; color: #4338ca; margin-bottom: 6px;">
            Mã đăng nhập của ${safeName}
          </div>
          <div style="font-size: 28px; font-weight: 800; letter-spacing: 3px; color: #312e81; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;">
            ${safeCode}
          </div>
        </div>

        <div style="text-align: center; margin-bottom: 20px;">
          <a href="${safeLoginUrl}" style="display: inline-block; background: #4f46e5; color: #ffffff; text-decoration: none; font-weight: 700; font-size: 15px; padding: 14px 26px; border-radius: 12px;">
            Mở ứng dụng & Bắt đầu học ngay
          </a>
        </div>

        <p style="margin: 0; font-size: 12px; color: #94a3b8; text-align: center;">
          Trình duyệt sẽ tự ghi nhớ phiên đăng nhập trong 30 ngày. Bạn có thể lưu ứng dụng ra màn hình chính (Add to Home Screen) trên điện thoại hoặc máy tính bảng.
        </p>
      </div>
    </div>
  `;

  try {
    await transporter.sendMail({
      from: `"Daily AI English Teacher" <${fromUser}>`,
      to,
      subject,
      text,
      html,
    });
    return { sent: true };
  } catch (error) {
    console.error("Failed to send learner access code email:", error);
    return {
      sent: false,
      reason: error instanceof Error ? error.message : "SMTP send error",
    };
  }
}
