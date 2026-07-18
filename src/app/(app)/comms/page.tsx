"use client";

import { useState, useEffect } from "react";
import { listEmails } from "@/lib/cli/himalaya";
import { listDrafts, type EmailDraft } from "@/lib/cli/drafts";
import { getGogcliStatus, listCalendarEvents, listDocs, type GoogleDocItem } from "@/lib/cli/gogcli";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmailList } from "@/components/features/comms/email-list";
import { CalendarView } from "@/components/features/comms/calendar-view";
import { DraftsPanel } from "@/components/features/comms/drafts-panel";
import type { CalendarEvent, Email, IntegrationStatus } from "@/lib/types";

export default function CommsPage() {
  const [emails, setEmails] = useState<Email[]>([]);
  const [events, setEvents] = useState<CalendarEvent[]>([]);
  const [docs, setDocs] = useState<GoogleDocItem[]>([]);
  const [drafts, setDrafts] = useState<EmailDraft[]>([]);
  const [selectedEmail, setSelectedEmail] = useState<string | null>(null);
  const [googleStatus, setGoogleStatus] = useState<IntegrationStatus | null>(null);

  useEffect(() => {
    listEmails().then(setEmails).catch(() => {});
    listDrafts().then(setDrafts).catch(() => {});

    let cancelled = false;
    const loadGoogleWorkspace = async () => {
      const [status, calendarItems, docItems] = await Promise.all([
        getGogcliStatus(),
        listCalendarEvents(),
        listDocs(),
      ]);
      if (cancelled) return;
      setGoogleStatus(status);
      setEvents(calendarItems);
      setDocs(docItems);
    };

    void loadGoogleWorkspace();
    return () => {
      cancelled = true;
    };
  }, []);

  const googleStatusMessage =
    googleStatus?.error ||
    googleStatus?.message ||
    "gogcli not configured. Set up Google Workspace auth.";

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-foreground">Communications</h1>
        <p className="text-sm text-muted-foreground mt-1">Email, Calendar &amp; Docs</p>
      </div>

      <Tabs defaultValue="email">
        <TabsList>
          <TabsTrigger value="email">Email</TabsTrigger>
          <TabsTrigger value="drafts">Drafts</TabsTrigger>
          <TabsTrigger value="calendar">Calendar</TabsTrigger>
          <TabsTrigger value="docs">Documents</TabsTrigger>
        </TabsList>

        <TabsContent value="email" className="mt-4">
          {emails.length === 0 ? (
            <p className="text-sm text-muted-foreground">himalaya not configured. Set up your IMAP credentials.</p>
          ) : (
            <EmailList emails={emails} selectedId={selectedEmail} onSelect={setSelectedEmail} />
          )}
        </TabsContent>

        <TabsContent value="drafts" className="mt-4">
          <DraftsPanel drafts={drafts} />
        </TabsContent>

        <TabsContent value="calendar" className="mt-4">
          {!googleStatus?.configured ? (
            <p className="text-sm text-muted-foreground">{googleStatusMessage}</p>
          ) : !googleStatus.reachable ? (
            <p className="text-sm text-muted-foreground">{googleStatusMessage}</p>
          ) : events.length === 0 ? (
            <p className="text-sm text-muted-foreground">No upcoming Google Calendar events were found.</p>
          ) : (
            <CalendarView events={events} />
          )}
        </TabsContent>

        <TabsContent value="docs" className="mt-4">
          {!googleStatus?.configured ? (
            <p className="text-sm text-muted-foreground">{googleStatusMessage}</p>
          ) : !googleStatus.reachable ? (
            <p className="text-sm text-muted-foreground">{googleStatusMessage}</p>
          ) : docs.length === 0 ? (
            <p className="text-sm text-muted-foreground">No Google Docs files were returned.</p>
          ) : (
            <div className="space-y-3">
              {docs.map((doc) => (
                <a
                  key={doc.id}
                  href={doc.url || "#"}
                  target="_blank"
                  rel="noreferrer"
                  className="flex items-center justify-between rounded-none border border-border/60 bg-card/60 px-4 py-3 transition-none hover:border-foreground/20 hover:bg-card"
                >
                  <span className="font-medium text-foreground">{doc.name}</span>
                  <span className="text-xs text-muted-foreground">{doc.url ? "Open doc" : "No link available"}</span>
                </a>
              ))}
            </div>
          )}
        </TabsContent>
      </Tabs>
    </div>
  );
}

