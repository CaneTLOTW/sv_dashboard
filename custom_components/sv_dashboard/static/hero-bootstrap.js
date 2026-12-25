/* Early public Hero registration. No static imports: HA loads this small module
 * before the Lovelace resource graph. The public tags never change constructor.
 * Picker metadata is the small, regression-checked subset of the full catalogs.
 */
export const BOOTSTRAP_TEXT = {
  de: ["SV Fahrzeugübersicht (kompakt)","Kompakte SV Live-Karte für die Home-Assistant-Startseite","Mobilität","SV Fahrzeugübersicht – Dual Energy","Breite Fahrzeugkarte für Batterie und Kraftstoff","Fahrzeugkarte wird geladen …","Button Card ist noch nicht verfügbar.","Fahrzeugkarte konnte nicht geladen werden.","Seite neu laden"],
  en: ["SV vehicle overview (compact)","Compact SV live card for the Home Assistant home page","Mobility","SV vehicle overview – Dual Energy","Wide vehicle card for battery and fuel","Loading vehicle card…","Button Card is not available yet.","Could not load vehicle card.","Reload page"],
  fr: ["Vue d’ensemble du véhicule SV (compacte)","Carte SV Live compacte pour la page d’accueil de Home Assistant","Mobilité","Vue d’ensemble du véhicule SV – Double énergie","Carte véhicule large pour batterie et carburant","Chargement de la carte véhicule…","Button Card n’est pas encore disponible.","Impossible de charger la carte véhicule.","Recharger la page"],
  it: ["Panoramica veicolo SV (compatta)","Scheda Live SV compatta per la pagina iniziale di Home Assistant","Mobilità","Panoramica veicolo SV – Doppia energia","Scheda veicolo ampia per batteria e carburante","Caricamento scheda veicolo…","Button Card non è ancora disponibile.","Impossibile caricare la scheda veicolo.","Ricarica pagina"],
  es: ["Vista general del vehículo SV (compacta)","Tarjeta Live compacta de SV para la página de inicio de Home Assistant","Movilidad","Vista general del vehículo SV – Doble energía","Tarjeta ancha para batería y combustible","Cargando tarjeta del vehículo…","Button Card aún no está disponible.","No se pudo cargar la tarjeta del vehículo.","Recargar página"],
  pt: ["Visão geral do veículo SV (compacta)","Cartão Live compacto do SV para a página inicial do Home Assistant","Mobilidade","Visão geral do veículo SV – Dupla energia","Cartão largo para bateria e combustível","A carregar cartão do veículo…","Button Card ainda não está disponível.","Não foi possível carregar o cartão do veículo.","Recarregar página"],
  nl: ["SV-voertuigoverzicht (compact)","Compacte SV Live-kaart voor de Home Assistant-startpagina","Mobiliteit","SV-voertuigoverzicht – Dubbele energie","Brede voertuigkaart voor accu en brandstof","Voertuigkaart laden…","Button Card is nog niet beschikbaar.","Voertuigkaart kon niet worden geladen.","Pagina herladen"],
  da: ["SV-køretøjsoversigt (kompakt)","Kompakt SV Live-kort til Home Assistant-startsiden","Mobilitet","SV-køretøjsoversigt – Dobbelt energi","Bredt køretøjskort til batteri og brændstof","Indlæser køretøjskort…","Button Card er ikke tilgængelig endnu.","Køretøjskortet kunne ikke indlæses.","Genindlæs siden"],
  nb: ["SV-kjøretøyoversikt (kompakt)","Kompakt SV Live-kort for Home Assistant-startsiden","Mobilitet","SV-kjøretøyoversikt – Dobbel energi","Bredt kjøretøykort for batteri og drivstoff","Laster kjøretøykort…","Button Card er ikke tilgjengelig ennå.","Kjøretøykortet kunne ikke lastes.","Last siden på nytt"],
  sv: ["SV-fordonsöversikt (kompakt)","Kompakt SV Live-kort för Home Assistant-startsidan","Mobilitet","SV-fordonsöversikt – Dubbel energi","Brett fordonskort för batteri och bränsle","Läser in fordonskort…","Button Card är inte tillgängligt än.","Fordonskortet kunde inte läsas in.","Ladda om sidan"],
  fi: ["SV-ajoneuvon yleiskuva (kompakti)","Kompakti SV Live-kortti Home Assistantin etusivulle","Liikkuminen","SV-ajoneuvon yleiskuva – Kaksoisenergia","Leveä ajoneuvokortti akulle ja polttoaineelle","Ladataan ajoneuvokorttia…","Button Card ei ole vielä käytettävissä.","Ajoneuvokorttia ei voitu ladata.","Lataa sivu uudelleen"],
  pl: ["Przegląd pojazdu SV (kompaktowy)","Kompaktowa karta Live SV na stronę główną Home Assistant","Mobilność","Przegląd pojazdu SV – Podwójna energia","Szeroka karta pojazdu dla akumulatora i paliwa","Wczytywanie karty pojazdu…","Button Card nie jest jeszcze dostępna.","Nie udało się wczytać karty pojazdu.","Odśwież stronę"],
  cs: ["Přehled vozidla SV (kompaktní)","Kompaktní karta Live SV pro domovskou stránku Home Assistant","Mobilita","Přehled vozidla SV – Duální energie","Široká karta vozidla pro baterii a palivo","Načítání karty vozidla…","Button Card ještě není dostupná.","Kartu vozidla se nepodařilo načíst.","Znovu načíst stránku"],
  sk: ["Prehľad vozidla SV (kompaktný)","Kompaktná karta Live SV pre domovskú stránku Home Assistant","Mobilita","Prehľad vozidla SV – Duálna energia","Široká karta vozidla pre batériu a palivo","Načítava sa karta vozidla…","Button Card ešte nie je dostupná.","Kartu vozidla sa nepodarilo načítať.","Znova načítať stránku"],
  hu: ["SV járműáttekintés (kompakt)","Kompakt SV Live kártya a Home Assistant kezdőlapjára","Mobilitás","SV járműáttekintés – Kettős energia","Széles járműkártya akkumulátorhoz és üzemanyaghoz","Járműkártya betöltése…","A Button Card még nem érhető el.","A járműkártya nem tölthető be.","Oldal újratöltése"],
  ro: ["Prezentare generală vehicul SV (compactă)","Card Live compact SV pentru pagina principală Home Assistant","Mobilitate","Prezentare generală vehicul SV – Energie duală","Card lat pentru baterie și combustibil","Se încarcă fișa vehiculului…","Button Card nu este încă disponibil.","Fișa vehiculului nu a putut fi încărcată.","Reîncarcă pagina"],
  sl: ["Pregled vozila SV (kompakten)","Kompaktna kartica Live SV za domačo stran Home Assistant","Mobilnost","Pregled vozila SV – Dvojna energija","Široka kartica vozila za baterijo in gorivo","Nalaganje kartice vozila…","Button Card še ni na voljo.","Kartice vozila ni bilo mogoče naložiti.","Znova naloži stran"],
  hr: ["Pregled vozila SV (kompaktan)","Kompaktna Live kartica SV za početnu stranicu Home Assistanta","Mobilnost","Pregled vozila SV – Dvostruka energija","Široka kartica vozila za bateriju i gorivo","Učitavanje kartice vozila…","Button Card još nije dostupan.","Karticu vozila nije bilo moguće učitati.","Ponovno učitaj stranicu"],
};

const normalize = (value) => {
  const base = String(value || "").trim().toLowerCase().replaceAll("_", "-").split("-")[0];
  return base === "no" ? "nb" : base;
};
const stringsFor = (hass) => BOOTSTRAP_TEXT[normalize(hass?.language)] ||
  BOOTSTRAP_TEXT[normalize(hass?.locale?.language || globalThis.navigator?.language)] || BOOTSTRAP_TEXT.en;

const POLL_MS = 100;
const GRACE_MS = 10000;
const READY = "sv-hero-content-ready";
const FAILED = "sv-hero-content-error";

function makePlaceholder() {
  const root = document.createElement("div");
  const shadow = root.attachShadow({ mode: "open" });
  shadow.innerHTML = `
    <style>
      :host{display:block;container-type:inline-size}
      .heading{height:40px;margin-bottom:8px;display:flex;align-items:center;font-size:20px;font-weight:500;overflow:hidden}
      .surface{box-sizing:border-box;height:270px;border:1px solid var(--ha-card-border-color,var(--divider-color));border-radius:var(--ha-card-border-radius,12px);background:var(--ha-card-background,var(--card-background-color));color:var(--secondary-text-color);display:flex;flex-direction:column;justify-content:center;align-items:center;gap:12px;padding:12px;text-align:center}
      .surface.dual{height:555px}
      .surface.editor{height:100px;border:0;background:transparent}
      @container (max-width:760px){.surface.dual{height:482px}}
      @container (max-width:430px){.surface.dual{height:407px}}
      [hidden]{display:none!important}
      button{font:inherit;color:var(--primary-color);background:none;border:1px solid var(--divider-color);border-radius:8px;padding:6px 12px;cursor:pointer}
    </style>
    <div class="heading" hidden></div>
    <div class="surface" role="status"><span></span><button type="button" hidden></button></div>`;
  return { root, heading: shadow.querySelector(".heading"), surface: shadow.querySelector(".surface"),
    label: shadow.querySelector("span"), button: shadow.querySelector("button") };
}

/* Exported factory lets tests exercise the real lifecycle with a controlled
 * module loader and clock. No production global hooks or constructor patches.
 */
export function defineDeferredHero(spec) {
  const { tag, implementation, editorTag, editorImplementation, load, dual = false,
    needsButton = false, size, graceMs = GRACE_MS, pollMs = POLL_MS } = spec;
  let modulePromise;
  const ensure = () => modulePromise ??= Promise.resolve().then(load);
  const define = (publicTag, innerTag, editor) => {
    if (customElements.get(publicTag)) return;
    class Shell extends HTMLElement {
      constructor() {
        super();
        this._config = {};
        this._configured = false;
        this._hass = undefined;
        this._cycle = 0;
      }
      static getStubConfig() { return {}; }
      static getConfigElement() { return document.createElement(editorTag); }
      getCardSize() { return this._inner?.getCardSize?.() ?? size; }
      setConfig(config) {
        this._config = config || {};
        this._configured = true;
        if (this._inner) this._inner.setConfig(this._config);
        else if (this.isConnected) this._advance();
        this._paint();
      }
      set hass(hass) {
        this._hass = hass;
        if (this._inner) this._inner.hass = hass;
        else if (this.isConnected) this._advance();
        this._paint();
      }
      get hass() { return this._hass; }
      connectedCallback() {
        this.style.display = "block";
        if (this._revealed) return;
        this.style.position = "relative";
        const cycle = ++this._cycle;
        this._started = Date.now();
        this._failure = false;
        this._moduleReady = false;
        this._placeholder = makePlaceholder();
        this._placeholder.button.addEventListener("click", () => window.location.reload());
        this.replaceChildren(this._placeholder.root);
        this._paint();
        this._timer = setInterval(() => { this._advance(); this._paint(); }, pollMs);
        ensure().then(() => {
          if (!this.isConnected || cycle !== this._cycle) return;
          if (!customElements.get(innerTag)) throw new Error("SV Hero implementation did not register: " + innerTag);
          this._moduleReady = true;
          this._advance();
        }).catch((error) => {
          if (this.isConnected && cycle === this._cycle) this._fail(error);
        });
      }
      disconnectedCallback() {
        ++this._cycle;
        this._stopTimer();
        // Keep a fully mounted card across normal detach/attach. Discard only
        // an unfinished mount, so its late completion cannot replace new UI.
        if (!this._revealed) {
          this._inner?.remove();
          this._inner = undefined;
        }
      }
      _stopTimer() { clearInterval(this._timer); this._timer = undefined; }
      _paint() {
        const p = this._placeholder;
        if (!p || this._revealed) return;
        const t = stringsFor(this._hass);
        const slow = Date.now() - this._started >= graceMs;
        const blocked = !editor && needsButton && !customElements.get("button-card");
        p.heading.hidden = editor || dual || this._config.variant === "live" || this._config.show_heading === false;
        p.heading.textContent = this._config.heading || t[2];
        p.surface.className = "surface" + (editor ? " editor" : dual ? " dual" : "");
        const message = this._failure ? t[7] : slow && blocked ? t[6] : t[5];
        if (p.label.textContent !== message) p.label.textContent = message;
        p.button.hidden = !this._failure && !slow;
        p.button.textContent = t[8];
        p.surface.setAttribute("aria-busy", String(!this._failure));
      }
      _advance() {
        if (!this.isConnected || !this._configured || !this._hass || !this._moduleReady || this._inner || this._failure) return;
        if (!editor && needsButton && !customElements.get("button-card")) return;
        try {
          const cycle = this._cycle;
          const inner = document.createElement(innerTag);
          this._inner = inner;
          // Give the implementation its final width while keeping the skeleton
          // visible through the asynchronous HA card-helper / Lit first render.
          inner.style.display = "block";
          inner.style.position = "absolute";
          inner.style.inset = "0";
          inner.style.visibility = "hidden";
          inner.style.pointerEvents = "none";
          inner.addEventListener(READY, () => {
            if (this.isConnected && this._cycle === cycle && this._inner === inner) this._reveal();
          }, { once: true });
          inner.addEventListener(FAILED, () => {
            if (this.isConnected && this._cycle === cycle && this._inner === inner && !this._revealed)
              this._fail(new Error("SV Hero first render failed"));
          }, { once: true });
          inner.setConfig(this._config);
          inner.hass = this._hass;
          this.append(inner);
          if (editor) this._reveal();
        } catch (error) { this._fail(error); }
      }
      _reveal() {
        if (this._revealed || !this._inner) return;
        this._revealed = true;
        this._stopTimer();
        for (const key of ["position", "inset", "visibility", "pointerEvents"]) this._inner.style[key] = "";
        this._placeholder?.root.remove();
        this._placeholder = undefined;
        this.style.position = "";
      }
      _fail(error) {
        if (this._revealed) return;
        this._failure = true;
        this._stopTimer();
        this._inner?.remove();
        this._inner = undefined;
        console.error("[SV Dashboard] Hero loading failed:", error);
        this._paint();
      }
    }
    if (dual && !editor) {
      Shell.prototype.getGridOptions = function () {
        return this._inner?.getGridOptions?.() ?? { columns: 12, rows: 5, min_columns: 6, min_rows: 4 };
      };
    }
    customElements.define(publicTag, Shell);
  };
  define(tag, implementation, false);
  define(editorTag, editorImplementation, true);
}

const evTag = "sv-dashboard-vehicle-overview-card";
const dualTag = "sv-dashboard-dual-energy-overview-card";
defineDeferredHero({
  tag: evTag, implementation: evTag + "-implementation",
  editorTag: evTag + "-editor", editorImplementation: evTag + "-editor-implementation",
  load: () => import("./vehicle-overview-card.js?v=0.7.3-beta.32"), needsButton: true, size: 6,
});
defineDeferredHero({
  tag: dualTag, implementation: dualTag + "-implementation",
  editorTag: dualTag + "-editor", editorImplementation: dualTag + "-editor-implementation",
  load: () => import("./dual-energy-overview-card.js?v=0.7.3-beta.31"), dual: true, size: 5,
});

window.customCards = window.customCards || [];
const picker = stringsFor();
for (const [type, name, description] of [[evTag,picker[0],picker[1]], [dualTag,picker[3],picker[4]]]) {
  if (!window.customCards.some(card => card.type === type))
    window.customCards.push({ type, name, description, preview: true });
}
