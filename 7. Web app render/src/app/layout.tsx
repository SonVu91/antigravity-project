import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI Interior Studio — Diễn Hoạ Nội Thất Dual-Mode",
  description:
    "Web App diễn hoạ nội thất chuyên biệt cho AutoCAD, 3ds Max & Corona 9 với chế độ 0đ Pro Bridge và Auto API Nano Banana 3.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="vi" className="dark">
      <body className="min-h-screen bg-[#0E1013] text-[#F2EBE1] antialiased">
        {children}
      </body>
    </html>
  );
}
