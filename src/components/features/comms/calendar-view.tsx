"use client";

import { Card, CardContent } from "@/components/ui/card";
import { Calendar, Clock, MapPin } from "@/components/ui/pixel-icon";
import type { CalendarEvent } from "@/lib/types";

export function CalendarView({ events }: { events: CalendarEvent[] }) {
  return (
    <div className="space-y-2">
      {events.map((ev) => (
        <Card key={ev.id} className="transition-none hover:border-primary/20">
          <CardContent className="p-3 flex gap-3">
            <div className="w-10 h-10 rounded-none bg-primary/10 flex flex-col items-center justify-center shrink-0">
              <span className="text-xs text-primary font-medium">
                {new Date(ev.start).toLocaleDateString(undefined, { month: "short" })}
              </span>
              <span className="text-sm font-bold text-primary leading-none">
                {new Date(ev.start).getDate()}
              </span>
            </div>
            <div className="min-w-0">
              <p className="text-sm font-medium text-foreground">{ev.title}</p>
              <div className="flex items-center gap-3 mt-1 text-xs text-muted-foreground">
                <span className="flex items-center gap-1">
                  <Clock className="w-3 h-3" />
                  {new Date(ev.start).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                  {" - "}
                  {new Date(ev.end).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                </span>
                {ev.location && (
                  <span className="flex items-center gap-1">
                    <MapPin className="w-3 h-3" />{ev.location}
                  </span>
                )}
              </div>
            </div>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

