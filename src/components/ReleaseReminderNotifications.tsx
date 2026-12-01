"use client";

import { CalendarDays, Clock3, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

export type ReleaseReminderMetric = {
  metricId: string;
  metricName: string;
  region: string;
  forecastLabel: string;
  previousLabel: string;
};

type ReminderNotice = {
  kind: "reminder";
  metricId: string;
  metricName: string;
  region: string;
  metrics: ReleaseReminderMetric[];
  stage: "2m" | "1m";
  secondsRemaining: number;
  scheduledAt: string;
  releaseDateLabel: string;
  releaseTimeLabel: string;
};

type QueuedReminder = ReminderNotice & { id: string };

const AUTO_DISMISS_MS = 12_000;

function formatCountdown(seconds: number) {
  const minutes = Math.floor(seconds / 60).toString().padStart(2, "0");
  const remainder = (seconds % 60).toString().padStart(2, "0");
  return `${minutes}:${remainder}`;
}

function regionName(region: string) {
  if (region === "US") return "United States";
  if (region === "UK") return "United Kingdom";
  if (region === "EA") return "Euro Area";
  return region;
}

export function ReleaseReminderNotifications({
  active = true,
  onOpenRelease,
}: {
  active?: boolean;
  onOpenRelease?: (metric: ReleaseReminderMetric) => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [queue, setQueue] = useState<QueuedReminder[]>([]);
  const [now, setNow] = useState(0);
  const current = queue[0] ?? null;
  const currentId = current?.id;
  const currentStage = current?.stage;

  const removeCurrent = useCallback(() => {
    setQueue(items => items.slice(1));
  }, []);

  useEffect(() => {
    if (!active) return;
    const handleNotice = (event: Event) => {
      const notice = (event as CustomEvent<ReminderNotice>).detail;
      if (notice?.kind !== "reminder" || !notice.metricId || !notice.scheduledAt) return;

      const id = notice.scheduledAt;
      setQueue(items => {
        const existing = items.findIndex(item => item.id === id);
        if (existing >= 0) {
          return items.map((item, index) => index === existing ? { ...notice, id } : item);
        }
        return [...items, { ...notice, id }];
      });
    };

    window.addEventListener("macrohub:release-notice", handleNotice);
    return () => window.removeEventListener("macrohub:release-notice", handleNotice);
  }, [active]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (active && currentId && dialog && !dialog.open) dialog.showModal();
  }, [active, currentId]);

  useEffect(() => {
    if (!active || !currentId) return;
    const updateNow = () => setNow(Date.now());
    updateNow();
    const timer = window.setInterval(updateNow, 1_000);
    return () => window.clearInterval(timer);
  }, [active, currentId]);

  useEffect(() => {
    if (!active || !currentId) return;
    const timer = window.setTimeout(() => dialogRef.current?.close(), AUTO_DISMISS_MS);
    return () => window.clearTimeout(timer);
  }, [active, currentId, currentStage]);

  const closeCurrent = () => {
    if (dialogRef.current?.open) dialogRef.current.close();
    else removeCurrent();
  };

  if (!active || !current) return null;

  const scheduledTime = Date.parse(current.scheduledAt);
  const secondsRemaining = Number.isFinite(scheduledTime) && now
    ? Math.max(0, Math.ceil((scheduledTime - now) / 1_000))
    : Math.max(0, current.secondsRemaining);
  const isFinalNotice = current.stage === "1m";
  const metrics = current.metrics;
  const regions = Array.from(new Set(metrics.map(metric => regionName(metric.region))));
  const regionSummary = regions.length > 2 ? `${regions.length} regions` : regions.join(" · ");
  const title = metrics.length === 1 ? metrics[0].metricName : `${metrics.length} releases`;
  const noticeMessage = isFinalNotice
    ? `${metrics.length === 1 ? "The scheduled release is" : `${metrics.length} releases are`} one minute away.`
    : "A final heads-up will appear when one minute remains.";

  return (
    <dialog
      ref={dialogRef}
      className="release-reminder-dialog"
      aria-labelledby="release-reminder-title"
      onClose={removeCurrent}
      onClick={event => {
        if (event.target === event.currentTarget) closeCurrent();
      }}
    >
      <section
        key={`${current.id}:${current.stage}`}
        className={`release-reminder-card${isFinalNotice ? " is-final" : ""}`}
        aria-describedby="release-reminder-description"
      >
        <header className="release-reminder-header">
          <span className="release-reminder-icon" aria-hidden="true"><Clock3 size={17} /></span>
          <span className="release-reminder-eyebrow" aria-live="polite">
            {isFinalNotice ? "Final heads-up" : "Upcoming release"} · {regionSummary}
          </span>
          <button type="button" className="release-reminder-close" aria-label="Dismiss release alert" onClick={closeCurrent}>
            <X size={17} />
          </button>
        </header>

        <h2 id="release-reminder-title">{title}</h2>
        <p id="release-reminder-description" className="release-reminder-description">
          {metrics.length === 1
            ? `Scheduled economic data release · ${regionName(metrics[0].region)}`
            : "These metrics are scheduled to publish together."}
        </p>

        <div className="release-reminder-schedule">
          <CalendarDays size={14} aria-hidden="true" />
          <span>{current.releaseDateLabel} · {current.releaseTimeLabel} London</span>
        </div>

        <div className="release-reminder-countdown-label">Release in</div>
        <time className="release-reminder-countdown" dateTime={`PT${secondsRemaining}S`} aria-live="off">
          {formatCountdown(secondsRemaining)}
        </time>
        <div className="release-reminder-countdown-caption">
          {secondsRemaining > 60 ? "minutes remaining" : secondsRemaining > 1 ? "minute remaining" : "release is due"}
        </div>

        <div className="release-reminder-metric-list" role="list" aria-label="Metrics in this release">
          {metrics.map(metric => (
            <article className="release-reminder-metric-row" role="listitem" key={metric.metricId}>
              <div className="release-reminder-metric-info">
                {onOpenRelease && metrics.length > 1
                  ? <button type="button" onClick={() => {
                    closeCurrent();
                    onOpenRelease(metric);
                  }}>{metric.metricName}</button>
                  : <strong>{metric.metricName}</strong>}
                <span>{regionName(metric.region)}</span>
              </div>
              <div className="release-reminder-metric-readings">
                <div><span>Consensus</span><strong>{metric.forecastLabel}</strong></div>
                <div><span>Previous / change</span><strong>{metric.previousLabel}</strong></div>
              </div>
            </article>
          ))}
        </div>

        <footer className="release-reminder-footer">
          <p>{noticeMessage}{metrics.length > 1 ? " Select a metric name to open its details." : ""}</p>
          <div className="release-reminder-actions">
            {onOpenRelease && metrics.length === 1 && (
              <button type="button" className="release-reminder-primary" onClick={() => {
                const metric = metrics[0];
                closeCurrent();
                onOpenRelease(metric);
              }}>
                View release details
              </button>
            )}
            <button type="button" className="release-reminder-dismiss" onClick={closeCurrent}>Dismiss</button>
          </div>
        </footer>
      </section>
    </dialog>
  );
}
