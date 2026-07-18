"use client";

import { useEffect } from "react";
import { useChatContext } from "@/lib/context/chat-context";
import { IdeProvider } from "@/lib/context/ide-context";
import { IdeLayout } from "@/components/features/ide/ide-layout";

export default function IdePage() {
  const chat = useChatContext();

  useEffect(() => {
    if (chat && chat.activeRole !== "developer") {
      chat.setRole("developer");
    }
    // Only lock the role on entry (WP-38 step 8); leaving /ide never resets it (WP-40 decision).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (!chat) return null;

  return (
    <IdeProvider>
      <IdeLayout />
    </IdeProvider>
  );
}
