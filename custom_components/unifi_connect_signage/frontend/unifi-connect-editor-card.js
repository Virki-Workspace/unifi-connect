/*
 * UniFi Connect Signage (unofficial) - editor card.
 * Edit playlists (slide durations, order, sound, adding and removing slides), automations (on/off, time, days or
 * date, what they show) and the media library from a Home Assistant dashboard.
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

  _automations() {
    const t = this._t;
    return (this._lib.automations || []).map((a, i) => {
      const s = (a.schedules || [])[0];
      const days = s && s.days ? s.days : [];
      const when = !s ? `<span class="muted">${esc(t.byHand)}</span>` : `
        <label>${esc(t.time)} <input type="time" data-a-time="${i}" value="${esc(s.time)}"></label>
        ${s.date ? `<label>${esc(t.date)} <input type="date" data-a-date="${i}" value="${esc(s.date)}"></label>` : `
          <span class="days">${DAYS.map((k, n) => `<label><input type="checkbox" data-a-day="${i}" value="${k}" ${days.includes(k) ? "checked" : ""}>${esc(t.dayNames[n])}</label>`).join("")}</span>`}`;
      return `<div class="row">
        <label><input type="checkbox" data-a-on="${i}" ${a.enabled ? "checked" : ""}> ${esc(t.enabled)}</label>
        <span class="grow"><b>${esc(a.name)}</b><br><span class="muted">${esc(t.shows)}: ${esc((a.shows || []).join(", ") || t.none)} · ${esc(t.screens)}: ${(a.screens || []).length}</span></span>
        ${when}
        <select data-a-content="${i}">${this._contentOptions((a.shows || []).join(", "))}</select>
        <button class="act main" data-a-save="${i}">${esc(t.save)}</button>
        <button class="act" data-a-run="${i}">${esc(t.runNow)}</button>
        <button class="act" data-a-del="${i}">✕</button>
      </div>`;
    }).join("") || `<div class="muted">${esc(t.none)}</div>`;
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
    on("[data-a-save]", "click", (el) => {
      const i = +el.dataset.aSave;
      const a = autos[i];
      const data = { automation: a.id, enabled: root.querySelector(`[data-a-on="${i}"]`).checked };
      const time = root.querySelector(`[data-a-time="${i}"]`);
      if (time && time.value) data.time = time.value.length === 5 ? time.value + ":00" : time.value;
      const date = root.querySelector(`[data-a-date="${i}"]`);
      if (date && date.value) data.date = date.value;
      const days = [...root.querySelectorAll(`[data-a-day="${i}"]`)];
      if (days.length) {
        const picked = days.filter((x) => x.checked).map((x) => x.value);
        const was = ((a.schedules || [])[0] || {}).days || [];
        if (picked.join() !== was.join()) data.days = picked;
      }
      const content = root.querySelector(`[data-a-content="${i}"]`).value;
      if (content === "__off") data.screen_off = true;
      else if (content) data.content = content;
      this._run(t.saved, async () => { await this._call("edit_automation", data, true); await this._load(d && d.id); });
    });
    on("[data-a-run]", "click", (el) => this._run(t.saved, () => this._call("run_automation", { automation: autos[+el.dataset.aRun].id }, true)));
    on("[data-a-del]", "click", (el) => {
      const a = autos[+el.dataset.aDel];
      if (!confirm(t.confirmDelete.replace("%s", a.name))) return;
      this._run(t.saved, async () => { await this._call("delete_automation", { automation: a.id }, true); await this._load(d && d.id); });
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
