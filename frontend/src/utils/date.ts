const DATE_ONLY_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

/**
 * Parse a YYYY-MM-DD string as a local calendar Date without UTC midnight shifting.
 */
export function parseLocalDateOnly(value?: string | null): Date | null {
  if (!value) return null;
  const trimmed = value.trim();
  const match = DATE_ONLY_RE.exec(trimmed);
  if (match) {
    const year = Number(match[1]);
    const month = Number(match[2]) - 1;
    const day = Number(match[3]);
    const dt = new Date(year, month, day);
    if (
      dt.getFullYear() === year &&
      dt.getMonth() === month &&
      dt.getDate() === day
    ) {
      return dt;
    }
    return null;
  }
  const parsed = new Date(trimmed);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

export function formatLocalDateISO(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function getTodayLocalDateISO(): string {
  return formatLocalDateISO(new Date());
}

export function isDateOnlyOverdue(
  dueDate?: string | null,
  status?: string
): boolean {
  if (!dueDate || status === "done") return false;
  const parsed = parseLocalDateOnly(dueDate);
  if (!parsed) return false;
  const dueIso = formatLocalDateISO(parsed);
  return dueIso < getTodayLocalDateISO();
}

export function formatDisplayDate(value?: string | null): string {
  if (!value) return "";
  const dt = parseLocalDateOnly(value);
  if (!dt) return value;
  return dt.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function formatRelativeTime(isoTimestamp?: string | null): string {
  if (!isoTimestamp) return "Just now";
  const parsed = new Date(isoTimestamp);
  if (Number.isNaN(parsed.getTime())) return isoTimestamp;
  const diffSec = Math.floor((Date.now() - parsed.getTime()) / 1000);
  if (diffSec < 60) return "Just now";
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.floor(diffHr / 24);
  if (diffDay < 7) return `${diffDay}d ago`;
  return parsed.toLocaleDateString();
}
