import { LitElement, html, css, nothing } from "./vendor-lit.js?v=0.6.0-beta.7";
import { buildChargeCurve, buildChargeSessions, buildLocalChargeSessions, chargeSessionId, findChargeSession, groupPluggedChargeSessions, mergeChargeSessionEvidence, mergeChargeSessions, samePhysicalChargeSession, storedSocHistoryStates, dcComparisonSeries, commonSocWindow, comparisonPowerAtSoc } from "./charge-history-core.js?v=0.7.3-beta.33";
import { rangeChargeText } from "./i18n-range-charge.js?v=0.7.3-beta.33";
import { localeFor, textFor } from "./i18n.js?v=0.7.3-beta.29";

import { HistoryBrowser, historyBrowserStyles } from "./history-browser.js?v=0.7.3-beta.29";
import { boundedHistorySelection } from "./history-scope.js?v=0.7.3-beta.29";

const SELECTION_QUERY_PARAM = "sv_charge";

function storedPowerCurve(samples, fallbackCapacity = null) {
    const fallback = Number(fallbackCapacity);
    const points = [];
    for (const sample of Array.isArray(samples) ? samples : []) {
        const power = Number(sample?.derived_power_kw);
        if (!Number.isFinite(power) || power <= 0 || power > 250) continue;

        const sampleCapacity = Number(sample?.capacity_kwh);
        const capacity = Number.isFinite(sampleCapacity) && sampleCapacity > 0
            ? sampleCapacity
            : Number.isFinite(fallback) && fallback > 0
                ? fallback
                : null;
        // Number(null) is 0: an unavailable residual must never override an
        // observed 63-67% SOC with 0%, collapsing the graph to x=0.
        const rawSocValue = sample?.soc;
        const rawSoc = rawSocValue === null || rawSocValue === undefined || rawSocValue === ""
            ? null : Number(rawSocValue);
        let soc = rawSoc !== null && Number.isFinite(rawSoc) && rawSoc >= 0 && rawSoc <= 100
            ? rawSoc : null;
        const residualValue = sample?.residual_kwh;
        const residual = residualValue === null || residualValue === undefined || residualValue === ""
            ? null : Number(residualValue);
        if (capacity !== null && residual !== null && Number.isFinite(residual) && residual >= 0) {
            const residualSoc = residual / capacity * 100;
            // Residual energy gives sub-percent precision only when it agrees
            // with a real SOC reading. Some vehicles report 0 as a sentinel.
            if (Number.isFinite(residualSoc) && residualSoc >= 0 && residualSoc <= 100
                && (soc === null || Math.abs(residualSoc - soc) <= 5)) {
                soc = residualSoc;
            }
        }
        if (soc === null) continue;
        const timestamp = Date.parse(sample?.power_observed_at || sample?.received_at || sample?.source_time || sample?.time || "");
        points.push({
            timestamp: Number.isFinite(timestamp) ? timestamp : null,
            soc,
            power_kw: power,
        });
    }
    // Power over SOC needs actual horizontal SOC progression; constant
    // readings should use the existing fallback or show "not enough points".
    if (points.length < 2) return [];
    const values = points.map((point) => point.soc);
    return Math.max(...values) - Math.min(...values) >= 0.1 ? points : [];
}

function activeChargeSession(activeCharge, fallbackCapacity = null) {
    if (!activeCharge?.start_time) return null;
    const samples = (Array.isArray(activeCharge.samples) ? activeCharge.samples : [])
        .filter((sample) => sample?.soc !== null && sample?.soc !== undefined);
    const startRaw = activeCharge.soc_start;
    const startSoc = startRaw === null || startRaw === undefined ? null : Number(startRaw);
    const observedStart = samples[0]?.soc === undefined ? null : Number(samples[0].soc);
    const resolvedStartSoc = Number.isFinite(startSoc) ? startSoc : observedStart;
    const lastSoc = samples.length ? Number(samples.at(-1).soc) : resolvedStartSoc;
    const rawCapacity = Number(activeCharge.capacity_kwh);
    const fallback = Number(fallbackCapacity);
    const capacity = Number.isFinite(rawCapacity) && rawCapacity > 0
        ? rawCapacity : Number.isFinite(fallback) && fallback > 0 ? fallback : null;
    const end = new Date().toISOString();
    const durationSeconds = (Date.parse(end) - Date.parse(activeCharge.start_time)) / 1000;
    const energyKwh = Number.isFinite(resolvedStartSoc) && Number.isFinite(lastSoc) && capacity !== null
        ? Math.max(0, (lastSoc - resolvedStartSoc) * capacity / 100)
        : null;
    return {
        id: chargeSessionId(activeCharge.start_time),
        start: activeCharge.start_time,
        end,
        duration_seconds: durationSeconds > 0 ? durationSeconds : null,
        soc_start: Number.isFinite(resolvedStartSoc) ? resolvedStartSoc : null,
        soc_end: Number.isFinite(lastSoc) ? lastSoc : null,
        capacity_kwh: capacity,
        energy_kwh: energyKwh,
        average_power_kw: energyKwh !== null && durationSeconds > 0
            ? energyKwh / (durationSeconds / 3600) : null,
        charge_type: activeCharge.charge_type || "—",
        samples,
        has_charge_curve: samples.length >= 2,
        estimated: true,
        active: true,
    };
}

function deriveServerChargeDisplay(charge, fallbackCapacity = null) {
    const observed = charge.quality === "observed";
    const configuredFallback = Number(fallbackCapacity);
    const capacity = Number(charge.capacity_kwh) > 0
        ? Number(charge.capacity_kwh)
        : Number.isFinite(configuredFallback) && configuredFallback > 0
            ? configuredFallback
            : null;
    return {
        ...charge,
        capacity_kwh: capacity,
        comparison_capacity_kwh: Number(charge.capacity_kwh) > 0 ? Number(charge.capacity_kwh) : null,
        start: observed ? charge.start_time : charge.window_start,
        end: observed ? charge.end_time : null,
        duration_seconds: observed ? charge.charging_duration_seconds : null,
        time_window: !observed,
    };
}

class CodexStellantisChargeHistoryCardV1 extends LitElement {
    static properties = {
        _hass: { state: true },
        _config: { state: true },
        _sessions: { state: true },
        _expandedSessionId: { state: true },
        _loading: { state: true },
        _error: { state: true },
    };

    static styles = [historyBrowserStyles, css`
        .table-wrap {
            max-height: min(360px, 48vh);
            overflow-y: auto;
            overflow-x: hidden;
            -webkit-overflow-scrolling: touch;
            overscroll-behavior-y: contain;
            touch-action: pan-y;
            scrollbar-width: thin;
            scrollbar-color: var(--divider-color) transparent;
        }
        .table-wrap::-webkit-scrollbar { width: 8px; }
        .table-wrap::-webkit-scrollbar-thumb { background: var(--divider-color); border-radius: 999px; }
        .table-wrap::-webkit-scrollbar-track { background: transparent; }
        .charge-table { width: 100%; border-collapse: collapse; font-size: var(--ha-font-size-s); }
        .charge-table th { position: sticky; top: 0; z-index: 1; color: var(--secondary-text-color); background: var(--card-background-color); font-weight: 500; text-align: left; padding: 0 10px 8px 0; white-space: nowrap; }
        .charge-table td { border-top: 1px solid var(--divider-color); padding: 9px 10px 9px 0; white-space: nowrap; }
        .charge-row { cursor: pointer; }
        .charge-row:hover td, .charge-row:focus td { background: color-mix(in srgb, var(--primary-color) 8%, transparent); }
        .charge-row:focus { outline: 2px solid var(--primary-color); outline-offset: -2px; }
        .charge-table th:last-child, .charge-table td:last-child { padding-right: 0; }
        .muted { color: var(--secondary-text-color); }
        .error { color: var(--error-color); }
        .hint { display: block; margin-top: 10px; color: var(--secondary-text-color); font-size: var(--ha-font-size-xs); }
        .type { font-weight: 600; }
        .charge-details td { padding: 0 0 10px; border-top: 0; white-space: normal; }
        .detail { padding: 9px 10px; border-left: 3px solid var(--primary-color); background: color-mix(in srgb, var(--primary-color) 7%, transparent); }
        .detail-grid { display: flex; flex-wrap: wrap; gap: 7px 16px; }
        .segment-timeline { position: relative; height: 12px; margin-top: 10px; background: var(--divider-color); border-radius: 3px; overflow: hidden; }
        .segment-timeline span { position: absolute; height: 100%; background: var(--primary-color); }
        .segment-row { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; margin-top: 6px; }
        .segment-row button { margin: 0; }
        .detail-hint { display: block; margin-top: 8px; color: var(--secondary-text-color); }
        button { margin-top: 9px; padding: 7px 10px; border: 0; border-radius: 8px; color: var(--text-primary-color); background: var(--primary-color); font: inherit; cursor: pointer; }
    `];

    setConfig(config) {
        if (!config.charging_entity || !config.soc_entity) {
            throw new Error("charging_entity and soc_entity must be specified");
        }
        this._config = {
            language: "auto",
            hours_to_show: 2160,
            max_sessions: 50,
            fallback_capacity_kwh: null,
            ...config,
        };
        this._historyBrowser?.close();
        if (this._historyBrowser) this.removeController?.(this._historyBrowser);
        this._historyInput = [];
        this._historyBrowser = config.history_browser ? new HistoryBrowser(this, () => this._setHistorySessions(this._historyInput)) : null;
        if (this._hass) {
            this._lastUpdated = undefined;
            this._loadHistory();
        }
    }

    set hass(hass) {
        this._hass = hass;
        const entities = this._entityIds();
        const updateKey = entities.map((entityId) => hass.states[entityId]?.last_updated ?? "").join("|");
        if (this._config && updateKey && (this._sessions === undefined || updateKey !== this._lastUpdated)) {
            this._lastUpdated = updateKey;
            this._loadHistory();
        }
    }

    _entityIds() {
        if (!this._config) return [];
        return [
            this._config.charging_entity,
            this._config.soc_entity,
            this._config.power_entity,
            this._config.mode_entity,
            this._config.capacity_entity,
            this._config.result_entity,
            this._config.server_entity,
        ].filter(Boolean);
    }

    _statesFor(response, entityIds, entityId) {
        if (!entityId) return [];
        if (Array.isArray(response)) {
            if (!Array.isArray(response[0])) return response;
            return response[entityIds.indexOf(entityId)] ?? [];
        }
        return response?.[entityId] ?? [];
    }

    _setHistorySessions(sessions) {
        this._historyInput = sessions;
        this._sessions = this._historyBrowser
            ? this._historyBrowser.replace(sessions, session => session.start)
            : sessions.slice(0, Number(this._config.max_sessions));
    }

    _onHistoryScroll(event) {
        if (this._historyBrowser?.nearEnd(event)) this._sessions = this._historyBrowser.loadMore();
    }

    async _loadHistory() {
        if (!this._hass || !this._config || this._loading) return;
        this._loading = true;
        this._error = null;
        try {
            const serverState = this._config.server_entity ? this._hass.states[this._config.server_entity] : null;
            const ready = serverState?.attributes?.server_history_ready;
            const archived = serverState?.attributes?.archive_charges;
            const useArchive = Boolean(this._historyBrowser && !ready && Array.isArray(archived) && archived.length);
            const serverCharges = ready ? serverState.attributes.charges : useArchive ? archived : null;
            if (this._historyBrowser) this._historyBrowser.source = ready ? null : useArchive ? "archive" : "recorder";
            if (Array.isArray(serverCharges)) {
                this._setHistorySessions(groupPluggedChargeSessions(
                    serverCharges.map((charge) => deriveServerChargeDisplay(charge, this._config.fallback_capacity_kwh)),
                    (useArchive ? serverState.attributes.archive_plug_connection_windows : serverState.attributes.plug_connection_windows) || [],
                ).reverse());
                return;
            }
            const entityIds = this._entityIds();
            const response = await this._hass.callWS({
                type: "history/history_during_period",
                start_time: new Date(Date.now() - Number(this._config.hours_to_show) * 3600000).toISOString(),
                end_time: new Date().toISOString(),
                entity_ids: entityIds,
                minimal_response: false,
                no_attributes: false,
                significant_changes_only: false,
            });
            const sessions = buildChargeSessions({
                chargingStates: this._statesFor(response, entityIds, this._config.charging_entity),
                socStates: this._statesFor(response, entityIds, this._config.soc_entity),
                powerStates: this._statesFor(response, entityIds, this._config.power_entity),
                modeStates: this._statesFor(response, entityIds, this._config.mode_entity),
                capacityStates: this._statesFor(response, entityIds, this._config.capacity_entity),
                fallbackCapacity: this._config.fallback_capacity_kwh,
            });
            const localSessions = buildLocalChargeSessions(
                this._statesFor(response, entityIds, this._config.result_entity)
            );
            this._setHistorySessions(mergeChargeSessions(sessions, localSessions));
        } catch (error) {
            this._sessions = [];
            this._error = error?.message ?? String(error);
        } finally {
            this._loading = false;
        }
    }

    _formatDate(value) {
        return new Date(value).toLocaleString(this._locale(), { dateStyle: "short", timeStyle: "short" });
    }

    _formatDuration(seconds) {
        if (!Number.isFinite(seconds)) return "—";
        const hours = Math.floor(seconds / 3600);
        const minutes = Math.floor((seconds % 3600) / 60);
        return `${hours}:${String(minutes).padStart(2, "0")} h`;
    }

    _number(value, digits = 2) {
        if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
        return Number(value).toLocaleString(this._locale(), {
            minimumFractionDigits: digits,
            maximumFractionDigits: digits,
        });
    }

    _i18nContext() {
        const explicit = String(this._config?.language || "").trim();
        return explicit ? { language: explicit } : (this._hass || this._config);
    }

    _locale() {
        return localeFor(this._i18nContext());
    }

    _text() {
        return textFor(this._i18nContext(), "chargeHistory");
    }

    _dashboardText() {
        return textFor(this._i18nContext(), "dashboard");
    }

    _selectionKey() {
        return this._config.selection_storage_key || "sv_dashboard_charge_selection";
    }

    _navigationPath() {
        const pathname = window.location.pathname || "";
        const parts = pathname.split("/").filter(Boolean);
        if (parts.length > 1) {
            return `/${parts.slice(0, -1).join("/")}/charging`;
        }
        return this._config.navigation_path;
    }

    _openSession(session) {
        const selectionKey = this._selectionKey();
        try {
            sessionStorage.setItem(selectionKey, session.id);
        } catch (_error) {
            // Navigation remains useful even when browser storage is blocked.
        }
        window.dispatchEvent(new CustomEvent("sv-dashboard-charge-selection-changed", {
            detail: { selection_key: selectionKey, session_id: session.id },
        }));
        const path = this._navigationPath();
        if (path) {
            const target = new URL(path, window.location.origin);
            target.searchParams.set(SELECTION_QUERY_PARAM, session.id);
            window.history.pushState(null, "", `${target.pathname}${target.search}${target.hash}`);
            window.dispatchEvent(new CustomEvent("location-changed", {
                detail: { replace: false },
            }));
        }
    }

    _toggleSession(session) {
        this._expandedSessionId = this._expandedSessionId === session.id ? undefined : session.id;
    }

    _detail(session) {
        const observed = session.quality === "observed";
        const text = this._text();
        const dashboardText = this._dashboardText();
        const mileage = session.start_mileage_km ?? session.parking_mileage_km;
        return html`<div class="detail">
            <div class="detail-grid">
                <span><strong>SOC:</strong> ${this._number(session.soc_start, 0)} → ${this._number(session.soc_end, 0)} %</span>
                <span><strong>${text.batteryEnergy}:</strong> ${this._number(session.energy_kwh)} kWh</span>
                ${mileage !== null && mileage !== undefined ? html`<span><strong>${dashboardText.mileage}:</strong> ${this._number(mileage, 1)} km</span>` : nothing}
                ${observed ? html`
                    <span><strong>${text.chargeStartDetail}:</strong> ${this._formatDate(session.start_time)}</span>
                    <span><strong>${text.chargeEndDetail}:</strong> ${this._formatDate(session.end_time)}</span>
                    <span><strong>${text.chargeDurationDetail}:</strong> ${this._formatDuration(session.charging_duration_seconds)}</span>
                    <span><strong>${text.averagePowerDetail}:</strong> ${this._number(session.average_power_kw)} kW</span>
                ` : html`
                    <span><strong>${text.standstill}:</strong> ${this._formatDuration(session.standstill_duration_seconds)}</span>
                `}
            </div>
            ${session.segments ? html`
                <div class="detail-grid">
                    <span><strong>${text.sessionSegments}:</strong> ${session.segments.length}</span>
                    <span><strong>${text.sessionPauses}:</strong> ${this._formatDuration(session.pause_seconds)}</span>
                    <span><strong>${text.sessionElapsed}:</strong> ${this._formatDuration(session.elapsed_seconds)}</span>
                    <span><strong>${text.sessionPlugTime}:</strong> ${this._formatDuration(session.plug_duration_seconds)}</span>
                </div>
                <div class="segment-timeline" aria-label=${text.sessionSegments}>${session.segments.map(part => html`
                    <span style=${"left:" + ((Date.parse(part.start)-Date.parse(session.start))/1000/session.elapsed_seconds*100) + "%;width:" + ((Date.parse(part.end)-Date.parse(part.start))/1000/session.elapsed_seconds*100) + "%"}></span>
                `)}</div>
                ${session.segments.map(part => html`<div class="segment-row"><span>${this._formatDate(part.start)}</span><span>${this._formatDuration(part.duration_seconds)}</span><span>${this._number(part.energy_kwh)} kWh</span>
                    ${part.has_charge_curve ? html`<button @click=${event => { event.stopPropagation(); this._openSession(part); }}>${text.showCurve}</button>` : nothing}
                </div>`)}
            ` : nothing}
            ${observed && session.has_charge_curve ? html`<button @click=${(event) => { event.stopPropagation(); this._openSession(session); }}>${text.showCurve}</button>` : nothing}
            ${!observed ? html`<span class="detail-hint">${text.reconstructedHint}</span>` : nothing}
        </div>`;
    }

    render() {
        if (!this._config) return nothing;
        const text = this._text();
        const sessions = this._sessions ?? [];
        return html`
            <ha-card .header=${this._historyBrowser ? "" : (this._config.title || text.title)}>
                ${this._historyBrowser ? this._historyBrowser.header(this._config.title || text.title) : nothing}
                <div class="card-content">
                    ${this._historyBrowser ? this._historyBrowser.note() : nothing}
                    ${this._loading && sessions.length === 0 ? html`<span class="muted">${text.loading}</span>` : nothing}
                    ${this._error ? html`<span class="error">${text.error} ${this._error}</span>` : nothing}
                    ${!this._loading && !this._error && sessions.length === 0
                        ? html`<span class="muted">${text.empty}</span>`
                        : nothing}
                    ${sessions.length ? html`
                        <div class="table-wrap" tabindex="0" @scroll=${event => this._onHistoryScroll(event)}>
                            <table class="charge-table">
                                <thead><tr><th>${text.start}</th><th>${text.duration}</th><th>${text.energy}</th><th>${text.average}</th><th>${text.maximum}</th><th>${text.type}</th></tr></thead>
                                <tbody>${sessions.map((session) => {
                                    const expanded = this._expandedSessionId === session.id;
                                    return html`<tr class="charge-row" tabindex="0" role="button" aria-expanded=${expanded}
                                    @click=${() => this._toggleSession(session)}
                                    @keydown=${(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); this._toggleSession(session); } }}>
                                    <td>${session.segments ? html`<span aria-hidden="true">▸ </span>` : nothing}${this._formatDate(session.start)}</td>
                                    <td>${this._formatDuration(session.duration_seconds)}</td>
                                    <td>${this._number(session.energy_kwh)}</td>
                                    <td>${this._number(session.average_power_kw)}</td>
                                    <td>${this._number(session.maximum_power_kw)}</td>
                                    <td class="type">${session.charge_type}</td>
                                </tr>${expanded ? html`<tr class="charge-details"><td colspan="6">${this._detail(session)}</td></tr>` : nothing}`;
                                })}</tbody>
                            </table>
                            ${this._historyBrowser ? this._historyBrowser.footer() : nothing}
                        </div>
                        <span class="hint">${text.hint}</span>
                    ` : nothing}
                </div>
            </ha-card>
        `;
    }
}

customElements.define("sv-dashboard-charge-history-card", CodexStellantisChargeHistoryCardV1);

class CodexStellantisChargeCurveCardV1 extends LitElement {
    static properties = {
        _hass: { state: true },
        _config: { state: true },
        _curve: { state: true },
        _loading: { state: true },
        _error: { state: true },
    };

    static styles = css`
        .header { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; }
        .title { font-size: var(--ha-font-size-l); font-weight: 500; }
        .status { color: var(--secondary-text-color); font-size: var(--ha-font-size-s); white-space: nowrap; }
        .status.live { color: var(--success-color); }
        .metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin: 14px 0 4px; }
        .metric { min-width: 0; padding: 8px; border-radius: 10px; background: var(--secondary-background-color); }
        .metric-label { color: var(--secondary-text-color); font-size: var(--ha-font-size-xs); }
        .metric-value { margin-top: 3px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .chart { width: 100%; height: 235px; overflow: visible; margin-top: 8px; }
        .grid { stroke: var(--divider-color); stroke-width: 1; }
        .axis { fill: var(--secondary-text-color); font-size: 11px; }
        .curve { fill: none; stroke-width: 3; stroke-linejoin: round; stroke-linecap: round; }
        .point { stroke: var(--card-background-color); stroke-width: 1.5; }
        .muted { color: var(--secondary-text-color); }
        .error { color: var(--error-color); }
        .hint { display: block; margin-top: 8px; color: var(--secondary-text-color); font-size: var(--ha-font-size-xs); }
        @media (max-width: 500px) { .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
    `;

    setConfig(config) {
        const required = ["visible_entity", "active_entity", "start_entity", "result_entity", "soc_entity"];
        for (const key of required) {
            if (!config[key]) throw new Error(`${key} must be specified`);
        }
        this._config = {
            fallback_capacity_kwh: null,
            ...config,
        };
        if (this._hass) {
            this._lastUpdated = undefined;
            this._loadCurve();
        }
    }

    set hass(hass) {
        this._hass = hass;
        if (!this._config) return;
        const updateKey = this._entityIds()
            .map((entityId) => hass.states[entityId]?.last_updated ?? "")
            .join("|");
        if (updateKey !== this._lastUpdated) {
            this._lastUpdated = updateKey;
            this._loadCurve();
        }
    }

    _entityIds() {
        return [
            this._config?.visible_entity,
            this._config?.active_entity,
            this._config?.start_entity,
            this._config?.result_entity,
            this._config?.soc_entity,
            this._config?.mode_entity,
            this._config?.capacity_entity,
        ].filter(Boolean);
    }

    _timestamp(value) {
        const result = Date.parse(value);
        return Number.isFinite(result) ? result : null;
    }

    _session() {
        const active = this._hass.states[this._config.active_entity]?.state === "on";
        const visible = this._hass.states[this._config.visible_entity]?.state === "on";
        const result = this._hass.states[this._config.result_entity];
        const startValue = active
            ? this._hass.states[this._config.start_entity]?.state
            : result?.attributes?.start_time;
        const endValue = active ? new Date().toISOString() : result?.attributes?.end_time;
        const start = this._timestamp(startValue);
        const end = this._timestamp(endValue);
        if (!visible || !Number.isFinite(start) || !Number.isFinite(end) || end <= start) return null;

        const resultCapacity = Number(result?.attributes?.capacity_kwh);
        const measuredCapacity = Number(this._hass.states[this._config.capacity_entity]?.state);
        const configuredFallback = Number(this._config.fallback_capacity_kwh);
        const capacity = Number.isFinite(resultCapacity) && resultCapacity > 0 && !active
            ? resultCapacity
            : Number.isFinite(measuredCapacity) && measuredCapacity > 0
                ? measuredCapacity
                : Number.isFinite(configuredFallback) && configuredFallback > 0
                    ? configuredFallback
                    : null;
        const type = active
            ? this._hass.states[this._config.mode_entity]?.state
            : result?.attributes?.charge_type;
        return { active, start, end, capacity, type };
    }

    _statesFor(response, entityIds, entityId) {
        if (!entityId) return [];
        if (Array.isArray(response)) {
            if (!Array.isArray(response[0])) return response;
            return response[entityIds.indexOf(entityId)] ?? [];
        }
        return response?.[entityId] ?? [];
    }

    async _loadCurve() {
        if (!this._hass || !this._config || this._loading) return;
        this._loading = true;
        this._error = null;
        try {
            const session = this._session();
            if (!session) {
                this._curve = null;
                return;
            }
            const entityIds = [this._config.soc_entity, this._config.mode_entity].filter(Boolean);
            const response = await this._hass.callWS({
                type: "history/history_during_period",
                start_time: new Date(session.start - 5 * 60000).toISOString(),
                end_time: new Date(session.end + 1000).toISOString(),
                entity_ids: entityIds,
                minimal_response: false,
                no_attributes: true,
                significant_changes_only: false,
            });
            const curve = buildChargeCurve({
                socStates: this._statesFor(response, entityIds, this._config.soc_entity),
                modeStates: this._statesFor(response, entityIds, this._config.mode_entity),
                start: session.start,
                end: session.end,
                capacityKwh: session.capacity,
            });
            this._curve = { ...curve, ...session };
        } catch (error) {
            this._curve = null;
            this._error = error?.message ?? String(error);
        } finally {
            this._loading = false;
        }
    }

    _number(value, digits = 1) {
        return Number.isFinite(Number(value))
            ? Number(value).toLocaleString(localeFor(this._config), { minimumFractionDigits: digits, maximumFractionDigits: digits })
            : "—";
    }

    _duration(seconds) {
        const total = Math.max(0, Math.round(seconds));
        return `${Math.floor(total / 3600)}:${String(Math.floor((total % 3600) / 60)).padStart(2, "0")} h`;
    }

    _type(value) {
        const normalized = String(value ?? "").trim().toUpperCase();
        if (["AC", "SLOW", "NORMAL", "STANDARD"].includes(normalized)) return "AC";
        if (["DC", "FAST", "QUICK", "RAPID"].includes(normalized)) return "DC";
        return "—";
    }

    _chart(points, type) {
        const text = textFor(this._config, "chargeHistory");
        if (points.length < 2) return html`<p class="muted">${text.notEnoughPoints}</p>`;
        const width = 720;
        const height = 235;
        const left = 48;
        const right = 16;
        const top = 18;
        const bottom = 34;
        const socValues = points.map((point) => point.soc);
        const powerValues = points.map((point) => point.power_kw);
        const minSoc = Math.max(0, Math.floor(Math.min(...socValues) / 5) * 5 - 2);
        const maxSoc = Math.min(100, Math.ceil(Math.max(...socValues) / 5) * 5 + 2);
        const spanSoc = Math.max(5, maxSoc - minSoc);
        const maxPower = Math.max(1, ...powerValues);
        const yMax = Math.ceil(maxPower / 5) * 5 || 5;
        const x = (value) => left + ((value - minSoc) / spanSoc) * (width - left - right);
        const y = (value) => top + (1 - value / yMax) * (height - top - bottom);
        const path = points.map((point, index) => `${index === 0 ? "M" : "L"}${x(point.soc).toFixed(1)},${y(point.power_kw).toFixed(1)}`).join(" ");
        const color = type === "DC" ? "var(--success-color)" : "var(--primary-color)";
        const mid = yMax / 2;
        return html`
            <svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="${text.powerOverSoc}">
                <line class="grid" x1="${left}" y1="${y(0)}" x2="${width - right}" y2="${y(0)}"></line>
                <line class="grid" x1="${left}" y1="${y(mid)}" x2="${width - right}" y2="${y(mid)}"></line>
                <line class="grid" x1="${left}" y1="${y(yMax)}" x2="${width - right}" y2="${y(yMax)}"></line>
                <text class="axis" x="4" y="${y(yMax) + 4}">${this._number(yMax, 0)} kW</text>
                <text class="axis" x="4" y="${y(mid) + 4}">${this._number(mid, 0)} kW</text>
                <text class="axis" x="24" y="${y(0) + 4}">0</text>
                <path class="curve" style="stroke:${color}" d="${path}"></path>
                ${points.map((point) => html`<circle class="point" style="fill:${color}" cx="${x(point.soc)}" cy="${y(point.power_kw)}" r="3"></circle>`)}
                <text class="axis" x="${left}" y="${height - 10}">${this._number(minSoc, 0)} %</text>
                <text class="axis" text-anchor="end" x="${width - right}" y="${height - 10}">${this._number(maxSoc, 0)} % SOC</text>
            </svg>`;
    }

    render() {
        if (!this._config) return nothing;
        const curve = this._curve;
        if (!curve && !this._loading && !this._error) return nothing;
        const type = this._type(curve?.type) !== "—" ? this._type(curve?.type) : this._type(curve?.charge_type);
        const startSoc = curve?.start_soc;
        const endSoc = curve?.end_soc;
        const durationSeconds = curve ? (curve.end - curve.start) / 1000 : 0;
        const energy = Number.isFinite(Number(startSoc)) && Number.isFinite(Number(endSoc))
            && Number.isFinite(Number(curve?.capacity)) && Number(curve.capacity) > 0
            ? Math.max(0, (endSoc - startSoc) * curve.capacity / 100)
            : null;
        const average = energy !== null && durationSeconds > 0 ? energy / (durationSeconds / 3600) : null;
        const text = textFor(this._config, "chargeHistory");
        return html`
            <ha-card>
                <div class="card-content">
                    <div class="header">
                        <span class="title">${this._config.title || text.curve} · ${type}</span>
                        <span class="status ${curve?.active ? "live" : ""}">${curve?.active ? text.active : text.latest}</span>
                    </div>
                    ${this._loading && !curve ? html`<p class="muted">${text.curveLoading}</p>` : nothing}
                    ${this._error ? html`<p class="error">${text.curveError} ${this._error}</p>` : nothing}
                    ${curve ? html`
                        <div class="metrics">
                            <div class="metric"><div class="metric-label">SOC</div><div class="metric-value">${this._number(startSoc, 0)} → ${this._number(endSoc, 0)} %</div></div>
                            <div class="metric"><div class="metric-label">${text.duration}</div><div class="metric-value">${this._duration(durationSeconds)}</div></div>
                            <div class="metric"><div class="metric-label">${text.energy}</div><div class="metric-value">${this._number(energy, 2)} kWh</div></div>
                            <div class="metric"><div class="metric-label">${text.power}</div><div class="metric-value">${this._number(average, 1)} kW</div></div>
                        </div>
                        ${this._chart(curve.points, type)}
                        <span class="hint">${text.curveHint}</span>
                    ` : nothing}
                </div>
            </ha-card>`;
    }
}

customElements.define("sv-dashboard-charge-curve-card", CodexStellantisChargeCurveCardV1);

// Only an explicitly present Celsius ambient observation is shown; never
// substitute battery temperature or current weather.
function numericAmbient(session) {
    const raw=session?.ambient_temperature_c;
    if(raw===null||raw===undefined||raw===""||typeof raw==="boolean")return null;
    const value=Number(raw);
    return Number.isFinite(value)&&value>=-70&&value<=70?value:null;
}

class CodexStellantisChargeCurveBrowserCardV1 extends LitElement {
    static properties = {
        _hass: { state: true },
        _config: { state: true },
        _sessions: { state: true },
        _history: { state: true },
        _selectedId: { state: true },
        _comparisonMode: { state: true },
        _comparisonIds: { state: true },
        _comparisonSoc: { state: true },
        _selectionMissing: { state: true },
        _loading: { state: true },
        _error: { state: true },
    };

    static styles = css`
        .header { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
        .title { font-size: var(--ha-font-size-l); font-weight: 500; }
        .muted { color: var(--secondary-text-color); }
        .error { color: var(--error-color); }
        select { width: 100%; margin: 12px 0 8px; padding: 9px 10px; color: var(--primary-text-color); background: var(--secondary-background-color); border: 1px solid var(--divider-color); border-radius: 10px; font: inherit; }
        .metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin: 8px 0 4px; }
        .metric { min-width: 0; padding: 8px; border-radius: 10px; background: var(--secondary-background-color); }
        .metric-label { color: var(--secondary-text-color); font-size: var(--ha-font-size-xs); }
        .metric-value { margin-top: 3px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .chart { width: 100%; height: 235px; overflow: visible; margin-top: 8px; }
        .grid { stroke: var(--divider-color); stroke-width: 1; }
        .axis { fill: var(--secondary-text-color); font-size: 11px; }
        .curve { fill: none; stroke-width: 3; stroke-linejoin: round; stroke-linecap: round; }
        .point { stroke: var(--card-background-color); stroke-width: 1.5; }
        .hint { display: block; margin-top: 8px; color: var(--secondary-text-color); font-size: var(--ha-font-size-xs); }
        .comparison-toggle{margin:10px 0;padding:8px 12px;border:1px solid var(--divider-color);border-radius:8px;background:var(--secondary-background-color);color:var(--primary-text-color);font:inherit;cursor:pointer}
        .comparison-toggle[aria-pressed=true]{border-color:var(--primary-color)}
        .comparison-options{border:0;padding:0;margin:8px 0;max-height:180px;overflow:auto;min-width:0}
        .comparison-options label{display:flex;align-items:center;gap:7px;padding:4px 0;min-width:0;overflow-wrap:anywhere;font-size:12px}
        .comparison-options input{accent-color:var(--primary-color)}
        .comparison-legend{display:grid;gap:8px}.comparison-row{border:1px solid var(--divider-color);border-radius:8px;padding:8px;min-width:0;font-size:12px;overflow-wrap:anywhere}
        .comparison-line{display:flex;gap:7px;align-items:center}.comparison-key{width:24px;flex-shrink:0;height:8px}
        .comparison-cursor{width:100%;accent-color:var(--primary-color);min-height:28px}.comparison-chart{touch-action:pan-y}.comparison-chart .cursor{stroke:var(--primary-text-color);stroke-dasharray:3 3;stroke-width:1}
        @media (max-width: 500px) { .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
    `;

    connectedCallback() {
        super.connectedCallback();
        this._selectionChanged = (event) => {
            const selectionKey = event.detail?.selection_key;
            if (selectionKey && selectionKey !== this._selectionKey()) return;
            this._comparisonMode = false;
            this._applyStoredSelection();
        };
        window.addEventListener("sv-dashboard-charge-selection-changed", this._selectionChanged);
    }

    disconnectedCallback() {
        window.removeEventListener("sv-dashboard-charge-selection-changed", this._selectionChanged);
        super.disconnectedCallback();
    }

    setConfig(config) {
        if (!config.charging_entity || !config.soc_entity) {
            throw new Error("charging_entity and soc_entity must be specified");
        }
        if (this._config?.charging_entity !== config.charging_entity) {
            this._comparisonMode = false;
            this._comparisonIds = undefined;
            this._comparisonStyles = new Map();
            this._comparisonCache = undefined;
        }
        this._config = {
            hours_to_show: 2160,
            max_sessions: 50,
            fallback_capacity_kwh: null,
            ...config,
        };
        if (this._hass) this._loadHistory();
    }

    set hass(hass) {
        this._hass = hass;
        if (!this._config) return;
        const updateKey = this._entityIds().map((entityId) => hass.states[entityId]?.last_updated ?? "").join("|");
        if (updateKey !== this._lastUpdated) {
            this._lastUpdated = updateKey;
            const active = this._config.server_entity
                ? hass.states[this._config.server_entity]?.attributes?.active_charge
                : null;
            if (active?.start_time && Array.isArray(this._sessions)) {
                // An active charge already publishes a bounded SOC timeline on
                // the history sensor. Refresh it immediately, without re-reading
                // 90 days of Recorder for each received percentage.
                this._upsertLiveCharge(active);
            } else {
                this._loadHistory();
            }
        }
    }

    _upsertLiveCharge(active) {
        const session = activeChargeSession(active, this._config?.fallback_capacity_kwh);
        if (!session) return;
        const others = (this._sessions || []).filter((row) => row.id !== session.id);
        const all = [session, ...others];
        this._sessions = boundedHistorySelection(all, this._config.max_sessions, findChargeSession(all, this._requestedSelection() || this._selectedId));
        this._applyStoredSelection();
    }

    _entityIds() {
        return [this._config?.charging_entity, this._config?.soc_entity, this._config?.power_entity,
            this._config?.mode_entity, this._config?.capacity_entity, this._config?.result_entity,
            this._config?.server_entity].filter(Boolean);
    }

    _selectionKey() {
        return this._config.selection_storage_key || "sv_dashboard_charge_selection";
    }

    _requestedSelection() {
        const urlSelection = new URLSearchParams(window.location.search).get(SELECTION_QUERY_PARAM);
        if (urlSelection) return urlSelection;
        // A stale sessionStorage value must not pin the browser to an older
        // curve. Explicit navigation from the history card carries the
        // selection in the URL; without that hand-off the newest session is
        // the default.
        return null;
    }

    _applyStoredSelection() {
        if (!this._sessions?.length) return;
        const requested = this._requestedSelection();
        const requestedSession = findChargeSession(this._sessions, requested);
        this._selectionMissing = Boolean(requested && !requestedSession);
        if (requested) {
            this._selectedId = requestedSession?.id ?? null;
            return;
        }
        if (!this._sessions.some((session) => session.id === this._selectedId)) {
            this._selectedId = this._sessions[0]?.id;
        }
    }

    _statesFor(response, entityIds, entityId) {
        if (!entityId) return [];
        if (Array.isArray(response)) {
            if (!Array.isArray(response[0])) return response;
            return response[entityIds.indexOf(entityId)] ?? [];
        }
        return response?.[entityId] ?? [];
    }

    async _loadHistory() {
        if (!this._hass || !this._config) return;
        if (this._loading) {
            // The setter has already seen this entity update. Queue one
            // follow-up instead of permanently losing it during a WS read.
            this._refreshPending = true;
            return;
        }
        this._loading = true;
        this._error = null;
        try {
            // Resolve an archived historical curve even after Recorder purge.
            const archivedState = this._config.server_entity ? this._hass.states[this._config.server_entity] : null;
            const archivedRows = archivedState?.attributes?.server_history_ready
                ? archivedState.attributes.charges : archivedState?.attributes?.archive_charges;
            const archivedSessions = (Array.isArray(archivedRows) ? archivedRows : [])
                .filter(row => row.quality === "observed" && row.start_time && row.end_time)
                .map(row => deriveServerChargeDisplay(row, this._config.fallback_capacity_kwh))
                .sort((a, b) => Date.parse(b.start) - Date.parse(a.start));
            const deepLink = findChargeSession(archivedSessions, this._requestedSelection());
            if (deepLink && Array.isArray(deepLink.samples) && deepLink.samples.length >= 2 && !this._config.include_active) {
                this._history = { soc: [], modes: [] };
                this._sessions = boundedHistorySelection(archivedSessions, this._config.max_sessions, deepLink);
                this._applyStoredSelection();
                return;
            }
            const entityIds = this._entityIds();
            const response = await this._hass.callWS({
                type: "history/history_during_period",
                start_time: new Date(Date.now() - Number(this._config.hours_to_show) * 3600000).toISOString(),
                end_time: new Date().toISOString(),
                entity_ids: entityIds,
                minimal_response: false,
                no_attributes: false,
                significant_changes_only: false,
            });
            const history = {
                soc: this._statesFor(response, entityIds, this._config.soc_entity),
                modes: this._statesFor(response, entityIds, this._config.mode_entity),
            };
            const sessions = buildChargeSessions({
                chargingStates: this._statesFor(response, entityIds, this._config.charging_entity),
                socStates: history.soc,
                powerStates: this._statesFor(response, entityIds, this._config.power_entity),
                modeStates: history.modes,
                capacityStates: this._statesFor(response, entityIds, this._config.capacity_entity),
                fallbackCapacity: this._config.fallback_capacity_kwh,
                includeActive: Boolean(this._config.include_active),
            });
            const localSessions = buildLocalChargeSessions(
                this._statesFor(response, entityIds, this._config.result_entity)
            );
            const mergedSessions = mergeChargeSessions(sessions, localSessions);
            // Completed observed sessions are retained in the canonical Store
            // with their raw samples. Add them to the browser as a fallback
            // after Recorder retention has expired. Reconstructed server
            // parking windows deliberately never appear here: they have no
            // real charging timeline and therefore no curve.
            const serverState = this._config.server_entity ? this._hass.states[this._config.server_entity] : null;
            const serverCharges = serverState?.attributes?.server_history_ready
                ? serverState.attributes.charges
                : serverState?.attributes?.archive_charges || [];
            for (const rawCharge of Array.isArray(serverCharges) ? serverCharges : []) {
                if (rawCharge?.quality !== "observed") continue;
                const serverSession = deriveServerChargeDisplay(rawCharge, this._config.fallback_capacity_kwh);
                if (!serverSession.start || !serverSession.end) continue;
                const index = mergedSessions.findIndex((session) =>
                    session.id === serverSession.id
                    || samePhysicalChargeSession(session, serverSession, 5 * 60000)
                );
                if (index >= 0) {
                    const existing = mergedSessions[index];
                    mergedSessions[index] = {
                        ...mergeChargeSessionEvidence(serverSession, existing),
                        id: serverSession.id || existing.id,
                    };
                } else {
                    mergedSessions.push(serverSession);
                }
            }
            const activeSession = activeChargeSession(
                serverState?.attributes?.active_charge,
                this._config.fallback_capacity_kwh,
            );
            if (activeSession) {
                const index = mergedSessions.findIndex((row) => row.id === activeSession.id);
                if (index >= 0) mergedSessions[index] = activeSession;
                else mergedSessions.push(activeSession);
            }
            mergedSessions.sort((left, right) => Date.parse(right.start) - Date.parse(left.start));
            this._history = history;
            const requested = findChargeSession(mergedSessions, this._requestedSelection() || this._selectedId);
            this._sessions = boundedHistorySelection(mergedSessions, this._config.max_sessions, requested);
            this._applyStoredSelection();
        } catch (error) {
            this._sessions = [];
            this._history = null;
            this._error = error?.message ?? String(error);
        } finally {
            this._loading = false;
            if (this._refreshPending) {
                this._refreshPending = false;
                void this._loadHistory();
            }
        }
    }

    _selectSession(event) {
        this._selectedId = event.target.value;
        this._selectionMissing = false;
        try {
            sessionStorage.setItem(this._selectionKey(), this._selectedId);
        } catch (_error) {
            // Private browsing/storage restrictions must not break selection.
        }
        const target = new URL(window.location.href);
        if (target.searchParams.has(SELECTION_QUERY_PARAM)) {
            target.searchParams.delete(SELECTION_QUERY_PARAM);
            window.history.replaceState(null, "", `${target.pathname}${target.search}${target.hash}`);
        }
    }

    _number(value, digits = 1) {
        return Number.isFinite(Number(value))
            ? Number(value).toLocaleString(localeFor(this._config), { minimumFractionDigits: digits, maximumFractionDigits: digits })
            : "—";
    }

    _duration(seconds) {
        if (!Number.isFinite(Number(seconds))) return "—";
        const total = Math.max(0, Math.round(Number(seconds) || 0));
        return `${Math.floor(total / 3600)}:${String(Math.floor((total % 3600) / 60)).padStart(2, "0")} h`;
    }

    _formatSession(session) {
        const date = new Date(session.start).toLocaleString(localeFor(this._config), { dateStyle: "short", timeStyle: "short" });
        return `${date} · ${session.charge_type} · ${this._number(session.soc_start, 0)} → ${this._number(session.soc_end, 0)} %`;
    }

    _chart(points, type) {
        const text = textFor(this._config, "chargeHistory");
        if (points.length < 2) return html`<p class="muted">${text.notEnoughPoints}</p>`;
        const width = 720;
        const height = 235;
        const left = 48;
        const right = 16;
        const top = 18;
        const bottom = 34;
        const socValues = points.map((point) => point.soc);
        const powerValues = points.map((point) => point.power_kw);
        const minSoc = Math.max(0, Math.floor(Math.min(...socValues) / 5) * 5 - 2);
        const maxSoc = Math.min(100, Math.ceil(Math.max(...socValues) / 5) * 5 + 2);
        const spanSoc = Math.max(5, maxSoc - minSoc);
        const yMax = Math.ceil(Math.max(1, ...powerValues) / 5) * 5 || 5;
        const x = (value) => left + ((value - minSoc) / spanSoc) * (width - left - right);
        const y = (value) => top + (1 - value / yMax) * (height - top - bottom);
        const path = points.map((point, index) => `${index === 0 ? "M" : "L"}${x(point.soc).toFixed(1)},${y(point.power_kw).toFixed(1)}`).join(" ");
        const color = type === "DC" ? "var(--success-color)" : "var(--primary-color)";
        return html`<svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="${text.powerOverSoc}">
            <line class="grid" x1="${left}" y1="${y(0)}" x2="${width - right}" y2="${y(0)}"></line>
            <line class="grid" x1="${left}" y1="${y(yMax / 2)}" x2="${width - right}" y2="${y(yMax / 2)}"></line>
            <line class="grid" x1="${left}" y1="${y(yMax)}" x2="${width - right}" y2="${y(yMax)}"></line>
            <text class="axis" x="4" y="${y(yMax) + 4}">${this._number(yMax, 0)} kW</text>
            <text class="axis" x="4" y="${y(yMax / 2) + 4}">${this._number(yMax / 2, 0)} kW</text>
            <text class="axis" x="24" y="${y(0) + 4}">0</text>
            <path class="curve" style="stroke:${color}" d="${path}"></path>
            ${points.map((point) => html`<circle class="point" style="fill:${color}" cx="${x(point.soc)}" cy="${y(point.power_kw)}" r="3"></circle>`)}
            <text class="axis" x="${left}" y="${height - 10}">${this._number(minSoc, 0)} %</text>
            <text class="axis" text-anchor="end" x="${width - right}" y="${height - 10}">${this._number(maxSoc, 0)} % SOC</text>
        </svg>`;
    }

    _comparisonChoices(sessions) {
        if (this._config.include_active || this._config.compare_dc === false) return [];
        if (this._comparisonCache?.sessions === sessions && this._comparisonCache?.history === this._history)
            return this._comparisonCache.choices;
        const choices = sessions.map(session=>dcComparisonSeries(session,this._history?.soc??[])).filter(Boolean);
        this._comparisonStyles ??= new Map();
        const colors=["#0072b2","#d55e00","#009e73","#a24bc8","#b47700","#6378d0"];
        const dashes=["","8 4","2 4","9 3 2 3","12 3 2 3","6 3 2 3 2 3","3 2 7 2","12 5","5 5"];
        for (const choice of choices) {
            if (!this._comparisonStyles.has(choice.session.id)) {
                const index=this._comparisonStyles.size;
                this._comparisonStyles.set(choice.session.id,{color:colors[index%colors.length],dash:dashes[Math.floor(index/colors.length)%dashes.length]});
            }
            choice.style=this._comparisonStyles.get(choice.session.id);
        }
        this._comparisonCache={sessions,history:this._history,choices};
        return choices;
    }

    _toggleComparison(id,checked,selected) {
        const next=checked?[...selected,id]:selected.filter(value=>value!==id);
        this._comparisonIds=[...new Set(next)].slice(0,3);
    }

    _comparisonPointer(event) {
        const svg=event.currentTarget;
        const transform=svg.getScreenCTM?.();
        if (!transform || !svg.createSVGPoint) return;
        const point=svg.createSVGPoint();point.x=event.clientX;point.y=event.clientY;
        const local=point.matrixTransform(transform.inverse());
        this._comparisonSoc=Math.max(0,Math.min(100,Math.round((local.x-48)/656*100)));
    }

    _comparisonChart(series, selected, u, text) {
        const chosen=series.filter(row=>selected.includes(row.session.id));
        if (chosen.length<2) return html`<p class="muted">${u.comparisonLimit}</p>`;
        const width=720,height=235,left=48,right=16,top=18,bottom=34;
        const yMax=Math.max(5,Math.ceil(Math.max(...chosen.flatMap(row=>row.points.map(point=>point.power_kw)))/5)*5);
        const x=soc=>left+soc/100*(width-left-right), y=power=>top+(1-power/yMax)*(height-top-bottom);
        const common=commonSocWindow(chosen);
        const soc=this._comparisonSoc??Math.round(common?(common.from+common.to)/2:50);
        const fmt=(value,digits=1)=>value===null||value===undefined?"—":this._number(value,digits);
        const ambientLabel=textFor(this._config,"dashboard").monthlyAmbient;
        return html`
          <svg class="chart comparison-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="${text.powerOverSoc}" @pointermove=${this._comparisonPointer} @pointerdown=${this._comparisonPointer}>
            ${[0,yMax/2,yMax].map(value=>html`<line class="grid" x1="${left}" y1="${y(value)}" x2="${width-right}" y2="${y(value)}"></line><text class="axis" x="4" y="${y(value)+4}">${fmt(value,0)} kW</text>`)}
            ${[0,25,50,75,100].map(value=>html`<text class="axis" text-anchor="${value===0?"start":value===100?"end":"middle"}" x="${x(value)}" y="${height-10}">${value} %</text>`)}
            ${chosen.map(row=>html`<path class="curve" style="stroke:${row.style.color};stroke-dasharray:${row.style.dash||"none"}" d="${row.points.map((point,index)=>`${index?"L":"M"}${x(point.soc).toFixed(1)},${y(point.power_kw).toFixed(1)}`).join(" ")}"></path>`)}
            <line class="cursor" x1="${x(soc)}" x2="${x(soc)}" y1="${top}" y2="${height-bottom}"></line>
          </svg>
          <label class="muted">SoC ${soc} %<input class="comparison-cursor" aria-label="SoC" type="range" min="0" max="100" step="1" .value="${String(soc)}" @input=${event=>this._comparisonSoc=Number(event.target.value)}></label>
          <span class="hint">${u.socPower}</span>
          <div class="comparison-legend">
          ${chosen.map((row,index)=>html`<div class="comparison-row">
            <div class="comparison-line"><svg class="comparison-key" viewBox="0 0 24 8" aria-hidden="true"><line x1="0" x2="24" y1="4" y2="4" stroke="${row.style.color}" stroke-width="3" stroke-dasharray="${row.style.dash||"none"}"></line></svg><strong>${this._formatSession(row.session)}</strong></div>
            <div>${soc} %: ${fmt(comparisonPowerAtSoc(row.points,soc))} kW · ${text.duration}: ${this._duration(row.duration)} · Ø ${fmt(row.average)} kW</div>
            ${common?html`<div>${u.common} ${fmt(common.from,0)}–${fmt(common.to,0)} %: ${this._duration(common.seconds[index])}</div>`:nothing}
            ${numericAmbient(row.session)!==null?html`<div>${ambientLabel}: ${fmt(numericAmbient(row.session))} °C</div>`:nothing}
          </div>`)}
          </div>`;
    }

    render() {
        if (!this._config) return nothing;
        const sessions = this._sessions ?? [];
        const requestedSession = findChargeSession(sessions, this._requestedSelection());
        const selectedId = requestedSession?.id ?? this._selectedId;
        const selected = sessions.find((session) => session.id === selectedId);
        const storedSoc = storedSocHistoryStates(selected?.samples);
        const directPowerPoints = storedPowerCurve(
            selected?.samples,
            selected?.capacity_kwh,
        );
        const curve = selected
            ? directPowerPoints.length >= 2
                ? {
                    points: directPowerPoints,
                    charge_type: selected.charge_type || "—",
                    source: "stored_derived_power",
                }
                : this._history
                    ? buildChargeCurve({
                        socStates: storedSoc.length >= 2 ? storedSoc : this._history.soc,
                        modeStates: this._history.modes,
                        start: selected.start,
                        end: selected.end,
                        capacityKwh: selected.capacity_kwh,
                    })
                    : null
            : null;
        const type = curve?.charge_type !== "—" ? curve?.charge_type : selected?.charge_type;
        const text = textFor(this._config, "chargeHistory"), u=rangeChargeText(this._config);
        const choices=this._comparisonChoices(sessions);
        const compare=Boolean(this._comparisonMode&&choices.length>=2);
        const available=new Set(choices.map(row=>row.session.id));
        const retained=(this._comparisonIds??[]).filter(id=>available.has(id));
        const compared=this._comparisonIds===undefined||!retained.length?choices.slice(0,2).map(row=>row.session.id):retained;
        return html`<ha-card>
            <div class="card-content">
                <div class="header"><span class="title">${this._config.title || text.curve}</span><span class="muted">${sessions.length} ${text.sessions}</span></div>
                ${choices.length>=2?html`<button class="comparison-toggle" aria-pressed="${compare}" @click=${()=>this._comparisonMode=!compare}>${compare?u.single:u.compare}</button>`:nothing}
                ${compare?html`<fieldset class="comparison-options"><legend class="muted">${u.comparisonLimit}</legend>${choices.map(row=>html`<label><input type="checkbox" .checked=${compared.includes(row.session.id)} ?disabled=${!compared.includes(row.session.id)&&compared.length>=3} @change=${event=>this._toggleComparison(row.session.id,event.target.checked,compared)}>${this._formatSession(row.session)}</label>`)}</fieldset>${this._comparisonChart(choices,compared,u,text)}`:nothing}
                ${this._loading && !sessions.length ? html`<p class="muted">${text.loading}</p>` : nothing}
                ${this._error ? html`<p class="error">${text.error} ${this._error}</p>` : nothing}
                ${!compare&&sessions.length ? html`
                    <select aria-label="${text.selectSession}" @change=${this._selectSession}>
                        ${sessions.map((session) => html`<option value="${session.id}" ?selected=${session.id === selectedId}>${this._formatSession(session)}</option>`)}
                    </select>
                    ${this._selectionMissing ? html`<p class="error">${text.selectionNotFound}</p>` : nothing}
                    ${selected ? html`
                        <div class="metrics">
                            <div class="metric"><div class="metric-label">SOC</div><div class="metric-value">${this._number(selected.soc_start, 0)} → ${this._number(selected.soc_end, 0)} %</div></div>
                            <div class="metric"><div class="metric-label">${text.duration}</div><div class="metric-value">${this._duration(selected.duration_seconds)}</div></div>
                            <div class="metric"><div class="metric-label">${text.energy}</div><div class="metric-value">${this._number(selected.energy_kwh, 2)} kWh</div></div>
                            <div class="metric"><div class="metric-label">${text.power}</div><div class="metric-value">${this._number(selected.average_power_kw, 1)} kW</div></div>
                        </div>
                        ${this._chart(curve?.points ?? [], type)}
                        <span class="hint">${type} · ${text.browserHint}</span>
                    ` : nothing}
                ` : !compare && !this._loading && !this._error ? html`<p class="muted">${text.empty}</p>` : nothing}
            </div>
        </ha-card>`;
    }
}

customElements.define("sv-dashboard-charge-curve-browser-card", CodexStellantisChargeCurveBrowserCardV1);
