type CalendarEventIdentity = {
  releasedAt: string;
  eventName: string;
  country: string;
  metricId: string | null;
  periodDate: string | null;
};

export function calendarEventKey(event: CalendarEventIdentity, index: number): string {
  return JSON.stringify([
    event.releasedAt,
    event.country,
    event.eventName,
    event.metricId,
    event.periodDate,
    index,
  ]);
}
