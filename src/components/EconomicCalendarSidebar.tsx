"use client";

import { CalendarDays, Clock3 } from "lucide-react";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { compareCalendarMetricEvents, filterReleaseDiaryEvents, type CalendarRegionFilter } from "@/lib/economic-calendar-view";
import { formatLiveSourceLabel } from "@/lib/live-source-label";
import { getClientJsonCache, refreshClientJson } from "@/lib/client-json-cache";
import { formatClaimsCount } from "@/lib/claims-display";
import { formatLaborChange, isLaborChangeMetric } from "@/lib/labor-period-change";
import { NfpPredictionRow } from './NfpPredictionRow';
import type { NfpCalendarPrediction } from '../lib/nfp-calendar-prediction';

type CalendarEvent = {
  metricId: string;
  metricName: string;
  unit: string;
  region: "US" | "UK" | "EA" | "OTHER";
  source: string | null;
  liveSource: string | null;
  family: string | null;
  scheduledDate: string | null;
  scheduledTime: string | null;
  scheduledAt: string | null;
  scheduledTimeLabel: string;
  status: "released" | "pending" | "upcoming" | "past" | "unscheduled";
  scheduleType: "scheduled" | "daily" | "hourly" | "unannounced" | "source-error";
  scheduleNote: string | null;
  actual: number | null;
  actualReleasedAt: string | null;
  forecast: number | null;
  previous: number | null;
  previousChange?: number | null;
  releasedAt: string | null;
  officialSource: string | null;
  updatedAt: string | null;
};

type CalendarPayload = {
  nfpPrediction?: NfpCalendarPrediction | null;
  today: string;
  weekStart: string;
  weekEnd: string;
  timeZone: string;
  todayEvents: CalendarEvent[];
  dailyEvents: CalendarEvent[];
  recentEvents: CalendarEvent[];
  week: Record<string, CalendarEvent[]>;
  lastUpdated: string | null;
  calendarRefreshStatus?: {
    lastAttemptAt: string | null;
    lastSuccessAt: string | null;
    status: "running" | "partial" | "success" | "failed" | null;
    lastError: string | null;
    failedFetchers: string[];
    sourceErrorCount: number;
  } | null;
  consensusUpdatedAt: string | null;
  allEvents: CalendarEvent[];
  nextReleaseEvents: CalendarEvent[];
  coverage: { totalMetrics: number; exactTime: number; deadline: number; dateOnly: number; daily: number; hourly: number; unannounced: number; sourceErrors: number };
  error?: string;
};

type ExpectationHistory = { history?: Array<{ date: string; value: number; releasedAt?: string | null }> };

type Tab = "upcoming" | "history" | "all";
const COUNTRY_LABEL: Record<CalendarRegionFilter, string> = {
  ALL: "all countries",
  US: "the United States",
  UK: "the United Kingdom",
  EA: "the Euro Area",
};

const UK_CONSUMER_EXPECTATION_METRICS = [
  { id: "uk-inflation-exp-1y", label: "Consumer Expectations (BOE Survey) 1Y" },
  { id: "uk-inflation-exp-2y", label: "Consumer Expectations (BOE Survey) 2Y" },
  { id: "uk-inflation-exp-5y", label: "Consumer Expectations (BOE Survey) 5Y" },
  { id: "uk-citi-yougov-inflation-exp-1y", label: "Consumer Expectations (Citi/YouGov) 1Y" },
  { id: "uk-citi-yougov-inflation-exp-5-10y", label: "Consumer Expectations (Citi/YouGov) 5–10Y" },
] as const;

/**
 * All economic calendar dates/times displayed in the UI
 * are based on UK local time.
 *
 * Europe/London automatically handles:
 * - BST (UTC+1) during summer
 * - GMT (UTC+0) during winter
 */
const DISPLAY_TIME_ZONE = "Europe/London";

const FLAG: Record<CalendarEvent["region"], string> = {
  US: "🇺🇸",
  UK: "🇬🇧",
  EA: "🇪🇺",
  OTHER: "🌐",
};

function formatDay(day: string) {
  const d = new Date(`${day}T12:00:00Z`);

  return d.toLocaleDateString("en-GB", {
    weekday: "short",
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: DISPLAY_TIME_ZONE,
  });
}

function formatTime(time: string | null) {
  return time ?? "Time unavailable";
}

function formatValue(value: number | null, unit: string) {
  if (value == null || !Number.isFinite(value)) return "—";
  const number = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 2 }).format(value);
  const suffix: Record<string, string> = {
    percent: "%", thousands: "k", usd_billions: "bn USD", eur_millions: "m EUR", gbp_millions: "m GBP",
    hours: " hrs", posts: " posts",
  };
  return `${number}${suffix[unit] ?? ""}`;
}

function formatCalendarValue(event: CalendarEvent, value: number | null, column: "previous" | "forecast" | "actual") {
  // ADP publishes the month-over-month job change directly. Unlike payroll
  // level series, its calendar values must not be differenced a second time.
  if (event.metricId === "us-adp-change") {
    return formatLaborChange(value, { id: event.metricId, unit: event.unit });
  }
  // Participation is a published rate; the dashboard shows its level, not a
  // month-over-month point change.
  if (event.metricId === "us-participation") {
    return formatValue(value, event.unit);
  }
  if (isLaborChangeMetric(event.metricId)) {
    const change = column === "previous"
      ? event.previousChange
      : value != null && event.previous != null ? value - event.previous : null;
    return formatLaborChange(change, { id: event.metricId, unit: event.unit });
  }
  if (event.metricId === "us-initial-claims" || event.metricId === "us-continuing-claims") {
    return formatClaimsCount(value);
  }
  return formatValue(value, event.unit);
}

function statusLabel(status: CalendarEvent["status"]) {
  if (status === "released") return "Released";
  if (status === "pending") return "Pending";
  if (status === "upcoming") return "Upcoming";
  if (status === "unscheduled") return "No date";
  return "Past";
}

function calendarMetricName(event: CalendarEvent) {
  return UK_CONSUMER_EXPECTATION_METRICS.find(metric => metric.id === event.metricId)?.label ?? event.metricName;
}

function formatLastUpdated(timestamp: string) {
  const date = new Date(timestamp);

  if (Number.isNaN(date.getTime())) {
    return "Unknown";
  }

  return date.toLocaleString("en-GB", {
    timeZone: DISPLAY_TIME_ZONE,
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export function EconomicCalendarSidebar({ onReleaseSelect, active = true }: { active?: boolean; onReleaseSelect?: (event: { metricId: string; region: string; metricName: string }) => void }) {
  const countrySelectId = useId();
  const initialPayload = getClientJsonCache<CalendarPayload>("economic-calendar:sidebar", false) ?? null;
  const [tab, setTab] = useState<Tab>("upcoming");
  const [country, setCountry] = useState<CalendarRegionFilter>("ALL");
  const [payload, setPayload] = useState<CalendarPayload | null>(initialPayload);
  const [loading, setLoading] = useState(initialPayload == null);
  const [error, setError] = useState("");
  const [clockNow, setClockNow] = useState<Date | null>(null);
  const [expectationHistory, setExpectationHistory] = useState<Record<string, { date: string; value: number; releasedAt?: string | null; previousValue: number | null } | null>>({});
  const announced = useRef(new Set<string>());
  const requestInFlight = useRef(false);
  const releaseRefreshPending = useRef(false);

  useEffect(() => {
    if (!active) return;
    const updateClock = () => setClockNow(new Date());
    updateClock();
    const timer = window.setInterval(updateClock, 1_000);
    return () => window.clearInterval(timer);
  }, [active]);

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    const refreshReadings = () => { void Promise.all(UK_CONSUMER_EXPECTATION_METRICS.map(async metric => {
      try {
        const response = await fetch(`/api/metrics/${encodeURIComponent(metric.id)}?limit=24`, { cache: "no-store", signal: controller.signal });
        if (!response.ok) return [metric.id, null] as const;
        const data = await response.json() as ExpectationHistory;
        const latestRows = [...new Map((data.history ?? []).filter(point => Number.isFinite(point.value)).map(point => [point.date, point])).values()].sort((a, b) => a.date.localeCompare(b.date));
        const latest = latestRows.at(-1);
        const previous = latestRows.at(-2);
        return [metric.id, latest && Number.isFinite(latest.value) ? {
          ...latest,
          previousValue: previous && Number.isFinite(previous.value) ? previous.value : null,
        } : null] as const;
      } catch {
        return [metric.id, null] as const;
      }
    })).then(readings => {
      if (!controller.signal.aborted) setExpectationHistory(Object.fromEntries(readings));
    }); };
    refreshReadings();
    const timer = window.setInterval(refreshReadings, 60_000);
    window.addEventListener('macrohub:release-updates', refreshReadings);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      window.removeEventListener('macrohub:release-updates', refreshReadings);
    };
  }, [active]);

  const load = useCallback(async (): Promise<void> => {
    if (requestInFlight.current) return;
    requestInFlight.current = true;
    try {
      const data = await refreshClientJson<CalendarPayload>(
        "economic-calendar:sidebar",
        `/api/economic-calendar?timezone=${encodeURIComponent(DISPLAY_TIME_ZONE)}`,
        "Economic calendar request failed."
      );

      if (data.error) {
        throw new Error(data.error);
      }

      const now = Date.now();
      const eventsByReleaseTime = new Map<string, Map<string, CalendarEvent>>();
      for (const event of data.allEvents ?? []) {
        if (!event.scheduledAt) continue;
        const metricsAtTime = eventsByReleaseTime.get(event.scheduledAt) ?? new Map<string, CalendarEvent>();
        metricsAtTime.set(event.metricId, event);
        eventsByReleaseTime.set(event.scheduledAt, metricsAtTime);
      }

      for (const [scheduledAt, groupedEvents] of eventsByReleaseTime) {
        const events = [...groupedEvents.values()].sort((a, b) => regionOrder(a.region) - regionOrder(b.region) || a.metricName.localeCompare(b.metricName));
        const remaining = Date.parse(scheduledAt) - now;
        const stage = remaining > 60_000 && remaining <= 120_000
          ? "2m"
          : remaining > 0 && remaining <= 60_000
            ? "1m"
            : null;
        if (!stage) continue;

        const metrics = events.map(event => ({
          metricId: event.metricId,
          metricName: event.metricName,
          region: event.region,
          forecastLabel: formatCalendarValue(event, event.forecast, "forecast"),
          previousLabel: formatCalendarValue(event, event.previous, "previous"),
        }));
        const key = `${scheduledAt}:${stage}:${metrics.map(metric => metric.metricId).sort().join(",")}`;
        if (announced.current.has(key)) continue;
        announced.current.add(key);

        const firstEvent = events[0];
        window.dispatchEvent(new CustomEvent("macrohub:release-notice", {
          detail: {
            kind: "reminder",
            metricId: firstEvent.metricId,
            metricName: firstEvent.metricName,
            region: firstEvent.region,
            metrics,
            stage,
            secondsRemaining: Math.max(1, Math.ceil(remaining / 1000)),
            scheduledAt,
            releaseDateLabel: new Date(scheduledAt).toLocaleDateString("en-GB", {
              timeZone: DISPLAY_TIME_ZONE,
              weekday: "short",
              day: "2-digit",
              month: "short",
              year: "numeric",
            }),
            releaseTimeLabel: firstEvent.scheduledTimeLabel || new Date(scheduledAt).toLocaleTimeString("en-GB", {
              timeZone: DISPLAY_TIME_ZONE,
              hour: "2-digit",
              minute: "2-digit",
              hourCycle: "h23",
            }),
          },
        }));
      }

      setPayload(data);
      setError("");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Economic calendar unavailable."
      );
    } finally {
      setLoading(false);
      requestInFlight.current = false;
      if (releaseRefreshPending.current) {
        releaseRefreshPending.current = false;
        void load();
      }
    }
  }, []);

  useEffect(() => {
    if (!active) return;
    const saved = getClientJsonCache<CalendarPayload>("economic-calendar:sidebar");
    if (saved) { setPayload(saved); setLoading(false); }
    void load();

    const onRelease = () => {
      if (requestInFlight.current) releaseRefreshPending.current = true;
      else void load();
    };
    window.addEventListener("macrohub:release-updates", onRelease);
    // Status changes throughout release day, so refresh the UI
    // without requiring the whole dashboard to reload.
    const timer = window.setInterval(() => {
      void load();
    }, 10_000);

    return () => {
      window.clearInterval(timer);
      window.removeEventListener("macrohub:release-updates", onRelease);
    };
  }, [active, load]);

  const consumerExpectationReadings = useMemo(() => {
    const events = [...(payload?.recentEvents ?? []), ...(payload?.allEvents ?? []), ...(payload?.nextReleaseEvents ?? [])];
    return UK_CONSUMER_EXPECTATION_METRICS.map(metric => {
      const matches = events.filter(event => event.metricId === metric.id && event.actual != null);
      matches.sort((a, b) => (b.actualReleasedAt ?? b.scheduledDate ?? "").localeCompare(a.actualReleasedAt ?? a.scheduledDate ?? ""));
      const sourceEvent = matches[0];
      const history = expectationHistory[metric.id];
      const actual = history?.value ?? sourceEvent?.actual ?? null;
      // The diary date is the publication timestamp, not the current date or
      // the survey's reference month. The history API's `date` is a period
      // date, so only use actual publication timestamps here.
      const date = history?.releasedAt ?? sourceEvent?.actualReleasedAt ??
        (sourceEvent?.actual != null ? sourceEvent.scheduledDate : null) ?? null;
      const publication = date && Number.isFinite(Date.parse(date)) ? new Date(date) : null;
      const publicationDay = publication ? new Intl.DateTimeFormat('en-CA', { timeZone: DISPLAY_TIME_ZONE, year: 'numeric', month: '2-digit', day: '2-digit' }).format(publication) : null;
      const publicationTime = publication ? new Intl.DateTimeFormat('en-GB', { timeZone: DISPLAY_TIME_ZONE, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(publication) : null;
      const event: CalendarEvent = {
        metricId: metric.id,
        metricName: metric.label,
        unit: sourceEvent?.unit ?? "percent",
        region: "UK",
        source: sourceEvent?.source ?? null,
        liveSource: sourceEvent?.liveSource ?? null,
        family: sourceEvent?.family ?? null,
        scheduledDate: publicationDay,
        scheduledTime: publicationTime,
        scheduledAt: date,
        scheduledTimeLabel: publicationTime ?? 'Time unavailable',
        status: actual == null ? "unscheduled" : "released",
        scheduleType: "scheduled",
        scheduleNote: null,
        actual,
        actualReleasedAt: date,
        forecast: sourceEvent?.forecast ?? null,
        previous: sourceEvent?.previous ?? history?.previousValue ?? null,
        previousChange: sourceEvent?.previousChange ?? null,
        releasedAt: sourceEvent?.releasedAt ?? date,
        officialSource: sourceEvent?.officialSource ?? null,
        updatedAt: sourceEvent?.updatedAt ?? null,
      };
      return { ...metric, event };
    });
  }, [payload, expectationHistory]);

  const diaryGroups = useMemo(() => {
    if (!payload) return [] as { date: string; events: CalendarEvent[] }[];
    if (tab !== "all") {
      const historyAndUpcoming = [...(payload.recentEvents ?? []), ...(payload.allEvents ?? []), ...(payload.nextReleaseEvents ?? []),
        ...consumerExpectationReadings.map(reading => reading.event),
      ].map(event => {
        if (event.previous != null) return event;
        const latestExpectation = consumerExpectationReadings.find(reading => reading.id === event.metricId);
        const previous = event.actual == null
          ? latestExpectation?.event.actual
          : latestExpectation?.event.previous;
        return previous != null
          ? { ...event, previous }
          : event;
      });
      const uniqueEvents = new Map<string, CalendarEvent>();
      for (const event of filterReleaseDiaryEvents(historyAndUpcoming, tab, payload.today, country)) {
        uniqueEvents.set(`${event.metricId}:${event.scheduledDate}`, event);
      }
      const groups = new Map<string, CalendarEvent[]>();
      for (const event of [...uniqueEvents.values()].sort(compareCalendarEvents)) {
        const day = event.scheduledDate!;
        groups.set(day, [...(groups.get(day) ?? []), event]);
      }
      return Array.from(groups, ([date, events]) => ({ date, events }))
        .sort((a, b) => tab === "history" ? b.date.localeCompare(a.date) : a.date.localeCompare(b.date))
        .map(({ date, events }) => ({ date: formatDay(date), events }));
    }
    return [];
  }, [payload, tab, country, consumerExpectationReadings]);

  const allMetricEvents = useMemo(() => {
    const events = (payload?.nextReleaseEvents ?? []).filter(event => event.region !== "OTHER" && (country === "ALL" || event.region === country));
    return events.sort((a, b) => regionOrder(a.region) - regionOrder(b.region) ||
      (a.scheduledDate ?? "9999-12-31").localeCompare(b.scheduledDate ?? "9999-12-31") ||
      (a.scheduledTime ?? "99:99").localeCompare(b.scheduledTime ?? "99:99") ||
      compareCalendarMetricEvents(a, b));
  }, [payload, country]);

  // History is the shared sizing reference, independent of the selected diary
  // section or country filter. Upcoming and All Metrics must not resize the
  // surrounding dashboard when their content changes.
  const sizingEvents = useMemo(() => payload ? filterReleaseDiaryEvents([
    ...(payload.recentEvents ?? []), ...(payload.allEvents ?? []), ...(payload.nextReleaseEvents ?? []),
    ...consumerExpectationReadings.map(reading => reading.event),
  ], "history", payload.today, "ALL") : consumerExpectationReadings.map(reading => reading.event), [payload, consumerExpectationReadings]);
  const sizingRef = useCalendarDiarySizing(sizingEvents, active);

  const emptyText = tab === "upcoming"
    ? `No scheduled releases for ${COUNTRY_LABEL[country]} today or in the next 7 days.`
    : tab === "history"
      ? `No published releases for ${COUNTRY_LABEL[country]} in the last 7 days.`
      : `No metrics are available for ${COUNTRY_LABEL[country]}.`;

  return (
    <section className="economic-calendar-sidebar">
      <div ref={sizingRef} className="release-diary-sizer" aria-hidden="true">
        {sizingEvents.map((event, index) => <div key={`${event.metricId}-${index}`}>
          <span className="release-diary-time">{event.scheduledTimeLabel ?? formatTime(event.scheduledTime)}</span>
          <span className="release-diary-name"><i>{FLAG[event.region]}</i><span>{event.metricName}</span></span>
        </div>)}
      </div>
      <div className="economic-calendar-head">
        <div>
          <div className="economic-calendar-kicker">
            <CalendarDays size={14} />
            ECONOMIC CALENDAR
          </div>

          <h2>Release Diary</h2>
          <div className="economic-calendar-subtitle-row">
            <p className="economic-calendar-subtitle">Official data. At a glance.</p>
            <div className="economic-calendar-clock" aria-label="Current London time">
              <div className="economic-calendar-clock-line">
                <Clock3 size={13} aria-hidden="true" />
                <time dateTime={clockNow?.toISOString()}>
                  {clockNow?.toLocaleTimeString("en-GB", {
                    timeZone: DISPLAY_TIME_ZONE,
                    hour: "2-digit",
                    minute: "2-digit",
                    second: "2-digit",
                    hourCycle: "h23",
                  }) ?? "--:--:--"}
                </time>
              </div>
              <span>London</span>
            </div>
          </div>
        </div>

      </div>

      <div className="economic-calendar-country-filter">
        <label htmlFor={countrySelectId}>Country</label>
        <select id={countrySelectId} value={country} onChange={event => setCountry(event.target.value as CalendarRegionFilter)}>
          <option value="ALL">All countries</option>
          <option value="US">United States</option>
          <option value="UK">United Kingdom</option>
          <option value="EA">Euro Area</option>
        </select>
      </div>

      <div className="economic-calendar-tabs">
        <button
          type="button"
          className={tab === "upcoming" ? "active" : ""}
          onClick={() => setTab("upcoming")}
        >
          Upcoming
        </button>

        <button
          type="button"
          className={tab === "history" ? "active" : ""}
          onClick={() => setTab("history")}
        >
          History
        </button>
        <button type="button" className={tab === "all" ? "active" : ""} onClick={() => setTab("all")}>
          All Metrics
        </button>
      </div>

      {loading && !payload ? (
        <div className="economic-calendar-empty">
          Loading release calendar…
        </div>
      ) : error ? (
        <div className="economic-calendar-error">
          <b>Calendar unavailable</b>
          <span>{error}</span>

          <button
            type="button"
            onClick={() => void load()}
          >
            Try again
          </button>
        </div>
      ) : (
        <>
          {tab !== "all" && <div className="release-diary-window-note">{tab === "upcoming" ? "Today and next 7 days" : "Last 7 days · Published releases"}</div>}
          {tab==='upcoming'&&(country==='ALL'||country==='US')&&payload?.nfpPrediction&&<NfpPredictionRow prediction={payload.nfpPrediction}/>}
          {tab === "all"
            ? <AllMetricsDiary events={allMetricEvents} onSelect={onReleaseSelect} emptyText={emptyText} />
            : <CalendarDiary groups={diaryGroups} onSelect={onReleaseSelect} emptyText={emptyText} />}
        </>
      )}

      {payload && (payload.lastUpdated || payload.consensusUpdatedAt || payload.calendarRefreshStatus) && (
        <div className="economic-calendar-footer">
          {payload.lastUpdated && <><span className="economic-calendar-footer-label">Calendar schedule last synced</span>{" "}{formatLastUpdated(payload.lastUpdated)}</>}
          {payload.calendarRefreshStatus?.status === "partial" && <div>Some schedules could not be confirmed; previous dates were kept where available.</div>}
          {payload.calendarRefreshStatus?.status === "failed" && <div>The latest refresh failed; showing the last successful schedule.</div>}
          <div>ShowMyTrades consensus last fetched {payload.consensusUpdatedAt ? formatLastUpdated(payload.consensusUpdatedAt) : "not yet synced"}.</div>
        </div>
      )}
    </section>
  );
}

function compareCalendarEvents(a: CalendarEvent, b: CalendarEvent) {
  return (a.scheduledDate ?? "9999-12-31").localeCompare(b.scheduledDate ?? "9999-12-31") ||
    (a.scheduledTime ?? "99:99").localeCompare(b.scheduledTime ?? "99:99") ||
    compareCalendarMetricEvents(a, b);
}

function regionOrder(region: CalendarEvent["region"]) {
  return region === "US" ? 0 : region === "UK" ? 1 : region === "EA" ? 2 : 3;
}

function regionLabel(region: CalendarEvent["region"]) {
  return region === "US" ? "United States" : region === "UK" ? "United Kingdom" : region === "EA" ? "Euro Area" : "Other";
}

function useCalendarDiarySizing(content: unknown, active: boolean) {
  const diaryRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!active) return;
    const diary = diaryRef.current;
    const overview = diary?.closest<HTMLElement>(".overview-page, .macro-dashboard-layout");
    if (!diary || !overview) return;
    let cancelled = false;
    const fitNames = () => {
      if (cancelled) return;
      const widths = [...diary.querySelectorAll<HTMLElement>(".release-diary-name, .all-metrics-name")].map(name => {
        const range = document.createRange();
        range.selectNodeContents(name.querySelector("span") ?? name);
        return range.getBoundingClientRect().width + (name.querySelector("i")?.getBoundingClientRect().width ?? 0) + 7;
      });
      overview.style.setProperty("--diary-release-width", `${Math.ceil(Math.max(widths.length ? 140 : 290, ...widths))}px`);
      const timeWidths = [...diary.querySelectorAll<HTMLElement>(".release-diary-time, .all-metrics-next-release")].map(time => {
        const range = document.createRange();
        range.selectNodeContents(time);
        return range.getBoundingClientRect().width;
      });
      overview.style.setProperty("--diary-time-width", `${Math.ceil(Math.max(timeWidths.length ? 46 : 88, ...timeWidths)) + 2}px`);
    };
    fitNames();
    void document.fonts.ready.then(fitNames);
    return () => {
      cancelled = true;
      overview.style.removeProperty("--diary-release-width");
      overview.style.removeProperty("--diary-time-width");
    };
  }, [content, active]);
  return diaryRef;
}

function AllMetricsDiary({ events, onSelect, emptyText }: {
  events: CalendarEvent[];
  onSelect?: (event: { metricId: string; region: string; metricName: string }) => void;
  emptyText: string;
}) {
  const listRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const list = listRef.current;
    if (!list) return;
    let cancelled = false;
    const fitNames = () => {
      if (cancelled) return;
      const widths = [...list.querySelectorAll(".all-metrics-name")].map(name => {
        const range = document.createRange();
        range.selectNodeContents(name);
        return range.getBoundingClientRect().width;
      });
      // This column may scroll inside the fixed sidebar; it never changes
      // the surrounding dashboard width established by History.
      list.style.setProperty("--diary-all-metrics-width", `${Math.ceil(Math.max(140, ...widths)) + 2}px`);
    };
    fitNames();
    void document.fonts.ready.then(fitNames);
    return () => { cancelled = true; };
  }, [events]);
  if (!events.length) return <div className="economic-calendar-list release-diary"><div className="economic-calendar-empty">{emptyText}</div></div>;
  const groups = new Map<CalendarEvent["region"], CalendarEvent[]>();
  for (const event of events) groups.set(event.region, [...(groups.get(event.region) ?? []), event]);
  return <div ref={listRef} className="economic-calendar-list release-diary all-metrics-diary">
    <div className="all-metrics-diary-head" aria-hidden="true"><span>Next release</span><span>Metric</span><span>Source</span><span>Status</span></div>
    {[...groups.entries()].sort(([a], [b]) => regionOrder(a) - regionOrder(b)).map(([region, regionEvents]) => <section className="release-diary-group" key={region}>
      <h3>{FLAG[region]} {regionLabel(region)} <span>· {regionEvents.length} metrics</span></h3>
      {regionEvents.map((event, index) => {
        const dateLabel = event.scheduledDate ? formatDay(event.scheduledDate) : event.scheduleType === "daily" ? "Daily" : event.scheduleType === "hourly" ? "Hourly" : event.scheduleType === "source-error" ? "Schedule unavailable" : "Not announced";
        const timeLabel = event.scheduledDate ? event.scheduledTimeLabel ?? formatTime(event.scheduledTime) : "";
        const eventStatusLabel = event.scheduleType === "hourly" ? "Hourly" : event.scheduleType === "daily" ? "Daily" : event.scheduleType === "source-error" ? "Source unavailable" : event.status === "unscheduled" ? "Not announced" : statusLabel(event.status);
        const canOpen = event.region !== "OTHER";
        return <div key={`${event.metricId}-${index}`} className={`all-metrics-diary-row ${event.status} ${canOpen ? "is-component-link" : ""}`} role={canOpen ? "button" : undefined} tabIndex={canOpen ? 0 : undefined} title={event.scheduleNote ?? undefined} onClick={() => { if (canOpen) onSelect?.(event); }} onKeyDown={keyboardEvent => { if (canOpen && (keyboardEvent.key === "Enter" || keyboardEvent.key === " ")) { keyboardEvent.preventDefault(); onSelect?.(event); } }}>
          <span className="all-metrics-next-release"><b>{dateLabel}</b>{timeLabel && <small>{timeLabel}</small>}</span>
          <span className="all-metrics-name">{calendarMetricName(event)}</span>
          <span className="all-metrics-source">{formatLiveSourceLabel(event.liveSource)}</span>
          <span className={`release-diary-status ${event.status}`}><i />{eventStatusLabel}</span>
        </div>;
      })}
    </section>)}
  </div>;
}

function CalendarDiary({ groups, onSelect, emptyText }: {
  groups: { date: string; events: CalendarEvent[] }[];
  onSelect?: (event: { metricId: string; region: string; metricName: string }) => void;
  emptyText: string;
}) {
  if (!groups.length) return <div className="economic-calendar-list release-diary"><div className="economic-calendar-empty">{emptyText}</div></div>;
  return <div className="economic-calendar-list release-diary">
    <div className="release-diary-head" aria-hidden="true"><span>Date &amp; time</span><span>Release</span><span>Previous<br />change</span><span>Forecast<br />change</span><span>Actual<br />change</span><span>Status</span></div>
    {groups.map((group, groupIndex) => <section className="release-diary-group" key={`${group.date}-${groupIndex}`}>
      <h3>{group.date}</h3>
      {group.events.map((event, index) => {
        const canOpen = event.region !== "OTHER" && event.status !== "unscheduled";
        const timeLabel = event.scheduleType === "daily"
          ? "Daily"
          : event.scheduleType === "hourly"
            ? "Hourly"
            : event.scheduledDate
              ? event.scheduledTimeLabel ?? formatTime(event.scheduledTime)
              : "—";
        const timeUnavailable = timeLabel === "Time unavailable";
        return <div key={`${event.metricId}-${event.scheduledAt ?? event.scheduledDate ?? index}`} className={`release-diary-row ${event.status} ${canOpen ? "is-component-link" : ""}`} role={canOpen ? "button" : undefined} tabIndex={canOpen ? 0 : undefined} title={event.scheduleNote ?? undefined} onClick={() => { if (canOpen) onSelect?.(event); }} onKeyDown={keyboardEvent => { if (canOpen && (keyboardEvent.key === "Enter" || keyboardEvent.key === " ")) { keyboardEvent.preventDefault(); onSelect?.(event); } }}>
          <span className={`release-diary-time${timeUnavailable ? " unavailable" : ""}`}>
            {timeUnavailable ? <>Time<br />unavailable</> : timeLabel}
          </span>
          <span className="release-diary-name"><i>{FLAG[event.region]}</i><span>{calendarMetricName(event)}</span></span>
          <span className="release-diary-value">{formatCalendarValue(event, event.previous, "previous")}</span>
          <span className="release-diary-value" title="Survey consensus from the public economic calendar feed">{formatCalendarValue(event, event.forecast, "forecast")}</span>
          <span className="release-diary-value">{formatCalendarValue(event, event.actual, "actual")}</span>
          <span className={`release-diary-status ${event.status}`}><i />{event.scheduleType === "hourly" ? "Hourly" : event.scheduleType === "daily" ? "Daily" : statusLabel(event.status)}</span>
        </div>;
      })}
    </section>)}
  </div>;
}
