import type { Metadata } from "next";
import { ThemeProvider } from "next-themes";
import "./globals.css";

export const metadata: Metadata = {
  title: "dora - AI Workspace",
  description: "Local-first AI workspace powered by modular Claw runtimes",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="pt-BR" suppressHydrationWarning>
      <body>
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[9999] focus:rounded-none focus:bg-primary focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-primary-foreground focus:shadow-pixel"
        >
          Ir para conteudo principal
        </a>
        <ThemeProvider
          attribute="class"
          defaultTheme="dark"
          storageKey="dora-theme"
          enableSystem={false}
          disableTransitionOnChange
        >
          <div className="flex h-screen overflow-hidden">
            {/* Sidebar injected at page level or via a shared layout */}
            {children}
          </div>
        </ThemeProvider>
      </body>
    </html>
  );
}



