import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "LAN Cloud 24/24 — Trợ lý Tổng quản Antigravity",
  description: "Bảng điều khiển Trợ lý AI Cloud 24/24, PC Workers (MỘC/MAI), Hàng đợi việc & Trí nhớ dài hạn",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="vi">
      <body className="min-h-screen antialiased selection:bg-sky-500/30">{children}</body>
    </html>
  );
}
