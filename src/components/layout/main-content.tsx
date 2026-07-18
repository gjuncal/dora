import { ScrollArea } from "@/components/ui/scroll-area";

interface MainContentProps {
  children: React.ReactNode;
  disableScroll?: boolean;
}

export function MainContent({ children, disableScroll = false }: MainContentProps) {
  if (disableScroll) {
    return (
      <main id="main-content" className="flex-1 h-full overflow-hidden">
        {children}
      </main>
    );
  }

  return (
    <ScrollArea className="flex-1 h-full">
      <main id="main-content" className="w-full max-w-[1420px] px-5 py-7 sm:px-8 sm:py-8">
        {children}
      </main>
    </ScrollArea>
  );
}
