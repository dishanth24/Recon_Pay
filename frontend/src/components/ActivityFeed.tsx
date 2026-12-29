import { useEffect, useState } from "react";
import { Activity, Lock, X } from "lucide-react";
import { api } from "../api/client";
import { formatDateTime } from "../utils/format";
import { useAppUI } from "./AppUIContext";
import { readStoredPin } from "./PinGate";

export function ActivityFeed() {
  const { activityOpen, setActivityOpen } = useAppUI();
  const [events, setEvents] = useState<
    { id: number; action: string; actor_type: string; entity_type: string; entity_id: string; created_at: string | null }[]
  >([]);
  const [hasPin, setHasPin] = useState(false);

  useEffect(() => {
    if (!activityOpen) return;
    const pin = readStoredPin();
    setHasPin(Boolean(pin));
    if (!pin) return;
    api
      .getActivity(pin)
      .then((res) => setEvents(res.events))
      .catch(() => setEvents([]));
  }, [activityOpen]);

  if (!activityOpen) return null;

  return (
    <div
      className="fixed inset-0 z-[95] flex justify-end bg-black/45 backdrop-blur-sm"
      onClick={() => setActivityOpen(false)}
      role="dialog"
      aria-modal="true"
      aria-label="Live activity feed"
    >
      <aside
        className="card-soft flex h-full w-full max-w-sm flex-col border-l border-[#1A1A1C]/15 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="flex items-center justify-between border-b border-[#1A1A1C]/10 px-5 py-4">
          <span className="inline-flex items-center gap-2 font-display text-base font-black">
            <Activity className="h-4 w-4 text-[#FF4F17]" />
            Activity Feed
          </span>
          <button
            type="button"
            aria-label="Close"
            onClick={() => setActivityOpen(false)}
            className="rounded-lg p-1.5 hover:bg-[#ECE9E2]"
          >
            <X className="h-4 w-4" />
          </button>
        </header>

        <div className="flex-1 overflow-y-auto p-4">
          {!hasPin ? (
            <div className="rounded-2xl bg-[#FEF4E2] p-5 text-center text-xs font-semibold text-[#9A5204]">
              <Lock className="mx-auto mb-2 h-5 w-5" />
              Unlock Control or War Room with Manager PIN to view live audit events.
            </div>
          ) : events.length === 0 ? (
            <p className="py-10 text-center text-xs text-[#5A5854]">No events yet.</p>
          ) : (
            <ul className="space-y-2.5">
              {events.map((ev) => (
                <li
                  key={ev.id}
                  className="rounded-2xl border border-[#1A1A1C]/10 bg-white p-3 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-bold text-[#FF4F17]">
                      {ev.action.replaceAll(".", " · ")}
                    </span>
                    <span className="text-[10px] text-[#5A5854]">{ev.actor_type}</span>
                  </div>
                  <p className="mt-1 text-[11px] text-[#5A5854]">
                    {ev.entity_type} #{ev.entity_id} · {formatDateTime(ev.created_at)}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </div>
      </aside>
    </div>
  );
}
