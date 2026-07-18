"use client";

import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { Sidebar } from "@/components/layout/sidebar";
import { Header } from "@/components/layout/header";
import { StatusBar } from "@/components/layout/status-bar";
import { MainContent } from "@/components/layout/main-content";
import { ChatProvider } from "@/lib/context/chat-context";
import { ErrorBoundary } from "@/components/error-boundary";
import {
  FirstRunWizard,
  isSetupComplete,
} from "@/components/features/setup/first-run-wizard";
import { isOllamaRunning, startOllama } from "@/lib/cli/ollama-manager";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const isChatPage = pathname === "/chat";
  const isIdePage = pathname === "/ide";
  const [setupChecked, setSetupChecked] = useState(false);
  const [showWizard, setShowWizard] = useState(false);

  useEffect(() => {
    setShowWizard(!isSetupComplete());
    setSetupChecked(true);
  }, []);

  // Auto-start Ollama on app load (only when wizard is not showing)
  useEffect(() => {
    if (!setupChecked || showWizard) return;
    isOllamaRunning().then((running) => {
      if (!running) startOllama();
    });
  }, [setupChecked, showWizard]);

  if (setupChecked && showWizard) {
    return <FirstRunWizard onComplete={() => setShowWizard(false)} />;
  }

  return (
    <ErrorBoundary>
      <ChatProvider>
        <div className="relative flex h-screen w-full overflow-hidden">
          <div className="app-grid pointer-events-none absolute inset-0" />
          {!isIdePage && <Sidebar />}
          <div className="relative z-[1] flex min-w-0 flex-1 flex-col">
            <Header />
            <MainContent disableScroll={isChatPage || isIdePage}>{children}</MainContent>
            <StatusBar />
          </div>
        </div>
      </ChatProvider>
    </ErrorBoundary>
  );
}
