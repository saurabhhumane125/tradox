import type { Metadata } from "next";
import "./globals.css";
import Sidebar from "@/components/ui/Sidebar";
import TopBar from "@/components/ui/TopBar";
import QueryProvider from "@/components/ui/QueryProvider";
import MarketStream from "@/components/ui/MarketStream";
import LaunchIntro from "@/components/ui/LaunchIntro";
import CopilotWidget from "@/components/ui/CopilotWidget";

export const metadata: Metadata = {
  title: "Tradox",
  description: "Indian equities research and manual paper trading terminal",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
    return (
    <html lang="en">
      <body>
        <QueryProvider>
          <MarketStream />
          <LaunchIntro>
          <div className="terminal-shell">
            <Sidebar />
            <div className="terminal-content">
              <TopBar />
              <main className="terminal-main" id="main-content" tabIndex={-1}>
                {children}
              </main>
            </div>
          </div>
          <CopilotWidget />
          </LaunchIntro>
        </QueryProvider>
      </body>
    </html>
  );
}
