import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ArchVista",
  description: "Floor plan to 3D walkthrough for architects",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
