/*
 * UniFi Connect Signage (unofficial) - editor card.
 * Edit playlists (slide durations, order, sound, adding and removing slides), automations (grouped into planned,
 * recurring, by hand and past; on/off, time, days or date, what they show) and the media library from a Home Assistant dashboard.
 * The card only calls the integration's actions (unifi_connect_signage.*); it keeps no state of its own.
 * Not affiliated with or endorsed by Ubiquiti Inc.
 *
 * type: custom:unifi-connect-editor-card
 * playlist: Welcome            # optional: open this playlist; with lock: true only this one
 * tabs: [playlists, automations, media]   # optional
 */
const DOMAIN = "unifi_connect_signage";
const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];

const TEXT = {
  en: {
    playlists: "Playlists", automations: "Automations", media: "Media", reload: "Reload", save: "Save",
    undo: "Undo changes", saved: "Saved", busy: "Working…", slide: "Slide", seconds: "s", sound: "Sound",
    video: "video", add: "Add slide", addPick: "Choose media…", allImages: "All images", apply: "Apply",
    rename: "Rename", duplicate: "Duplicate", remove: "Delete", newPlaylist: "New playlist", name: "Name",
    total: "Total", usedBy: "In use by", unsaved: "Not saved yet", enabled: "On", time: "Time", days: "Days",
    date: "Date", once: "Once", weekly: "Every week", shows: "Shows", screenOff: "Screen off", runNow: "Run now",
    byHand: "Runs by hand only", screens: "Screens", upload: "Upload", file: "File path in Home Assistant",
    folder: "Folder", addTo: "Add to playlist", none: "none", confirmDelete: "Delete “%s”? This cannot be undone.",
    up: "Up", down: "Down", out: "Remove", failed: "failed in Connect", search: "Search…", keep: "Keep as is",
    dayNames: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], copyOf: "copy", music: "Background music",
    planned: "Planned", recurring: "Recurring", manual: "Started by hand", past: "Past", everyDay: "Every day",
    weekdays: "Weekdays", weekend: "Weekend", until: "until", from: "from", screen1: "1 screen", screenN: "%n screens",
    more: "+%n more", off: "Off", cancel: "Cancel", changeTo: "Show something else", nothing: "Nothing found",
    noScreens: "no screens", otherTimes: "+%n other times", firstOnly: "Only the first time can be changed here.",
    searchAuto: "Search by name, content or screen…", switchedOn: "Switched on", switchedOff: "Switched off",
    when: "When", what: "What", where: "Where", today: "today", tomorrow: "tomorrow", noDays: "Pick at least one day",
  },
  nl: {
    playlists: "Afspeellijsten", automations: "Automatiseringen", media: "Media", reload: "Vernieuwen", save: "Opslaan",
    undo: "Wijzigingen terugdraaien", saved: "Opgeslagen", busy: "Bezig…", slide: "Dia", seconds: "s", sound: "Geluid",
    video: "video", add: "Dia toevoegen", addPick: "Kies media…", allImages: "Alle afbeeldingen", apply: "Toepassen",
    rename: "Hernoemen", duplicate: "Kopiëren", remove: "Verwijderen", newPlaylist: "Nieuwe afspeellijst", name: "Naam",
    total: "Totaal", usedBy: "In gebruik bij", unsaved: "Nog niet opgeslagen", enabled: "Aan", time: "Tijd", days: "Dagen",
    date: "Datum", once: "Eenmalig", weekly: "Elke week", shows: "Toont", screenOff: "Scherm uit", runNow: "Nu uitvoeren",
    byHand: "Draait alleen met de hand", screens: "Schermen", upload: "Uploaden", file: "Pad van het bestand in Home Assistant",
    folder: "Map", addTo: "Toevoegen aan afspeellijst", none: "geen", confirmDelete: "“%s” verwijderen? Dit kan niet ongedaan worden.",
    up: "Omhoog", down: "Omlaag", out: "Weghalen", failed: "mislukt in Connect", search: "Zoeken…", keep: "Laten zoals het is",
    dayNames: ["ma", "di", "wo", "do", "vr", "za", "zo"], copyOf: "kopie", music: "Achtergrondmuziek",
    planned: "Gepland", recurring: "Herhalend", manual: "Alleen met de hand", past: "Voorbij", everyDay: "Elke dag",
    weekdays: "Werkdagen", weekend: "Weekend", until: "tot", from: "vanaf", screen1: "1 scherm", screenN: "%n schermen",
    more: "+%n meer", off: "Uit", cancel: "Annuleren", changeTo: "Iets anders laten zien", nothing: "Niets gevonden",
    noScreens: "geen schermen", otherTimes: "+%n andere tijden", firstOnly: "Alleen de eerste tijd is hier te wijzigen.",
    searchAuto: "Zoek op naam, inhoud of scherm…", switchedOn: "Aangezet", switchedOff: "Uitgezet",
    when: "Wanneer", what: "Wat", where: "Waar", today: "vandaag", tomorrow: "morgen", noDays: "Kies minstens één dag",
  },
};

const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

class UnifiConnectEditorCard extends HTMLElement {
  setConfig(config) {
    this._config = { tabs: ["playlists", "automations", "media"], ...config };
    this._tab = this._config.tabs[0];
    this._lib = null;
    this._draft = null;
    this._message = "";
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
  }

  static getStubConfig() { return {}; }
  getCardSize() { return 8; }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    this._t = TEXT[(hass.language || "en").startsWith("nl") ? "nl" : "en"];
    if (first) this._load();
  }

  async _call(service, data, response = false) {
    const msg = { type: "call_service", domain: DOMAIN, service, service_data: data };
    if (response) msg.return_response = true;
    const out = await this._hass.connection.sendMessagePromise(msg);
    return out && out.response;
  }

  async _run(label, fn) {
    this._message = this._t.busy;
    this._render();
    try {
      await fn();
      this._message = label;
    } catch (err) {
      this._message = "⚠ " + (err && err.message ? err.message : String(err));
    }
    this._render();
  }

  async _load(keepPlaylist) {
    try {
      const res = await this._call("get_library", { media: this._config.tabs.includes("playlists") || this._config.tabs.includes("media") }, true);
      this._lib = (res.consoles || [])[0] || { playlists: [], media: [], automations: [], layouts: [], folders: [] };
      const want = keepPlaylist || this._config.playlist;
      const pick = this._lib.playlists.find((p) => p.id === want || p.name === want) || this._lib.playlists[0];
      this._select(pick && pick.id);
    } catch (err) {
      this._message = "⚠ " + (err.message || err);
    }
    this._render();
  }

  _select(id) {
    const p = this._lib && this._lib.playlists.find((x) => x.id === id);
    this._draft = p ? { id: p.id, name: p.name, slides: p.slides.map((s) => ({ ...s })), dirty: false } : null;
  }

  _mediaById(id) {
    return (this._lib.media || []).find((m) => m.id === id) || {};
  }

  // ---------- rendering ----------
  _render() {
    if (!this.shadowRoot || !this._t) return;
    const t = this._t;
    const tabs = this._config.tabs.map((k) => `<button class="tab ${k === this._tab ? "on" : ""}" data-tab="${k}">${esc(t[k])}</button>`).join("");
    let body = `<div class="muted">${esc(t.busy)}</div>`;
    if (this._lib) {
      body = this._tab === "playlists" ? this._playlists() : this._tab === "automations" ? this._automations() : this._mediaTab();
    }
    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; }
        ha-card { padding: 12px 16px 16px; }
        .tabs { display: flex; gap: 4px; margin-bottom: 12px; flex-wrap: wrap; align-items: center; }
        .tab { background: none; border: 1px solid var(--divider-color); border-radius: 16px; padding: 4px 12px; cursor: pointer; color: var(--primary-text-color); }
        .tab.on { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
        .spacer { flex: 1; }
        .row { display: flex; gap: 8px; align-items: center; padding: 6px 0; border-bottom: 1px solid var(--divider-color); flex-wrap: wrap; }
        .row img { width: 56px; height: 56px; object-fit: contain; background: var(--secondary-background-color); border-radius: 4px; }
        .grow { flex: 1; min-width: 120px; overflow: hidden; text-overflow: ellipsis; }
        .muted { color: var(--secondary-text-color); font-size: 0.9em; }
        .warn { color: var(--error-color); }
        input, select { font: inherit; color: var(--primary-text-color); background: var(--card-background-color); border: 1px solid var(--divider-color); border-radius: 4px; padding: 4px 6px; }
        select { max-width: 100%; min-width: 0; text-overflow: ellipsis; }
        input[type=number] { width: 64px; }
        button.act { font: inherit; cursor: pointer; border: 1px solid var(--divider-color); background: var(--secondary-background-color); color: var(--primary-text-color); border-radius: 4px; padding: 4px 8px; }
        button.main { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
        button:disabled { opacity: 0.4; cursor: default; }
        .bar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin: 8px 0; }
        .days label { margin-right: 6px; white-space: nowrap; }
        .msg { margin-top: 8px; }
        details { margin-top: 10px; }
        .search { width: 100%; box-sizing: border-box; padding: 8px 10px; margin-bottom: 4px; }
        .group { margin: 16px 0 4px; font-weight: 600; font-size: 0.95em; color: var(--secondary-text-color); text-transform: uppercase; letter-spacing: 0.04em; }
        .group .n { font-weight: 400; }
        details.pastgroup > summary { cursor: pointer; list-style: revert; }
        .auto { border: 1px solid var(--divider-color); border-radius: 8px; margin: 6px 0; background: var(--card-background-color); }
        .auto.open { border-color: var(--primary-color); box-shadow: 0 1px 4px rgba(0,0,0,0.08); }
        .auto.dim .head { opacity: 0.55; }
        .head { display: grid; grid-template-columns: auto 1fr auto; gap: 12px; align-items: center; padding: 10px 12px; cursor: pointer; }
        .head:hover { background: var(--secondary-background-color); border-radius: 8px; }
        .title { font-weight: 600; font-size: 1.02em; line-height: 1.3; word-break: break-word; }
        .whenline { margin-top: 2px; }
        .whenline .time { font-weight: 600; font-variant-numeric: tabular-nums; }
        .sub { color: var(--secondary-text-color); font-size: 0.9em; margin-top: 2px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .badge { display: inline-block; font-size: 0.8em; padding: 1px 8px; border-radius: 10px; background: var(--secondary-background-color); color: var(--secondary-text-color); margin-left: 6px; vertical-align: middle; font-weight: 400; }
        .chev { color: var(--secondary-text-color); font-size: 1.6em; line-height: 1; transition: transform .15s; }
        .open .chev { transform: rotate(90deg); }
        .sw { display: flex; flex-direction: column; align-items: center; gap: 3px; width: 44px; }
        .sw small { font-size: 0.75em; font-weight: 600; color: var(--secondary-text-color); }
        .sw.on small { color: var(--primary-text-color); }
        input::placeholder { color: var(--secondary-text-color); opacity: 1; }
        .switch { position: relative; width: 40px; height: 22px; flex: none; }
        .switch input { opacity: 0; width: 0; height: 0; position: absolute; }
        .switch span { position: absolute; inset: 0; box-sizing: border-box; border: 2px solid var(--secondary-text-color); background: transparent; border-radius: 11px; transition: background .15s, border-color .15s; cursor: pointer; }
        .switch span::after { content: ""; position: absolute; left: 2px; top: 2px; width: 14px; height: 14px; border-radius: 50%; background: var(--secondary-text-color); transition: left .15s, background .15s; }
        .switch input:checked + span { background: var(--success-color, #43a047); border-color: var(--success-color, #43a047); }
        .switch input:checked + span::after { left: 20px; background: #fff; }
        .switch input:focus-visible + span { outline: 2px solid var(--primary-text-color); outline-offset: 2px; }
        .editor { padding: 4px 16px 14px 68px; display: grid; grid-template-columns: 90px 1fr; gap: 12px 12px; align-items: start; }
        .editor > .lbl { color: var(--secondary-text-color); padding-top: 4px; }
        .chips { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
        .chip { font-size: 0.9em; padding: 3px 10px; border-radius: 12px; background: var(--secondary-background-color); }
        .daybtn { font: inherit; min-width: 40px; padding: 5px 8px; border-radius: 16px; border: 1px solid var(--divider-color); background: none; color: var(--primary-text-color); cursor: pointer; }
        .daybtn.on { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
        .link { font: inherit; font-size: 0.85em; background: none; border: none; color: var(--primary-color); cursor: pointer; padding: 2px 4px; }
        .actions { grid-column: 1 / -1; display: flex; gap: 8px; flex-wrap: wrap; align-items: center; border-top: 1px solid var(--divider-color); padding-top: 12px; }
        button.danger { color: var(--error-color); border-color: var(--error-color); background: none; }
        @media (max-width: 600px) { .editor { grid-template-columns: 1fr; padding-left: 16px; } .editor > .lbl { padding-top: 0; } }
      </style>
      <ha-card>
        <div class="tabs">${tabs}<span class="spacer"></span><button class="act" data-do="reload">${esc(t.reload)}</button></div>
        ${body}
        <div class="msg muted">${esc(this._message)}</div>
      </ha-card>`;
    this._bind();
  }

  _playlists() {
    const t = this._t;
    const lib = this._lib;
    const locked = this._config.lock && this._config.playlist;
    const opts = lib.playlists.map((p) => `<option value="${esc(p.id)}" ${this._draft && p.id === this._draft.id ? "selected" : ""}>${esc(p.name)}</option>`).join("");
    const d = this._draft;
    if (!d) return `<div class="bar">${locked ? "" : `<select data-do="pick">${opts}</select>`}</div>`;
    const p = lib.playlists.find((x) => x.id === d.id) || {};
    const total = d.slides.reduce((n, s) => n + Number(s.duration || 0), 0);
    const rows = d.slides.map((s, i) => {
      const m = this._mediaById(s.media);
      const thumb = s.thumb || m.thumb;
      const video = s.video || m.video;
      return `<div class="row">
        ${thumb ? `<img src="${esc(thumb)}" alt="">` : `<span style="width:56px"></span>`}
        <span class="grow">${i + 1}. ${esc(s.name || m.name || s.media)}${video ? ` <span class="muted">(${esc(t.video)})</span>` : ""}${s.state === "FAILED" ? ` <span class="warn">${esc(t.failed)}</span>` : ""}</span>
        <input type="number" min="1" data-dur="${i}" value="${esc(s.duration)}" ${video ? "disabled" : ""}> ${esc(t.seconds)}
        ${video && (s.has_audio || m.has_audio) ? `<label><input type="checkbox" data-sound="${i}" ${s.mute ? "" : "checked"}> ${esc(t.sound)}</label>` : ""}
        <button class="act" data-up="${i}" title="${esc(t.up)}" ${i === 0 ? "disabled" : ""}>↑</button>
        <button class="act" data-down="${i}" title="${esc(t.down)}" ${i === d.slides.length - 1 ? "disabled" : ""}>↓</button>
        <button class="act" data-out="${i}" title="${esc(t.out)}" ${d.slides.length < 2 ? "disabled" : ""}>✕</button>
      </div>`;
    }).join("");
    const media = (lib.media || []).filter((m) => m.state !== "FAILED" && !m.audio).map((m) => `<option value="${esc(m.id)}">${esc(m.name)}${m.folder && m.folder !== "/" ? " — " + esc(m.folder) : ""}</option>`).join("");
    return `
      <div class="bar">
        ${locked ? `<b>${esc(d.name)}</b>` : `<select data-do="pick">${opts}</select>`}
        <span class="muted">${d.slides.length} × ${esc(t.slide)} · ${esc(t.total)} ${total} ${esc(t.seconds)}</span>
      </div>
      ${p.used_by && p.used_by.length ? `<div class="muted">${esc(t.usedBy)}: ${esc(p.used_by.join(", "))}</div>` : ""}
      ${rows}
      <div class="bar">
        <select data-do="addpick"><option value="">${esc(t.addPick)}</option>${media}</select>
        <button class="act" data-do="add">${esc(t.add)}</button>
        <span class="spacer"></span>
        ${esc(t.allImages)} <input type="number" min="1" data-do="alldur" placeholder="10"> ${esc(t.seconds)}
        <button class="act" data-do="applyall">${esc(t.apply)}</button>
      </div>
      <div class="bar">
        <button class="act main" data-do="save" ${d.dirty ? "" : "disabled"}>${esc(t.save)}</button>
        <button class="act" data-do="undo" ${d.dirty ? "" : "disabled"}>${esc(t.undo)}</button>
        ${d.dirty ? `<span class="warn">${esc(t.unsaved)}</span>` : ""}
      </div>
      ${locked ? "" : `<details><summary class="muted">${esc(t.rename)} · ${esc(t.duplicate)} · ${esc(t.newPlaylist)} · ${esc(t.remove)}</summary>
        <div class="bar"><input data-do="newname" placeholder="${esc(t.name)}" value="${esc(d.name)}">
          <button class="act" data-do="rename">${esc(t.rename)}</button>
          <button class="act" data-do="duplicate">${esc(t.duplicate)}</button>
          <button class="act" data-do="create">${esc(t.newPlaylist)}</button>
          <button class="act" data-do="delete" ${p.used_by && p.used_by.length ? "disabled" : ""}>${esc(t.remove)}</button></div>
        <div class="bar">${esc(t.music)} <select data-do="music"><option value="none">${esc(t.none)}</option>${(lib.media || []).filter((m) => m.audio).map((m) => `<option value="${esc(m.id)}" ${p.background_music === m.name ? "selected" : ""}>${esc(m.name)}</option>`).join("")}</select>
          <button class="act" data-do="setmusic">${esc(t.apply)}</button></div>
      </details>`}`;
  }

  _contentOptions(current) {
    const t = this._t;
    const items = [`<option value="">${esc(t.keep)}${current ? " (" + esc(current.length > 60 ? current.slice(0, 57) + "…" : current) + ")" : ""}</option>`, `<option value="__off">${esc(t.screenOff)}</option>`];
    for (const p of this._lib.playlists.filter((x) => x.named)) items.push(`<option value="${esc(p.name)}">${esc(p.name)}</option>`);
    for (const l of this._lib.layouts || []) items.push(`<option value="${esc(l)}">${esc(l)}</option>`);
    return items.join("");
  }

  // ---------- automations ----------
  _lang() { return (this._hass && this._hass.language) || "en"; }

  _today(offset = 0) {
    const d = new Date();
    d.setDate(d.getDate() + offset);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  }

  _fmtDate(iso, withDay = true) {
    const t = this._t;
    if (iso === this._today()) return t.today;
    if (iso === this._today(1)) return t.tomorrow;
    const d = new Date(iso + "T00:00:00");
    if (isNaN(d)) return iso;
    const opts = { day: "numeric", month: "short" };
    if (withDay) opts.weekday = "short";
    if (d.getFullYear() !== new Date().getFullYear()) opts.year = "numeric";
    return d.toLocaleDateString(this._lang(), opts);
  }

  _fmtDays(days) {
    const t = this._t;
    const set = DAYS.filter((k) => (days || []).includes(k));
    const key = set.join();
    if (set.length === 7) return t.everyDay;
    if (key === "mon,tue,wed,thu,fri") return t.weekdays;
    if (key === "sat,sun") return t.weekend;
    return set.map((k) => t.dayNames[DAYS.indexOf(k)]).join(", ");
  }

  _kind(a) {
    const s = (a.schedules || [])[0];
    if (!s) return "manual";
    if (s.date) return s.date < this._today() ? "past" : "planned";
    return "recurring";
  }

  _whenHtml(a) {
    const t = this._t;
    const all = a.schedules || [];
    const s = all[0];
    if (!s) return `<span class="muted">${esc(t.byHand)}</span>`;
    let txt = s.date ? `${esc(t.once)} · ${esc(this._fmtDate(s.date))}` : esc(this._fmtDays(s.days));
    if (!s.date && s.from && s.from > this._today()) txt += ` ${esc(t.from)} ${esc(this._fmtDate(s.from, false))}`;
    if (!s.date && s.until) txt += ` ${esc(t.until)} ${esc(this._fmtDate(s.until, false))}`;
    const extra = all.length > 1 ? ` <span class="muted">${esc(t.otherTimes.replace("%n", all.length - 1))}</span>` : "";
    return `${txt} · <span class="time">${esc((s.time || "").slice(0, 5))}</span>${extra}`;
  }

  _summary(a) {
    const t = this._t;
    const shows = a.shows || [];
    const what = shows.length ? esc(shows[0]) + (shows.length > 1 ? " " + esc(t.more.replace("%n", shows.length - 1)) : "") : esc(t.none);
    const n = (a.screens || []).length;
    const where = n === 0 ? t.noScreens : n === 1 ? (a.screens[0] || t.screen1) : t.screenN.replace("%n", n);
    return `${what} → ${esc(where)}`;
  }

  _autoCard(a) {
    const t = this._t;
    const open = this._aOpen === a.id;
    const kind = this._kind(a);
    const head = `<div class="head" data-a-open="${esc(a.id)}">
        <div class="sw ${a.enabled ? "on" : ""}" data-stop><label class="switch" title="${esc(a.enabled ? t.enabled : t.off)}"><input type="checkbox" data-a-toggle="${esc(a.id)}" ${a.enabled ? "checked" : ""} aria-label="${esc(a.name)}"><span></span></label><small>${esc(a.enabled ? t.enabled : t.off)}</small></div>
        <div style="min-width:0">
          <div class="title">${esc(a.name)}</div>
          <div class="whenline">${this._whenHtml(a)}</div>
          <div class="sub" title="${esc((a.shows || []).join("\n"))}">${this._summary(a)}</div>
        </div>
        <span class="chev">›</span>
      </div>`;
    if (!open) return `<div class="auto ${a.enabled && kind !== "past" ? "" : "dim"}">${head}</div>`;
    const e = this._aEdit;
    const s = (a.schedules || [])[0];
    let when = `<span class="muted">${esc(t.byHand)}</span>`;
    if (s) {
      const time = `<input type="time" data-ae="time" value="${esc((e.time || "").slice(0, 5))}">`;
      if (s.date) {
        when = `<div class="chips"><input type="date" data-ae="date" value="${esc(e.date || "")}"> ${time}</div>`;
      } else {
        const btns = DAYS.map((k, n) => `<button class="daybtn ${e.days.includes(k) ? "on" : ""}" data-ae-day="${k}">${esc(t.dayNames[n])}</button>`).join("");
        when = `<div class="chips">${btns}</div>
          <div class="chips" style="margin-top:6px">
            <button class="link" data-ae-preset="mon,tue,wed,thu,fri">${esc(t.weekdays)}</button>
            <button class="link" data-ae-preset="mon,tue,wed,thu,fri,sat,sun">${esc(t.everyDay)}</button>
            <button class="link" data-ae-preset="sat,sun">${esc(t.weekend)}</button>
          </div>
          <div class="chips" style="margin-top:8px">${esc(t.time)} ${time}</div>
          ${e.days.length ? "" : `<div class="warn">${esc(t.noDays)}</div>`}`;
      }
      if ((a.schedules || []).length > 1) when += `<div class="muted" style="margin-top:6px">${esc(t.firstOnly)}</div>`;
    }
    const shows = (a.shows || []).map((x) => `<span class="chip">${esc(x)}</span>`).join("") || `<span class="muted">${esc(t.none)}</span>`;
    const screens = (a.screens || []).map((x) => `<span class="chip">${esc(x)}</span>`).join("") || `<span class="muted">${esc(t.noScreens)}</span>`;
    return `<div class="auto open">${head}
      <div class="editor">
        <div class="lbl">${esc(t.when)}</div><div>${when}</div>
        <div class="lbl">${esc(t.what)}</div><div><div class="chips">${shows}</div>
          <div style="margin-top:8px"><select data-ae="content"><option value="">${esc(t.changeTo)}…</option>${this._contentOptions().replace(/^<option value="">[^<]*<\/option>/, "")}</select></div></div>
        <div class="lbl">${esc(t.where)}</div><div class="chips">${screens}</div>
        <div class="actions">
          <button class="act main" data-a-save ${s && !s.date && !e.days.length ? "disabled" : ""}>${esc(t.save)}</button>
          <button class="act" data-a-cancel>${esc(t.cancel)}</button>
          <span class="spacer"></span>
          <button class="act" data-a-run>${esc(t.runNow)}</button>
          <button class="act danger" data-a-del>${esc(t.remove)}</button>
        </div>
      </div></div>`;
  }

  _automations() {
    const t = this._t;
    const all = this._lib.automations || [];
    const q = (this._aQuery || "").toLowerCase().trim();
    const hit = (a) => !q || [a.name, ...(a.shows || []), ...(a.screens || [])].some((x) => String(x || "").toLowerCase().includes(q));
    const list = all.filter(hit);
    const by = { planned: [], recurring: [], manual: [], past: [] };
    list.forEach((a) => by[this._kind(a)].push(a));
    const first = (a) => (a.schedules || [])[0] || {};
    by.planned.sort((x, y) => (first(x).date + first(x).time).localeCompare(first(y).date + first(y).time));
    by.recurring.sort((x, y) => String(first(x).time).localeCompare(String(first(y).time)) || String(x.name).localeCompare(String(y.name)));
    by.manual.sort((x, y) => String(x.name).localeCompare(String(y.name)));
    by.past.sort((x, y) => (first(y).date + first(y).time).localeCompare(first(x).date + first(x).time));
    const section = (key) => by[key].length ? `<div class="group">${esc(t[key])} <span class="n">(${by[key].length})</span></div>${by[key].map((a) => this._autoCard(a)).join("")}` : "";
    const pastOpen = q || by.past.some((a) => a.id === this._aOpen);
    const past = by.past.length ? `<details class="pastgroup" ${pastOpen ? "open" : ""}><summary class="group">${esc(t.past)} <span class="n">(${by.past.length})</span></summary>${by.past.map((a) => this._autoCard(a)).join("")}</details>` : "";
    const body = section("planned") + section("recurring") + section("manual") + past;
    return `<input class="search" data-a-query placeholder="${esc(t.searchAuto)}" value="${esc(this._aQuery || "")}">
      ${body || `<div class="muted" style="padding:12px 0">${esc(all.length ? t.nothing : t.none)}</div>`}`;
  }

  _openAuto(a) {
    if (!a || this._aOpen === a.id) { this._aOpen = null; this._aEdit = null; return; }
    const s = (a.schedules || [])[0] || {};
    this._aOpen = a.id;
    this._aEdit = { time: s.time || "", date: s.date || "", days: [...(s.days || [])], content: "" };
  }

  _mediaTab() {
    const t = this._t;
    const q = (this._query || "").toLowerCase();
    const items = (this._lib.media || []).filter((m) => !q || (m.name || "").toLowerCase().includes(q)).slice(0, 200);
    const folders = (this._lib.folders || []).map((f) => `<option value="${esc(f)}">${esc(f)}</option>`).join("");
    const pls = this._lib.playlists.filter((p) => p.named).map((p) => `<option value="${esc(p.name)}">${esc(p.name)}</option>`).join("");
    return `
      <div class="bar">
        <input data-do="file" placeholder="/media/…" style="flex:1;min-width:200px" title="${esc(t.file)}">
        <select data-do="upfolder"><option value="">${esc(t.folder)}: /</option>${folders}</select>
        <select data-do="upplaylist"><option value="">${esc(t.addTo)}: ${esc(t.none)}</option>${pls}</select>
        <button class="act main" data-do="upload">${esc(t.upload)}</button>
      </div>
      <div class="bar"><input data-do="query" placeholder="${esc(t.search)}" value="${esc(this._query || "")}"></div>
      ${items.map((m) => `<div class="row">
        ${m.thumb ? `<img src="${esc(m.thumb)}" alt="">` : `<span style="width:56px"></span>`}
        <span class="grow">${esc(m.name)}<br><span class="muted">${esc(m.folder || "/")}${m.video ? " · " + esc(t.video) + (m.clip_seconds ? " " + m.clip_seconds + " " + t.seconds : "") : ""}${m.state === "FAILED" ? ` · <span class="warn">${esc(t.failed)}</span>` : ""}</span></span>
        <button class="act" data-m-rename="${esc(m.id)}">${esc(t.rename)}</button>
        <button class="act" data-m-del="${esc(m.id)}">✕</button>
      </div>`).join("")}`;
  }

  // ---------- events ----------
  _q(sel) { return this.shadowRoot.querySelector(sel); }

  _bind() {
    const root = this.shadowRoot;
    const t = this._t;
    root.querySelectorAll("[data-tab]").forEach((b) => b.addEventListener("click", () => { this._tab = b.dataset.tab; this._render(); }));
    const on = (sel, ev, fn) => root.querySelectorAll(sel).forEach((el) => el.addEventListener(ev, (e) => fn(el, e)));
    on('[data-do="reload"]', "click", () => this._load(this._draft && this._draft.id));
    const d = this._draft;
    const touch = () => { d.dirty = true; this._render(); };
    on('[data-do="pick"]', "change", (el) => { this._select(el.value); this._render(); });
    on("[data-dur]", "change", (el) => { d.slides[+el.dataset.dur].duration = Math.max(1, parseInt(el.value, 10) || 1); touch(); });
    on("[data-sound]", "change", (el) => { d.slides[+el.dataset.sound].mute = !el.checked; touch(); });
    on("[data-up]", "click", (el) => { const i = +el.dataset.up; d.slides.splice(i - 1, 0, d.slides.splice(i, 1)[0]); touch(); });
    on("[data-down]", "click", (el) => { const i = +el.dataset.down; d.slides.splice(i + 1, 0, d.slides.splice(i, 1)[0]); touch(); });
    on("[data-out]", "click", (el) => { d.slides.splice(+el.dataset.out, 1); touch(); });
    on('[data-do="add"]', "click", () => {
      const id = this._q('[data-do="addpick"]').value;
      if (!id) return;
      const m = this._mediaById(id);
      d.slides.push({ media: id, name: m.name, thumb: m.thumb, video: m.video, has_audio: m.has_audio, duration: m.video ? m.clip_seconds || 10 : 5, mute: true, state: m.state });
      touch();
    });
    on('[data-do="applyall"]', "click", () => {
      const v = parseInt(this._q('[data-do="alldur"]').value, 10);
      if (!v || v < 1) return;
      d.slides.forEach((s) => { if (!s.video) s.duration = v; });
      touch();
    });
    on('[data-do="undo"]', "click", () => { this._select(d.id); this._render(); });
    on('[data-do="save"]', "click", () => this._run(t.saved, async () => {
      await this._call("set_slides", { playlist: d.id, slides: d.slides.map((s) => ({ media: s.media, duration: Number(s.duration), mute: !!s.mute })) }, true);
      await this._load(d.id);
    }));
    const newName = () => (this._q('[data-do="newname"]') || {}).value || "";
    on('[data-do="rename"]', "click", () => {
      const name = newName().trim();
      if (!name || name === d.name) return;
      this._run(t.saved, async () => { await this._call("edit_playlist", { playlist: d.id, name }, true); await this._load(d.id); });
    });
    on('[data-do="duplicate"]', "click", () => {
      const name = newName() && newName() !== d.name ? newName() : `${d.name} (${t.copyOf})`;
      this._run(t.saved, async () => {
        const r = await this._call("duplicate_playlist", { playlist: d.id, name }, true);
        await this._load(r && r.id);
      });
    });
    on('[data-do="create"]', "click", () => {
      const name = newName() && newName() !== d.name ? newName() : t.newPlaylist;
      this._run(t.saved, async () => {
        const r = await this._call("create_playlist", { name }, true);
        await this._load(r && r.id);
      });
    });
    on('[data-do="setmusic"]', "click", () => {
      const music = this._q('[data-do="music"]').value;
      this._run(t.saved, async () => { await this._call("edit_playlist", { playlist: d.id, background_music: music }, true); await this._load(d.id); });
    });
    on('[data-do="delete"]', "click", () => {
      if (!confirm(t.confirmDelete.replace("%s", d.name))) return;
      this._run(t.saved, async () => { await this._call("delete_playlist", { playlist: d.id }, true); await this._load(); });
    });

    // automations
    const autos = (this._lib && this._lib.automations) || [];
    const byId = (id) => autos.find((x) => x.id === id);
    const search = root.querySelector("[data-a-query]");
    if (search) {
      search.addEventListener("input", () => { this._aQuery = search.value; this._aFocus = search.selectionStart; this._render(); });
      if (this._aFocus != null) { search.focus(); search.setSelectionRange(this._aFocus, this._aFocus); this._aFocus = null; }
    }
    on("[data-a-open]", "click", (el, ev) => {
      if (ev.target.closest("[data-stop]")) return;
      this._openAuto(byId(el.dataset.aOpen));
      this._render();
    });
    on("[data-a-toggle]", "change", (el) => {
      const a = byId(el.dataset.aToggle);
      const enabled = el.checked;
      this._run(enabled ? t.switchedOn : t.switchedOff, async () => {
        await this._call("edit_automation", { automation: a.id, enabled }, true);
        await this._load(d && d.id);
      });
    });
    const e = this._aEdit;
    const cur = this._aOpen && byId(this._aOpen);
    on('[data-ae="time"]', "input", (el) => { e.time = el.value; });
    on('[data-ae="date"]', "input", (el) => { e.date = el.value; });
    on('[data-ae="content"]', "change", (el) => { e.content = el.value; });
    on("[data-ae-day]", "click", (el) => {
      const k = el.dataset.aeDay;
      e.days = e.days.includes(k) ? e.days.filter((x) => x !== k) : DAYS.filter((x) => x === k || e.days.includes(x));
      this._render();
    });
    on("[data-ae-preset]", "click", (el) => { e.days = el.dataset.aePreset.split(","); this._render(); });
    on("[data-a-cancel]", "click", () => { this._aOpen = null; this._aEdit = null; this._render(); });
    on("[data-a-save]", "click", () => {
      const a = cur;
      const s = (a.schedules || [])[0];
      const data = { automation: a.id };
      if (s) {
        if (e.time && e.time.slice(0, 5) !== String(s.time || "").slice(0, 5)) data.time = e.time.length === 5 ? e.time + ":00" : e.time;
        if (s.date && e.date && e.date !== s.date) data.date = e.date;
        if (!s.date && DAYS.filter((k) => e.days.includes(k)).join() !== DAYS.filter((k) => (s.days || []).includes(k)).join()) data.days = e.days;
      }
      if (e.content === "__off") data.screen_off = true;
      else if (e.content) data.content = e.content;
      if (Object.keys(data).length === 1) { this._aOpen = null; this._aEdit = null; this._render(); return; }
      this._run(t.saved, async () => {
        await this._call("edit_automation", data, true);
        this._aOpen = null; this._aEdit = null;
        await this._load(d && d.id);
      });
    });
    on("[data-a-run]", "click", () => this._run(t.saved, () => this._call("run_automation", { automation: cur.id }, true)));
    on("[data-a-del]", "click", () => {
      if (!confirm(t.confirmDelete.replace("%s", cur.name))) return;
      this._run(t.saved, async () => {
        await this._call("delete_automation", { automation: cur.id }, true);
        this._aOpen = null; this._aEdit = null;
        await this._load(d && d.id);
      });
    });

    // media
    on('[data-do="query"]', "change", (el) => { this._query = el.value; this._render(); });
    on('[data-do="upload"]', "click", () => {
      const file = this._q('[data-do="file"]').value.trim();
      if (!file) return;
      const data = { file };
      const folder = this._q('[data-do="upfolder"]').value;
      const playlist = this._q('[data-do="upplaylist"]').value;
      if (folder) data.folder = folder;
      if (playlist) data.playlist = playlist;
      this._run(t.saved, async () => { await this._call("upload_media", data, true); await this._load(d && d.id); });
    });
    on("[data-m-rename]", "click", (el) => {
      const m = this._mediaById(el.dataset.mRename);
      const name = prompt(t.rename, m.name);
      if (!name || name === m.name) return;
      this._run(t.saved, async () => { await this._call("rename_media", { media: m.id, name }, true); await this._load(d && d.id); });
    });
    on("[data-m-del]", "click", (el) => {
      const m = this._mediaById(el.dataset.mDel);
      if (!confirm(t.confirmDelete.replace("%s", m.name))) return;
      this._run(t.saved, async () => { await this._call("delete_media", { media: m.id }, true); await this._load(d && d.id); });
    });
  }
}

if (!customElements.get("unifi-connect-editor-card")) {
  customElements.define("unifi-connect-editor-card", UnifiConnectEditorCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "unifi-connect-editor-card",
    name: "UniFi Connect editor (unofficial)",
    description: "Edit Connect playlists, automations and media: slide durations, order, sound, schedules.",
  });
}
