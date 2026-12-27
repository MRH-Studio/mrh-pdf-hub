// datetime-local contains a wall clock reading, without an offset or zone.
const formatters = new Map();
export function wallMinute(instant, zone) {
  if (!instant) return "";
  if (!formatters.has(zone)) {
    formatters.set(zone, new Intl.DateTimeFormat("en-GB", {
      timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    }));
  }
  const parts = Object.fromEntries(formatters.get(zone).formatToParts(new Date(instant)).map(p => [p.type, p.value]));
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
}

export function scheduleInstant(wall, zone, original) {
  if (!wall) return null;
  // Preserve the exact instant (including seconds or a DST fold) on unrelated edits.
  if (original && wallMinute(original, zone) === wall) return original;
  const nominal = Date.parse(wall + ":00Z");
  const candidates = new Set();
  for (const days of [-1, 0, 1]) {
    const probe = nominal + days * 86400000;
    const offset = Date.parse(wallMinute(probe, zone) + ":00Z") - probe;
    const instant = new Date(nominal - offset).toISOString();
    if (wallMinute(instant, zone) === wall) candidates.add(instant);
  }
  if (candidates.size !== 1) throw Error("Choose an unambiguous local time outside the clock change.");
  return [...candidates][0];
}
