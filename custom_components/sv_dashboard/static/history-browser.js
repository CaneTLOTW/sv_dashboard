import { html, css, nothing } from "./vendor-lit.js?v=0.6.0-beta.7";
import { textFor, localeFor } from "./i18n.js?v=0.7.3-beta.27";
import { HISTORY_SCOPES, historyScopeRows, historyVisibleCount, nextHistoryCount, historyDay, validHistoryRange } from "./history-scope.js?v=0.7.3-beta.27";
export const historyBrowserStyles = css`
    ha-card { overflow: visible; }
    .history-heading { display:flex; align-items:flex-start; justify-content:space-between; gap:8px; padding:20px 16px 12px; color:var(--ha-card-header-color,var(--primary-text-color)); font-family:var(--ha-card-header-font-family,inherit); font-size:var(--ha-card-header-font-size,24px); font-weight:400; line-height:1.3; }
    .history-heading > span { min-width:0; overflow-wrap:anywhere; }
    .history-menu-anchor { position:relative; flex:0 0 auto; font-size:var(--ha-font-size-s,14px); }
    .history-menu-anchor .history-dots { color:var(--secondary-text-color); opacity:.65; background:transparent; padding:4px 8px; margin:0; border:0; border-radius:6px; cursor:pointer; }
    .history-menu-anchor .history-dots:hover,.history-menu-anchor .history-dots:focus-visible,.history-menu-anchor .history-dots[aria-expanded=true] { opacity:1; background:var(--secondary-background-color); }
    .history-dots ha-icon { --mdc-icon-size:22px; }
    .history-menu { position:absolute; z-index:20; right:0; top:100%; min-width:210px; max-width:min(260px,80vw); background:var(--card-background-color,var(--primary-background-color)); color:var(--primary-text-color); border:1px solid var(--divider-color); border-radius:8px; box-shadow:0 4px 16px #0003; padding:4px 0; }
    .history-menu button { display:flex; align-items:center; justify-content:space-between; width:100%; gap:8px; color:var(--primary-text-color); background:transparent; border:0; border-radius:0; margin:0; padding:10px 12px; text-align:start; font:inherit; cursor:pointer; }
    .history-menu button:hover,.history-menu button:focus-visible { background:var(--secondary-background-color); }
    .history-menu button[aria-pressed=true] { font-weight:600; }
    .history-check { color:var(--primary-color); }
    .history-menu form { display:grid; gap:8px; padding:8px 12px; }
    .history-menu label { display:grid; gap:3px; }
    .history-menu input { box-sizing:border-box; width:100%; color:var(--primary-text-color); background:var(--secondary-background-color); border:1px solid var(--divider-color); padding:6px; border-radius:5px; font:inherit; }
    .history-menu .history-apply { border-radius:5px; background:var(--secondary-background-color); justify-content:center; }
    .history-scope-note { margin:0 0 10px; color:var(--secondary-text-color); font-size:var(--ha-font-size-xs,12px); }
    .history-scroll-footer { text-align:center; color:var(--secondary-text-color); font-size:var(--ha-font-size-xs,12px); padding:10px 4px 4px; }
`;
export class HistoryBrowser {
    constructor(host,onChange) {
        Object.assign(this,{host,onChange,scope:{kind:"30"},filtered:[],visible:0,open:false,custom:false,source:null});
        this.outside = event => { const anchor=host.renderRoot?.querySelector(".history-menu-anchor"); if (!anchor || !event.composedPath().includes(anchor)) this.close(); };
        host.addController?.(this);
    }
    get context() { return this.host._i18nContext(); }
    get text() { return textFor(this.context,"historyBrowser"); }
    get timeZone() { return this.host._hass?.config?.time_zone; }
    get rows() { return this.filtered.slice(0,this.visible); }
    hostDisconnected() { this.close(); }
    replace(rows,timeOf) { this.filtered=historyScopeRows(rows,this.scope,timeOf,this.timeZone); this.visible=historyVisibleCount(this.filtered.length,this.visible); return this.rows; }
    loadMore() { this.visible=nextHistoryCount(this.filtered.length,this.visible); return this.rows; }
    nearEnd(event) { const el=event.currentTarget; return this.visible<this.filtered.length && el.scrollTop+el.clientHeight>=el.scrollHeight-120; }
    close() { this.host.ownerDocument?.removeEventListener("pointerdown",this.outside,true); if(!this.open)return; this.open=false; this.custom=false; this.host.requestUpdate(); }
    toggle() { if(this.open){this.close();return;} this.open=true; this.custom=false; this.host.ownerDocument?.addEventListener("pointerdown",this.outside,true); this.host.requestUpdate(); }
    choose(kind) { if(kind==="custom"){this.custom=true;this.host.requestUpdate();return;} this.apply({kind}); }
    apply(scope) {
        this.scope=scope; this.visible=0; this.close(); this.onChange(); this.host.requestUpdate();
        this.host.updateComplete.then(()=>{ const el=this.host.renderRoot?.querySelector(".table-scroll, .table-wrap"); if(el)el.scrollTop=0; this.host.renderRoot?.querySelector(".history-dots")?.focus({preventScroll:true}); });
    }
    submit(event) {
        event.preventDefault(); const form=event.currentTarget; const from=form.elements.namedItem("from").value,to=form.elements.namedItem("to").value;
        if(!validHistoryRange(from,to)){form.elements.namedItem("to").setCustomValidity(this.text.invalidRange);form.reportValidity();return;} this.apply({kind:"custom",from,to});
    }
    label(kind) { return kind==="year"?this.text.currentYear:kind==="custom"?this.text.customPeriod:this.text.lastEntries.replace("{count}",kind); }
    note(extra="") {
        const s=this.scope, format=v=>new Date(v+"T12:00:00Z").toLocaleDateString(localeFor(this.context),{timeZone:"UTC"});
        const label=s.kind==="custom"?format(s.from)+" – "+format(s.to):this.label(s.kind);
        return html`<div class="history-scope-note">${label}${extra?" · "+extra:""}${this.source==="archive"?" · "+this.text.localArchive:this.source==="recorder"?" · "+this.text.recorderOnly:""}</div>`;
    }
    header(title) {
        const today=historyDay(new Date(),this.timeZone), from=this.scope.from||today.slice(0,4)+"-01-01", to=this.scope.to||today;
        return html`<div class="history-heading"><span>${title}</span><div class="history-menu-anchor" @keydown=${e=>{if(e.key==="Escape"){e.stopPropagation();this.close();this.host.renderRoot?.querySelector(".history-dots")?.focus();}}}>
            <button type="button" class="history-dots" title=${this.text.period} aria-label=${this.text.period} aria-haspopup="true" aria-expanded=${String(this.open)} @click=${()=>this.toggle()}><ha-icon icon="mdi:dots-horizontal"></ha-icon></button>
            ${this.open?html`<div class="history-menu" role="group" aria-label=${this.text.period}>
                ${this.custom?html`<form @submit=${e=>this.submit(e)}><strong>${this.text.customPeriod}</strong>
                    <label>${this.text.from}<input type="date" name="from" required .value=${from} @input=${e=>e.currentTarget.form.elements.namedItem("to").setCustomValidity("")}></label>
                    <label>${this.text.to}<input type="date" name="to" required .value=${to} @input=${e=>e.currentTarget.setCustomValidity("")}></label>
                    <button class="history-apply" type="submit">${this.text.apply}</button></form>`:HISTORY_SCOPES.map(kind=>html`<button type="button" aria-pressed=${String(this.scope.kind===kind)} @click=${()=>this.choose(kind)}><span>${this.label(kind)}</span><span class="history-check" aria-hidden="true">${this.scope.kind===kind?"✓":kind==="custom"?"›":""}</span></button>`)}
            </div>`:nothing}</div></div>`;
    }
    footer() { if(!this.filtered.length)return nothing; const count=this.text.visibleEntries.replace("{visible}",String(this.visible)).replace("{total}",String(this.filtered.length)); return html`<div class="history-scroll-footer" aria-live="polite">${count}${this.visible>=this.filtered.length?" · "+this.text.end:""}</div>`; }
}
