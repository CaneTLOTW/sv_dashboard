/* Single Home Assistant Lovelace entry point for the complete SV package. */
// Fallback for sessions where the early frontend module was not loaded yet.
import "./hero-bootstrap.js?v=0.7.3-beta.31";
const REQUIRED_ELEMENTS = [
  ["bubble-card", "Bubble Card"],
  ["button-card", "Button Card"],
  ["map-card", "ha-map-card"],
  ["layout-card", "layout-card"],
];
const DEPENDENCY_GRACE_MS = 10000;

/*
 * Only intentionally user-addable SV cards belong in Home Assistant's normal
 * Add-card picker. The generated dashboard still uses the internal elements
 * below directly, so their customElements registrations stay untouched.
 */
const INTERNAL_CARD_TYPES = new Set([
  "sv-dashboard-trip-history-card",
  "sv-dashboard-monthly-statistics-card",
  "sv-dashboard-range-calculator-card",
  "sv-dashboard-departure-planning-card",
  "sv-dashboard-charge-history-card",
  "sv-dashboard-charge-curve-card",
  "sv-dashboard-charge-curve-browser-card",
  "sv-dashboard-gps-date-card",
  "sv-dashboard-gps-map-card",
  "sv-dashboard-fuel-history-card",
  "sv-dashboard-vehicle-audit-card",
  "sv-dashboard-vehicle-diagnostics-card",
]);

const waitForElement = async ([tag, name]) => {
  if (customElements.get(tag)) return { tag, name, ready: true };
  let timeoutId;
  const timeout = new Promise((resolve) => {
    timeoutId = setTimeout(() => resolve(false), DEPENDENCY_GRACE_MS);
  });
  const defined = customElements.whenDefined(tag).then(() => true);
  const ready = await Promise.race([defined, timeout]);
  clearTimeout(timeoutId);
  return { tag, name, ready };
};

/*
 * Narrow third-party compatibility shim: ha-map-card owns the marker shadow
 * DOM, so dashboard CSS cannot make only our picture marker transparent.
 * This is intentionally the only runtime prototype hook in the package and is
 * scoped by --sv-transparent-picture-marker:1. It never touches the LIVE hero
 * or dashboard Strategy.
 */
const installTransparentMapMarkerCompatibility = () => {
  const tag = "map-card-entity-marker";
  const property = "--sv-transparent-picture-marker";
  const flag = Symbol.for("sv_dashboard.transparent_picture_marker");
  const apply = (host) => {
    if (host?.style?.getPropertyValue(property)?.trim() !== "1") return;
    const marker = host.shadowRoot?.querySelector(".marker.picture");
    if (!marker) return;
    marker.style.setProperty("background", "transparent", "important");
    marker.style.setProperty("background-color", "transparent", "important");
  };

  customElements.whenDefined(tag).then(() => {
    const MarkerClass = customElements.get(tag);
    if (!MarkerClass || MarkerClass.prototype[flag]) return;

    const connected = MarkerClass.prototype.connectedCallback;
    MarkerClass.prototype.connectedCallback = function (...args) {
      const result = connected?.apply(this, args);
      queueMicrotask(() => apply(this));
      return result;
    };

    const updated = MarkerClass.prototype.updated;
    MarkerClass.prototype.updated = function (...args) {
      const result = updated?.apply(this, args);
      apply(this);
      queueMicrotask(() => apply(this));
      return result;
    };

    Object.defineProperty(MarkerClass.prototype, flag, { value: true });
    document.querySelectorAll(tag).forEach(apply);
  });
};

installTransparentMapMarkerCompatibility();

/*
 * Start package modules immediately. Only the dashboard Strategy itself waits
 * for external dashboard-card custom elements. Existing-but-still-loading cards therefore
 * no longer produce a false missing-dependency page during the first reload.
 */
const packageModules = Promise.allSettled([
  import("./trip-history-card.js?v=0.7.3-beta.29"),
  import("./monthly-statistics-card.js?v=0.7.3-beta.29"),
  import("./range-calculator-card.js?v=0.7.3-beta.29"),
  import("./departure-planning-card.js?v=0.7.3-beta.29"),
  import("./charge-history-card.js?v=0.7.3-beta.29"),
  import("./gps-history-card.js?v=0.7.3-beta.29"),
  import("./vehicle-overview-card.js?v=0.7.3-beta.31"),
  import("./dual-energy-overview-card.js?v=0.7.3-beta.31"),
  import("./fuel-history-card.js?v=0.7.3-beta.29"),
  import("./vehicle-audit-card.js?v=0.7.3-beta.29"),
  import("./vehicle-diagnostics-card.js?v=0.7.3-beta.29"),
]);

/*
 * Start the third-party dependency grace period immediately, but never block
 * registration of the Lovelace strategy element on it. Home Assistant has its
 * own bounded wait for the SV Dashboard Strategy element; if both waits are
 * roughly equal, awaiting dependencies here can make HA time out just before
 * the strategy module is finally imported.
 *
 * The Strategy itself awaits this promise inside generateDashboard(), so the
 * existing grace period still prevents a false "missing dependency" page.
 */
window.__svDashboardDependencyReadiness = Promise.all(
  REQUIRED_ELEMENTS.map(waitForElement),
);

// Register the Strategy independently of the card bundle. A rejected or
// stalled card import must not turn into an opaque HA strategy timeout.
const packageNames = [
  "trip-history-card.js", "monthly-statistics-card.js", "range-calculator-card.js", "departure-planning-card.js", "charge-history-card.js", "gps-history-card.js",
  "vehicle-overview-card.js", "dual-energy-overview-card.js", "fuel-history-card.js",
  "vehicle-audit-card.js", "vehicle-diagnostics-card.js",
];
let packageTimer;
const packageResult = packageModules.then((results) => {
  window.customCards = (window.customCards || []).filter(
    (card) => !INTERNAL_CARD_TYPES.has(card?.type),
  );
  return results.flatMap((result, index) => {
    if (result.status === "fulfilled") return [];
    console.error("[SV Dashboard] card module failed:", packageNames[index], result.reason);
    return [packageNames[index]];
  });
});
window.__svDashboardPackageReadiness = Promise.race([
  packageResult,
  new Promise(resolve => {
    packageTimer = setTimeout(() => resolve(["SV Dashboard modules (timeout)"]), DEPENDENCY_GRACE_MS);
  }),
]).finally(() => clearTimeout(packageTimer));

await import("./sv_dashboard.js?v=0.7.3-beta.29");
