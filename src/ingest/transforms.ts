import type { MetricDef, Transform } from "@/catalog/metrics";

export interface RawPoint {
  date: string;
  value: number;
  releaseStage?: "flash" | "estimate" | "final" | "revised";
}

export interface TransformedPoint {
  date: string;
  value: number;
  rawValue: number;
  releaseStage?: RawPoint["releaseStage"];
}

/** Apply transforms only when the expected comparison period is present. */
export function applyTransform(
  points: RawPoint[],
  transform: Transform | "diff",
  frequency: MetricDef["frequency"] = "monthly"
): TransformedPoint[] {
  const byDate = new Map<string, RawPoint>();
  for (const point of points) {
    if (Number.isFinite(point.value) && isValidIsoDate(point.date)) {
      byDate.set(point.date, point);
    }
  }
  const sorted = [...byDate.values()].sort((a, b) => a.date.localeCompare(b.date));
  if (transform === "none" || transform === "level" || transform === "index" || transform === "published_rate") {
    return sorted.map((p) => ({ date: p.date, value: p.value, rawValue: p.value, releaseStage: p.releaseStage }));
  }

  const out: TransformedPoint[] = [];
  for (let i = 0; i < sorted.length; i++) {
    const cur = sorted[i];
    if (transform === "diff_3m") {
      const priorMonth = shiftMonthKey(cur.date, -3);
      const prev = findLatestInPeriod(sorted, i, (point) => point.date.slice(0, 7), priorMonth);
      if (prev) out.push({ date: cur.date, value: cur.value - prev.value, rawValue: cur.value, releaseStage: cur.releaseStage });
      continue;
    }
    if (transform === "diff" || transform === "pct_change") {
      const prev = findPriorObservation(sorted, i, cur.date, frequency);
      if (!prev) continue;
      const value =
        transform === "diff"
          ? cur.value - prev.value
          : prev.value === 0
            ? NaN
            : ((cur.value - prev.value) / Math.abs(prev.value)) * 100;
      if (!Number.isFinite(value)) continue;
      out.push({ date: cur.date, value, rawValue: cur.value, releaseStage: cur.releaseStage });
      continue;
    }

    if (transform === "pct_change_mom") {
      const prev = findPriorObservation(sorted, i, cur.date, frequency);
      if (!prev) continue;
      if (prev.value === 0) continue;
      out.push({
        date: cur.date,
        value: ((cur.value - prev.value) / Math.abs(prev.value)) * 100,
        rawValue: cur.value,
        releaseStage: cur.releaseStage,
      });
      continue;
    }

    if (transform === "pct_change_yoy") {
      const prev = findPriorYear(sorted, i, cur.date, frequency);
      if (!prev || prev.value === 0) continue;
      out.push({
        date: cur.date,
        value: ((cur.value - prev.value) / Math.abs(prev.value)) * 100,
        rawValue: cur.value,
        releaseStage: cur.releaseStage,
      });
    }
  }
  return out;
}

function findPriorObservation(
  points: RawPoint[],
  beforeIdx: number,
  date: string,
  frequency: MetricDef["frequency"]
): RawPoint | null {
  if (frequency === "monthly") {
    const target = shiftMonthKey(date, -1);
    return findLatestInPeriod(points, beforeIdx, (point) => point.date.slice(0, 7), target);
  }
  if (frequency === "quarterly") {
    const target = shiftMonthKey(date, -3);
    return findLatestInPeriod(points, beforeIdx, (point) => point.date.slice(0, 7), target);
  }
  if (frequency === "annual") {
    const targetYear = Number(date.slice(0, 4)) - 1;
    return findLatestInPeriod(points, beforeIdx, (point) => point.date.slice(0, 4), String(targetYear))
      ?? null;
  }

  const previous = points[beforeIdx - 1];
  if (!previous) return null;
  const gapDays = (dateNum(date) - dateNum(previous.date)) / 86_400_000;
  const maxGapDays = frequency === "daily" ? 4 : frequency === "weekly" ? 10 : 0;
  return gapDays > 0 && gapDays <= maxGapDays ? previous : null;
}

function findPriorYear(
  points: RawPoint[],
  beforeIdx: number,
  date: string,
  frequency: MetricDef["frequency"]
): RawPoint | null {
  if (frequency === "monthly") {
    const target = shiftYear(date).slice(0, 7);
    return findLatestInPeriod(points, beforeIdx, (point) => point.date.slice(0, 7), target);
  }
  if (frequency === "quarterly") {
    const target = shiftYear(date).slice(0, 7);
    return findLatestInPeriod(points, beforeIdx, (point) => point.date.slice(0, 7), target);
  }
  if (frequency === "annual") {
    const targetYear = Number(date.slice(0, 4)) - 1;
    return findLatestInPeriod(points, beforeIdx, (point) => point.date.slice(0, 4), String(targetYear));
  }

  const target = dateNum(shiftYear(date));
  let best: RawPoint | null = null;
  let bestDistance = Infinity;
  for (const point of points.slice(0, beforeIdx)) {
    const distance = Math.abs(dateNum(point.date) - target);
    if (distance < bestDistance) {
      best = point;
      bestDistance = distance;
    }
  }
  const maxDistanceDays = frequency === "daily" ? 7 : frequency === "weekly" ? 14 : 0;
  return best && bestDistance <= maxDistanceDays * 86_400_000 ? best : null;
}

function shiftYear(date: string): string {
  const [y, m, d] = date.split("-").map(Number);
  const year = y - 1;
  const maxDay = new Date(Date.UTC(year, m, 0)).getUTCDate();
  return `${String(year).padStart(4, "0")}-${String(m).padStart(2, "0")}-${String(Math.min(d ?? 1, maxDay)).padStart(2, "0")}`;
}

function shiftMonthKey(date: string, offset: number): string {
  const [year, month] = date.slice(0, 7).split("-").map(Number);
  const shifted = new Date(Date.UTC(year, month - 1 + offset, 1));
  return `${shifted.getUTCFullYear()}-${String(shifted.getUTCMonth() + 1).padStart(2, "0")}`;
}

function findLatestInPeriod(
  points: RawPoint[],
  beforeIdx: number,
  key: (point: RawPoint) => string,
  target: string,
): RawPoint | null {
  for (let i = beforeIdx - 1; i >= 0; i -= 1) {
    if (key(points[i]) === target) return points[i];
  }
  return null;
}

function isValidIsoDate(date: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return false;
  const parsed = Date.parse(date);
  return Number.isFinite(parsed) && new Date(parsed).toISOString().slice(0, 10) === date;
}

function dateNum(d: string): number {
  return Date.parse(d);
}

export function round(n: number, digits = 4): number {
  const f = 10 ** digits;
  return Math.round(n * f) / f;
}
