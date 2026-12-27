const display: Intl.DateTimeFormatOptions = {
  month: 'short',
  day: 'numeric',
  year: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
  hour12: true,
};

export function formatLocalTime(utcIso: string, timezone: string): string {
  return new Date(utcIso).toLocaleString('en-US', {
    ...display,
    timeZone: timezone,
  });
}
