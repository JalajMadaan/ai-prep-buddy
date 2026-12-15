import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Link from "next/link";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "AI Prep Buddy",
  description: "AI interview prep coach — study assistant",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">
        <nav className="flex gap-4 border-b border-neutral-200 p-3 text-sm dark:border-neutral-800">
          <Link href="/" className="hover:underline">Study</Link>
          <Link href="/quiz" className="hover:underline">Quiz</Link>
          <Link href="/interview" className="hover:underline">Interview</Link>
          <Link href="/planner" className="hover:underline">Planner</Link>
          <Link href="/skills" className="hover:underline">Skills</Link>
          <Link href="/privacy" className="ml-auto text-neutral-500 hover:underline">Privacy</Link>
        </nav>
        {children}
      </body>
    </html>
  );
}
