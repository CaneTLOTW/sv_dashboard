// Read-only presentation scope. Input rows are already newest first.
export const HISTORY_BATCH = 30;
export const HISTORY_SCOPES = ["30", "90", "180", "year", "custom"];

function dayFormatter(timeZone) {
    return new Intl.DateTimeFormat("en-CA", {year:"numeric", month:"2-digit", day:"2-digit", timeZone:timeZone || undefined});
}
function dayKey(value, formatter) {
    if (value === null || value === undefined || value === "") return null;
    const date = new Date(value);
    if (!Number.isFinite(date.getTime())) return null;
    const parts = Object.fromEntries(formatter.formatToParts(date).map(part => [part.type, part.value]));
    return parts.year + "-" + parts.month + "-" + parts.day;
}
export function historyDay(value, timeZone) { return dayKey(value, dayFormatter(timeZone)); }
export function validHistoryRange(from, to) {
    const valid = value => {
        if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
        const date = new Date(value + "T00:00:00Z");
        return Number.isFinite(date.getTime()) && date.toISOString().slice(0,10) === value;
    };
    return valid(from) && valid(to) && from <= to;
}
export function historyScopeRows(rows, scope, timeOf, timeZone, now = new Date()) {
    if (!Array.isArray(rows)) return [];
    if (["30","90","180"].includes(scope?.kind)) return rows.slice(0, Number(scope.kind));
    if (scope?.kind !== "year" && scope?.kind !== "custom") return rows.slice(0,HISTORY_BATCH);
    if (scope.kind === "custom" && !validHistoryRange(scope.from, scope.to)) return [];
    const formatter = dayFormatter(timeZone);
    const today = dayKey(now, formatter);
    const from = scope.kind === "year" ? today.slice(0,4)+"-01-01" : scope.from;
    const to = scope.kind === "year" ? today : scope.to;
    return rows.filter(row => {
        const day = dayKey(timeOf(row), formatter);
        return day !== null && day >= from && day <= to;
    });
}
export function historyVisibleCount(total, previous=0, reset=false) {
    return Math.min(total, reset ? HISTORY_BATCH : Math.max(HISTORY_BATCH,previous));
}
export function nextHistoryCount(total, visible) { return Math.min(total,visible+HISTORY_BATCH); }
export function boundedHistorySelection(rows, limit, selected) {
    const count = Number(limit);
    const recent = Number.isFinite(count) && count > 0 ? rows.slice(0,count) : [...rows];
    if (selected && !recent.some(row=>row.id === selected.id)) recent.push(selected);
    return recent;
}
