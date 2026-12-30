/*
 * OpenDisplay Gallery card
 * Manage what your OpenDisplay e-paper screens show: Now Showing, playlists,
 * uploads, the media library, per-image settings and schedules.
 */

const DOMAIN = "opendisplay_gallery";
const API = "/api/opendisplay_gallery";
const CARD_VERSION = "0.7.1";

const FIT_LABELS = {
  cover: "Crop to fill",
  contain: "Fit with borders",
  stretch: "Stretch",
  crop: "Centre, no scaling",
};
const DITHER_LABELS = {
  burkes: "Burkes (default)",
  floyd_steinberg: "Floyd–Steinberg",
  atkinson: "Atkinson",
  stucki: "Stucki",
  sierra: "Sierra",
  sierra_lite: "Sierra Lite",
  jarvis_judice_ninke: "Jarvis–Judice–Ninke",
  ordered: "Ordered",
  none: "None",
};
const SCHEME_LABELS = {
  MONO: "Black & white",
  BWR: "Black, white & red",
  BWY: "Black, white & yellow",
  BWRY: "4-colour (black, white, red, yellow)",
  BWGBRY: "6-colour (Spectra 6)",
  GRAYSCALE_4: "4-level greyscale",
  GRAYSCALE_16: "16-level greyscale",
  SEVEN_COLOR: "7-colour (ACeP)",
};
const DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const INTERVAL_PRESETS = [
  [0, "Manual only"],
  [5, "5 minutes"],
  [15, "15 minutes"],
  [30, "30 minutes"],
  [60, "1 hour"],
  [120, "2 hours"],
  [240, "4 hours"],
  [360, "6 hours"],
  [720, "12 hours"],
  [1440, "1 day"],
  [10080, "1 week"],
];

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const DASHBOARD_PREFIX = `${DOMAIN}://dashboard/`;
const isDashboard = (mcid) => String(mcid || "").startsWith(DASHBOARD_PREFIX);
const dashboardPath = (mcid) => String(mcid || "").slice(DASHBOARD_PREFIX.length);

const AI_PREFIX = `${DOMAIN}://ai/`;
const isAi = (mcid) => String(mcid || "").startsWith(AI_PREFIX);
// The e-paper look's settings (ranges and defaults come from the integration).
const OPTIMISE_GROUPS = [
  ["Tone", [
    ["lift", "Brightness lift", 0.05, "Automatic picks it from the photo's brightness. 1 = none; 2.8 suits a very dark photo."],
    ["midtones", "Midtones", 0.01, "Lower is brighter; 1 = none."],
    ["local_contrast", "Local contrast", 0.01, "0 = none."],
    ["sharpen", "Sharpening", 0.05, "0 = none."],
  ]],
  ["Colour", [
    ["keep_yellow", "Yellow in highlights", 0.01, "Lower stops pale areas turning yellow; 1 = unchanged."],
    ["keep_red", "Red in highlights", 0.01, "1 = unchanged."],
    ["red_shift", "Pinks & purples to red", 0.05, "Moves burgundy, pink and purple towards the red ink; 0 = off."],
  ]],
  ["Levels", [
    ["black_point", "Black point", 0.01, "Lightness that becomes black."],
    ["white_point", "White point", 0.01, "Lightness that becomes white."],
  ]],
];
const optimiseParam = (o, names) => (o ? names.map((n) => Number(o[n])).join(",") : "off");
const focusParam = (f) => (f ? `${f[0]},${f[1]}` : "");
const RESTYLE_PRESETS = [
  ["Edwardian Christmas", "Restyle this photo as a hand-painted Edwardian Christmas card: rich festive reds and greens, warm candlelight, snow, holly and period clothing, with an ornate border."],
  ["Watercolour", "Repaint this photo as a loose watercolour painting with bold washes of colour and clean white paper showing through."],
  ["Travel poster", "Redraw this photo as a vintage 1930s travel poster: flat bold colours, strong outlines and simple shapes."],
  ["Pop art", "Turn this photo into bright pop art in the style of a comic book, with thick black outlines and flat primary colours."],
  ["Storybook", "Redraw this photo as a charming children's storybook illustration with soft shapes and cheerful colours."],
];
const AI_IDEAS = [
  "A cosy cottage in a snowy forest at dusk, warm light in the windows",
  "A lighthouse on a rocky coast under a dramatic sky, vintage poster style",
  "A colourful still life of fruit and flowers in the style of Matisse",
  "A {{ now().strftime('%B') }} scene in an English country garden, the weather is {{ states('weather.home') }}",
];

const isImageItem = (item) =>
  item.media_class === "image" || String(item.media_content_type || "").startsWith("image/");

function formatInterval(minutes) {
  const preset = INTERVAL_PRESETS.find(([m]) => m === minutes);
  if (preset) return preset[1];
  if (minutes % 1440 === 0) return `${minutes / 1440} days`;
  if (minutes % 60 === 0) return `${minutes / 60} hours`;
  return `${minutes} minutes`;
}

function relativeTime(iso) {
  if (!iso) return "";
  const diff = Math.round((new Date(iso).getTime() - Date.now()) / 1000);
  const abs = Math.abs(diff);
  let text;
  const minutes = Math.round(abs / 60); // rounded once, so 59.5 minutes never shows as "60 min"
  if (abs < 45) text = "less than a minute";
  else if (minutes < 60) text = `${minutes} min`;
  else if (minutes < 1440) {
    const h = Math.floor(minutes / 60);
    const m = minutes % 60;
    text = m ? `${h} h ${m} min` : `${h} h`;
  } else {
    const days = Math.round(minutes / 1440);
    text = `${days} day${days === 1 ? "" : "s"}`;
  }
  return diff >= 0 ? `in ${text}` : `${text} ago`;
}

class OpenDisplayGalleryCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._state = null;
    this._ui = { screenId: null, tab: "playlist", editPlaylistId: null };
    this._dialog = null;
    this._blobCache = new Map();
    this._pendingRender = false;
    this._dragId = null;
  }

  // ------------------------------------------------------------------ HA API

  static getConfigElement() {
    return document.createElement("opendisplay-gallery-card-editor");
  }

  static getStubConfig() {
    return {};
  }

  setConfig(config) {
    this._config = { show_tabs: true, show_battery: true, upright_preview: true, ...config };
    if (config.device_id) this._ui.screenId = config.device_id;
    this._render();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first || (!this._unsub && this.isConnected)) this._subscribe();
    // Battery comes from another integration's sensor: redraw when it changes.
    const battery = this._battery(this._screen);
    const key = battery ? `${battery.entityId}|${battery.state}|${battery.voltage}` : "";
    if (key !== this._batteryKey) {
      this._batteryKey = key;
      if (!first && this._state) this._render();
    }
  }

  getCardSize() {
    return 10;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  connectedCallback() {
    if (this._hass && !this._unsub) this._subscribe();
    this._ticker = setInterval(() => this._updateCountdown(), 30000);
  }

  disconnectedCallback() {
    clearInterval(this._ticker);
    if (this._unsub) {
      this._unsub.then((unsub) => unsub()).catch(() => {});
      this._unsub = null;
    }
  }

  _subscribe() {
    if (!this._hass || this._unsub) return;
    this._unsub = this._hass.connection
      .subscribeMessage((state) => this._onState(state), { type: `${DOMAIN}/subscribe` })
      .catch((err) => {
        this._error = err.message || String(err);
        this._unsub = null;
        this._render();
      });
  }

  _onState(state) {
    this._state = state;
    this._error = null;
    const ids = state.screens.map((s) => s.device_id);
    if (!this._ui.screenId || !ids.includes(this._ui.screenId)) this._ui.screenId = ids[0] || null;
    if (this._ui.editPlaylistId && !state.playlists.some((p) => p.id === this._ui.editPlaylistId)) {
      this._ui.editPlaylistId = null;
    }
    this._render();
    if (this._dialog) this._renderDialogSoon();
  }

  /** Re-render the dialog, but not while someone is typing or dragging a slider in it. */
  _renderDialogSoon() {
    if (this._dialog?.type === "ai") return; // has its own state; nothing from the server to show
    const active = this.shadowRoot.activeElement;
    if (active && active.closest?.(".dialog-host") && ["INPUT", "TEXTAREA"].includes(active.tagName)) {
      if (!this._dialogPending) {
        this._dialogPending = true;
        active.addEventListener("focusout", (ev) => {
          this._dialogPending = false;
          // Moving to a button in the dialog: re-rendering now would swallow its
          // click. Its action updates the dialog anyway.
          if (ev.relatedTarget?.closest?.(".dialog-host")) return;
          if (this._dialog) this._renderDialog();
        }, { once: true });
      }
      return;
    }
    this._renderDialog();
  }

  // ---------------------------------------------------------------- helpers

  get _screen() {
    return this._state?.screens.find((s) => s.device_id === this._ui.screenId) || null;
  }

  _playlist(id) {
    return this._state?.playlists.find((p) => p.id === id) || null;
  }

  get _editPlaylist() {
    return this._playlist(this._ui.editPlaylistId) || this._playlist(this._screen?.playlist_id) || this._state?.playlists[0] || null;
  }

  /** Battery level of a screen, from the OpenDisplay battery sensor (or the configured override). */
  _battery(screen) {
    if (!screen || this._config?.show_battery === false || !this._hass) return null;
    const override = this._config.battery_entity && (this._config.device_id === screen.device_id || this._state?.screens.length === 1);
    const entityId = override ? this._config.battery_entity : screen.battery_entity_id;
    if (!entityId) return null;
    const stateObj = this._hass.states[entityId];
    const level = stateObj ? Number.parseFloat(stateObj.state) : Number.NaN;
    const voltageObj = screen.battery_voltage_entity_id ? this._hass.states[screen.battery_voltage_entity_id] : null;
    const voltage = voltageObj && !Number.isNaN(Number.parseFloat(voltageObj.state))
      ? `${voltageObj.state} ${voltageObj.attributes.unit_of_measurement || "V"}`
      : null;
    return { entityId, state: stateObj?.state, level: Number.isNaN(level) ? null : Math.round(level), voltage };
  }

  _batteryIcon(level) {
    if (level === null) return "mdi:battery-unknown";
    if (level <= 10) return "mdi:battery-alert-variant-outline";
    if (level >= 95) return "mdi:battery";
    return `mdi:battery-${Math.round(level / 10) * 10}`;
  }

  _batteryHtml(screen) {
    const b = this._battery(screen);
    if (!b) return "";
    const level = b.level === null ? "–" : `${b.level}%`;
    const tone = b.level === null ? "" : b.level <= 15 ? "low" : b.level <= 30 ? "warn" : "";
    const title = `Battery ${b.level === null ? "unavailable" : level}${b.voltage ? ` (${b.voltage})` : ""}`;
    return `<button class="battery ${tone}" data-action="more-info" data-entity="${esc(b.entityId)}" title="${esc(title)}">
      <ha-icon icon="${this._batteryIcon(b.level)}"></ha-icon>${level}</button>`;
  }

  _imageSettings(mcid) {
    return { fit: "cover", rotation: 0, dither_mode: null, optimise: null, focus: null, ...(this._state?.images?.[mcid] || {}) };
  }

  /** Previews are turned back by the image's own rotation, so it shows the right way up. */
  get _upright() {
    return this._config.upright_preview !== false;
  }

  /** Aspect ratio of a preview frame: the screen as hung, turned with an upright image. */
  _previewAspect(screen, imageRotation = 0) {
    if (!screen.width || !screen.height) return "5 / 3";
    let turned = [90, 270].includes(Number(screen.settings.rotation));
    if (this._upright && (((Number(imageRotation) % 360) + 360) % 180) === 90) turned = !turned;
    return turned ? `${screen.height} / ${screen.width}` : `${screen.width} / ${screen.height}`;
  }

  /** Names of the e-paper look's settings, in the order the preview URL uses. */
  get _optimiseNames() {
    return Object.keys(this._state?.options?.optimise || {});
  }

  get _optimiseDefaults() {
    return Object.fromEntries(Object.entries(this._state?.options?.optimise || {}).map(([n, [def]]) => [n, def]));
  }

  async _ws(type, data = {}) {
    try {
      return await this._hass.callWS({ type: `${DOMAIN}/${type}`, ...data });
    } catch (err) {
      this._toast(err.message || String(err));
      throw err;
    }
  }

  _toast(message) {
    this.dispatchEvent(new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }));
  }

  _thumbUrl(mcid, size = 256) {
    const bust = isAi(mcid) ? `&t=${encodeURIComponent(this._aiStamp(mcid))}` : "";
    return `${API}/thumbnail?media_content_id=${encodeURIComponent(mcid)}&size=${size}${bust}`;
  }

  /** Changes whenever an AI prompt item makes a new image, so its thumbnail reloads. */
  _aiStamp(mcid) {
    const shown = (this._state?.screens || [])
      .map((s) => s.current)
      .filter((c) => c?.media_content_id === mcid)
      .map((c) => c.shown_at)
      .sort();
    return shown.pop() || "";
  }

  get _aiEntities() {
    return this._state?.ai?.entities || [];
  }

  _previewUrl(deviceId, mcid, params = {}) {
    const query = new URLSearchParams({ device_id: deviceId, media_content_id: mcid });
    for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && (v !== "" || k === "tone_compression")) query.set(k, v);
    query.set("cv", CARD_VERSION); // a new version never reuses a cached preview
    return `${API}/preview?${query}`;
  }

  /** Images from our API need auth headers, so fetch them as blobs. */
  async _loadImage(img) {
    const src = img.dataset.src;
    if (!src) return;
    if (src.startsWith("http") || src.startsWith("data:")) {
      img.src = src;
      return;
    }
    let entry = this._blobCache.get(src);
    if (!entry) {
      entry = this._hass
        .fetchWithAuth(src)
        .then((resp) => {
          if (!resp.ok) throw new Error(resp.status);
          return resp.blob();
        })
        .then((blob) => URL.createObjectURL(blob));
      this._blobCache.set(src, entry);
      if (this._blobCache.size > 600) {
        const [oldKey, oldVal] = this._blobCache.entries().next().value;
        this._blobCache.delete(oldKey);
        oldVal.then((u) => URL.revokeObjectURL(u)).catch(() => {});
      }
    }
    try {
      const url = await entry;
      if (img.dataset.src === src) {
        img.src = url;
        img.classList.add("loaded");
      }
    } catch (_err) {
      this._blobCache.delete(src);
      img.classList.add("broken");
    }
  }

  _hydrateImages(root) {
    root.querySelectorAll("img[data-src]").forEach((img) => {
      if (img.dataset.loadedSrc === img.dataset.src) return;
      img.dataset.loadedSrc = img.dataset.src;
      this._loadImage(img);
    });
  }

  // ----------------------------------------------------------------- render

  _render() {
    if (!this._config) return;
    const active = this.shadowRoot.activeElement;
    if (active && active.closest?.(".main") && ["INPUT", "TEXTAREA"].includes(active.tagName)) {
      // Don't disturb someone typing; render when they leave the field.
      if (!this._pendingRender) {
        this._pendingRender = true;
        active.addEventListener("blur", () => {
          this._pendingRender = false;
          this._render();
        }, { once: true });
      }
      return;
    }
    if (!this.shadowRoot.querySelector("ha-card")) {
      this.shadowRoot.innerHTML = `<style>${STYLES}</style><ha-card><div class="main"></div></ha-card><div class="dialog-host"></div>`;
      this._bindEvents();
    }
    const main = this.shadowRoot.querySelector(".main");
    main.innerHTML = this._mainHtml();
    this._hydrateImages(main);
  }

  _mainHtml() {
    const title = this._config.title ?? "OpenDisplay Gallery";
    if (this._error) {
      return `<div class="header"><h1>${esc(title)}</h1></div><div class="empty error">${esc(this._error)}<br><small>Is the OpenDisplay Gallery integration set up?</small></div>`;
    }
    if (!this._state) return `<div class="header"><h1>${esc(title)}</h1></div><div class="empty"><div class="spinner"></div></div>`;
    const screens = this._state.screens;
    if (!screens.length) {
      return `<div class="header"><h1>${esc(title)}</h1></div><div class="empty">No OpenDisplay screens found.<br><small>Add your screen with the OpenDisplay integration first.</small></div>`;
    }
    const screen = this._screen;
    const showTabs = !this._config.device_id && screens.length > 1;
    // After an update, a browser that hasn't reloaded still runs the old card.
    const outdated = this._state.version && this._state.version !== CARD_VERSION
      ? `<div class="status error"><ha-icon icon="mdi:refresh"></ha-icon><span>OpenDisplay Gallery was updated to ${esc(this._state.version)}. Reload this page to use the new card (this one is ${CARD_VERSION}).</span>
          <button class="btn" data-action="reload">Reload</button></div>`
      : "";
    return `${outdated}
      <div class="header">
        <h1>${esc(title)}</h1>
        ${showTabs ? `<div class="screen-tabs">${screens
          .map((s) => `<button class="chip ${s.device_id === screen.device_id ? "on" : ""}" data-action="screen" data-id="${s.device_id}">
              <ha-icon icon="mdi:monitor"></ha-icon>${esc(s.name)}</button>`)
          .join("")}</div>` : ""}
      </div>
      ${this._nowShowingHtml(screen)}
      ${this._config.show_tabs !== false ? this._tabsHtml(screen) : ""}`;
  }

  _nowShowingHtml(screen) {
    const playlist = this._playlist(screen.playlist_id);
    const shown = screen.pending || screen.current;
    let preview = `<div class="placeholder"><ha-icon icon="mdi:image-off-outline"></ha-icon><span>Nothing shown yet</span></div>`;
    let imageRotation = 0;
    if (shown) {
      let params;
      if (shown.applied) {
        // Exactly what was sent, even if the image's settings changed since.
        const a = shown.applied;
        imageRotation = Number(a.rotation) - Number(a.mount_rotation ?? screen.settings.rotation);
        params = { fit: a.fit, rotation_total: a.rotation, mount_rotation: a.mount_rotation ?? "", dither_mode: a.dither_mode, tone_compression: a.tone_compression ?? "", ...("optimise" in a ? { optimise: optimiseParam(a.optimise, this._optimiseNames), focus: focusParam(a.focus) } : {}) };
      } else {
        const settings = this._imageSettings(shown.media_content_id);
        params = { v: [settings.fit, settings.rotation, settings.dither_mode, screen.settings.rotation, screen.settings.dither_mode, screen.settings.tone_compression, optimiseParam(settings.optimise, this._optimiseNames), focusParam(settings.focus)].join("|") };
        if (shown.fit) params.fit = shown.fit;
        if (shown.rotation !== undefined && shown.rotation !== null) params.rotation = shown.rotation;
        imageRotation = Number(params.rotation ?? settings.rotation);
      }
      if (this._upright) params.upright = 1;
      let mcid = shown.media_content_id;
      if (shown.rendered_media_content_id) {
        // A dashboard page or AI image: show the one that was sent, not a new one.
        mcid = shown.rendered_media_content_id;
        params.shown = shown.shown_at;
      }
      preview = `<img class="screen-img" data-src="${esc(this._previewUrl(screen.device_id, mcid, params))}" alt="">`;
    }
    const aspect = this._previewAspect(screen, imageRotation);
    let status = "";
    if (screen.status === "uploading") {
      const what = esc(screen.pending?.title || "image");
      const text = screen.stage === "generating" ? `Generating ${what} with AI…`
        : screen.stage === "rendering" ? `Rendering ${what}…`
        : `Sending ${what} to the screen…`;
      status = `<div class="status uploading"><div class="spinner small"></div>${text}</div>`;
    } else if (screen.status === "error") {
      status = `<div class="status error"><ha-icon icon="mdi:alert-circle-outline"></ha-icon><span>${esc(screen.error || "Upload failed")}</span>
        <button class="link" data-action="refresh">Try again</button></div>`;
    } else if (!screen.available) {
      status = `<div class="status warn"><ha-icon icon="mdi:bluetooth-off"></ha-icon>Screen is not connected to Home Assistant right now.</div>`;
    }
    const pos = screen.position && screen.position.total ? `${screen.position.index || "–"} of ${screen.position.total}` : "";
    const next = screen.next_change && screen.auto_advance && playlist?.interval
      ? `<span class="countdown" data-time="${esc(screen.next_change)}">Next ${relativeTime(screen.next_change)}</span>`
      : "";
    return `
      <div class="now-showing">
        <div class="frame-wrap"><div class="frame ${screen.status === "uploading" ? "busy" : ""}" style="aspect-ratio:${aspect};--ar:calc(${aspect})">${preview}</div></div>
        <div class="now-info">
          <div class="label">Now showing</div>
          <div class="title">${esc(screen.current?.title || "—")}${isAi(screen.current?.media_content_id) && screen.current?.rendered_media_content_id
            ? ` <button class="link small" data-action="ai-keep" title="Save this AI image so it can be shown again"><ha-icon icon="mdi:content-save-outline"></ha-icon>Keep</button>` : ""}</div>
          <div class="meta">${this._batteryHtml(screen)}${pos ? `<span>${pos}</span>` : ""}${next}</div>
          <label class="field">
            <span>Playlist</span>
            <select data-action="set-playlist">
              <option value="" ${!playlist ? "selected" : ""}>— None —</option>
              ${this._state.playlists.map((p) => `<option value="${p.id}" ${p.id === screen.playlist_id ? "selected" : ""}>${esc(p.name)} (${p.items.length})</option>`).join("")}
            </select>
          </label>
          <div class="controls">
            <button class="icon-btn" title="Previous image" data-action="step" data-delta="-1" ${!playlist ? "disabled" : ""}><ha-icon icon="mdi:skip-previous"></ha-icon></button>
            <button class="icon-btn" title="Send again" data-action="refresh"><ha-icon icon="mdi:refresh"></ha-icon></button>
            <button class="icon-btn" title="Next image" data-action="step" data-delta="1" ${!playlist ? "disabled" : ""}><ha-icon icon="mdi:skip-next"></ha-icon></button>
            <button class="toggle ${screen.auto_advance ? "on" : ""}" data-action="auto-advance" title="Rotate images automatically">
              <ha-icon icon="${screen.auto_advance ? "mdi:play-circle" : "mdi:pause-circle"}"></ha-icon>
              ${screen.auto_advance ? (playlist?.interval ? `Every ${formatInterval(playlist.interval)}` : "Auto (manual playlist)") : "Paused"}
            </button>
          </div>
          ${status}
        </div>
      </div>`;
  }

  _tabsHtml(screen) {
    const tabs = [
      ["playlist", "mdi:image-multiple", "Images"],
      ["playlists", "mdi:playlist-edit", "Playlists"],
      ["schedule", "mdi:calendar-clock", "Schedule"],
      ["screen", "mdi:cog", "Screen"],
    ];
    let body = "";
    if (this._ui.tab === "playlist") body = this._imagesTabHtml(screen);
    else if (this._ui.tab === "playlists") body = this._playlistsTabHtml(screen);
    else if (this._ui.tab === "schedule") body = this._scheduleTabHtml(screen);
    else body = this._screenTabHtml(screen);
    return `
      <div class="tabs">${tabs
        .map(([id, icon, label]) => `<button class="tab ${this._ui.tab === id ? "on" : ""}" data-action="tab" data-tab="${id}"><ha-icon icon="${icon}"></ha-icon><span>${label}</span></button>`)
        .join("")}</div>
      <div class="tab-body">${body}</div>`;
  }

  _imagesTabHtml(screen) {
    const playlist = this._editPlaylist;
    if (!playlist) {
      return `<div class="empty">No playlists yet. <button class="btn primary" data-action="new-playlist">Create one</button></div>`;
    }
    const isActive = playlist.id === screen.playlist_id;
    const currentId = isActive ? screen.current?.item_id : null;
    const items = playlist.items
      .map((item, index) => `
        <div class="tile ${item.id === currentId ? "current" : ""} ${isDashboard(item.media_content_id) ? "page" : ""} ${isAi(item.media_content_id) ? "ai" : ""}" draggable="true" data-item="${item.id}">
          ${isDashboard(item.media_content_id)
            ? `<div class="page-tile"><ha-icon icon="mdi:view-dashboard-outline"></ha-icon><span>${esc(dashboardPath(item.media_content_id))}</span></div>`
            : isAi(item.media_content_id)
              ? `<div class="page-tile ai-tile"><ha-icon icon="mdi:creation"></ha-icon><span>${esc(item.prompt)}</span></div>
                 <img class="over" data-src="${esc(this._thumbUrl(item.media_content_id))}" alt="" draggable="false">`
              : `<img data-src="${esc(this._thumbUrl(item.media_content_id))}" alt="" draggable="false">`}
          <span class="badge">${index + 1}</span>
          ${isAi(item.media_content_id) ? `<span class="ai-badge" title="A new AI image each time"><ha-icon icon="mdi:creation"></ha-icon></span>` : ""}
          ${this._imageSettings(item.media_content_id).optimise ? `<span class="adj-badge" title="Optimised for e-paper"><ha-icon icon="mdi:auto-fix"></ha-icon></span>` : ""}
          ${item.id === currentId ? `<span class="live"><ha-icon icon="mdi:monitor-eye"></ha-icon></span>` : ""}
          <div class="tile-bar">
            <span class="tile-title" title="${esc(item.title)}">${esc(item.title)}</span>
            <button class="mini" title="Show now" data-action="show-item" data-item="${item.id}"><ha-icon icon="mdi:monitor-arrow-down"></ha-icon></button>
            <button class="mini" title="${isDashboard(item.media_content_id) ? "Page settings" : "Image settings"}" data-action="edit-item" data-item="${item.id}"><ha-icon icon="mdi:tune-variant"></ha-icon></button>
          </div>
        </div>`)
      .join("");
    return `
      <div class="row wrap">
        <label class="field grow">
          <span>Editing playlist ${isActive ? `<em class="pill">Now showing</em>` : ""}</span>
          <select data-action="edit-playlist">
            ${this._state.playlists.map((p) => `<option value="${p.id}" ${p.id === playlist.id ? "selected" : ""}>${esc(p.name)}${p.id === screen.playlist_id ? " ★" : ""}</option>`).join("")}
          </select>
        </label>
        <label class="field">
          <span>Change every</span>
          <select data-action="interval" data-playlist="${playlist.id}">
            ${this._intervalOptions(playlist.interval)}
          </select>
        </label>
        <button class="toggle ${playlist.shuffle ? "on" : ""}" data-action="shuffle" data-playlist="${playlist.id}"><ha-icon icon="mdi:shuffle-variant"></ha-icon>Shuffle</button>
      </div>
      <div class="row">
        <button class="btn primary" data-action="upload"><ha-icon icon="mdi:upload"></ha-icon>Upload</button>
        <button class="btn" data-action="browse"><ha-icon icon="mdi:folder-multiple-image"></ha-icon>Media library</button>
        <button class="btn" data-action="add-page"><ha-icon icon="mdi:view-dashboard-outline"></ha-icon>Dashboard page</button>
        <button class="btn" data-action="ai"><ha-icon icon="mdi:creation"></ha-icon>AI image</button>
        ${!isActive ? `<button class="btn" data-action="activate" data-playlist="${playlist.id}"><ha-icon icon="mdi:play"></ha-icon>Show this playlist</button>` : ""}
        <input type="file" accept="image/*" multiple hidden class="file-input">
      </div>
      ${this._uploading ? `<div class="status uploading"><div class="spinner small"></div>Uploading ${this._uploading} image${this._uploading > 1 ? "s" : ""}…</div>` : ""}
      ${this._epaperRowHtml(playlist)}
      ${playlist.items.length
        ? `<div class="grid" data-playlist="${playlist.id}">${items}</div><div class="hint">Drag images to reorder. Drop files here to upload.</div>`
        : `<div class="drop-empty" data-playlist="${playlist.id}"><ha-icon icon="mdi:image-plus"></ha-icon><div>This playlist is empty.</div><small>Upload images, drop files here, add from the media library, add dashboard pages or create images with AI.</small></div>`}`;
  }

  /** How many of the playlist's photos have the e-paper look, with buttons to change all. */
  _epaperRowHtml(playlist) {
    const photos = [...new Set(playlist.items.filter((i) => !isDashboard(i.media_content_id)).map((i) => i.media_content_id))];
    if (!photos.length) return "";
    const on = photos.filter((m) => this._imageSettings(m).optimise).length;
    return `
      <div class="row wrap epaper-row">
        <ha-icon icon="mdi:auto-fix"></ha-icon>
        <span>Optimised for e-paper: <b>${on}</b> of ${photos.length} photo${photos.length === 1 ? "" : "s"}</span>
        <span class="grow"></span>
        ${on < photos.length ? `<button class="btn" data-action="optimise-all" data-playlist="${playlist.id}">Optimise all</button>` : ""}
        ${on ? `<button class="btn" data-action="optimise-none" data-playlist="${playlist.id}">Turn off for all</button>` : ""}
      </div>`;
  }

  _intervalOptions(selected) {
    const presets = INTERVAL_PRESETS.some(([m]) => m === selected) ? INTERVAL_PRESETS : [...INTERVAL_PRESETS, [selected, formatInterval(selected)]].sort((a, b) => a[0] - b[0]);
    return presets.map(([m, label]) => `<option value="${m}" ${m === selected ? "selected" : ""}>${label}</option>`).join("");
  }

  _playlistsTabHtml(screen) {
    const usedBy = (id) => this._state.screens.filter((s) => s.playlist_id === id).map((s) => s.name);
    return `
      <div class="list">
        ${this._state.playlists
          .map((p) => {
            const users = usedBy(p.id);
            const cover = p.items[0];
            return `
            <div class="list-row">
              <div class="cover">${cover ? `<img data-src="${esc(this._thumbUrl(cover.media_content_id, 128))}" alt="">` : `<ha-icon icon="mdi:image-multiple-outline"></ha-icon>`}</div>
              <div class="grow">
                <div class="name">${esc(p.name)} ${p.id === screen.playlist_id ? `<em class="pill">Now showing</em>` : ""}</div>
                <div class="sub">${p.items.length} image${p.items.length === 1 ? "" : "s"} · ${p.interval ? `every ${formatInterval(p.interval)}` : "manual"}${p.shuffle ? " · shuffle" : ""}${users.length ? ` · on ${esc(users.join(", "))}` : ""}</div>
              </div>
              ${p.id !== screen.playlist_id ? `<button class="icon-btn" title="Show on ${esc(screen.name)}" data-action="activate" data-playlist="${p.id}"><ha-icon icon="mdi:play"></ha-icon></button>` : ""}
              <button class="icon-btn" title="Edit images" data-action="open-playlist" data-playlist="${p.id}"><ha-icon icon="mdi:image-edit-outline"></ha-icon></button>
              <button class="icon-btn" title="Rename" data-action="rename" data-playlist="${p.id}"><ha-icon icon="mdi:pencil"></ha-icon></button>
              <button class="icon-btn" title="Duplicate" data-action="duplicate" data-playlist="${p.id}"><ha-icon icon="mdi:content-copy"></ha-icon></button>
              <button class="icon-btn danger" title="Delete" data-action="delete-playlist" data-playlist="${p.id}"><ha-icon icon="mdi:delete-outline"></ha-icon></button>
            </div>`;
          })
          .join("")}
      </div>
      <div class="row">
        <button class="btn primary" data-action="new-playlist"><ha-icon icon="mdi:playlist-plus"></ha-icon>New playlist</button>
        <button class="btn" data-action="ai-playlist"><ha-icon icon="mdi:creation"></ha-icon>AI playlist</button>
      </div>`;
  }

  _scheduleTabHtml(screen) {
    const rules = screen.schedule || [];
    const playlistOptions = (selected) =>
      this._state.playlists.map((p) => `<option value="${p.id}" ${p.id === selected ? "selected" : ""}>${esc(p.name)}</option>`).join("");
    return `
      <p class="hint">Switch ${esc(screen.name)} to a playlist at set times. The playlist's current image is shown straight away.</p>
      <div class="list">
        ${rules.length ? rules
          .map((rule, index) => `
            <div class="rule ${rule.enabled === false ? "disabled" : ""}" data-rule="${index}">
              <input type="time" value="${esc(rule.time)}" data-action="rule-time" data-rule="${index}">
              <div class="days">${DAY_LABELS.map((d, i) => `<button class="day ${(rule.days || []).includes(i) ? "on" : ""}" data-action="rule-day" data-rule="${index}" data-day="${i}">${d[0]}<span>${d.slice(1)}</span></button>`).join("")}</div>
              <select data-action="rule-playlist" data-rule="${index}">${playlistOptions(rule.playlist_id)}</select>
              <button class="icon-btn" title="${rule.enabled === false ? "Enable" : "Disable"}" data-action="rule-toggle" data-rule="${index}"><ha-icon icon="${rule.enabled === false ? "mdi:toggle-switch-off-outline" : "mdi:toggle-switch"}"></ha-icon></button>
              <button class="icon-btn danger" title="Delete" data-action="rule-delete" data-rule="${index}"><ha-icon icon="mdi:delete-outline"></ha-icon></button>
            </div>`)
          .join("") : `<div class="empty small">No schedule rules.</div>`}
      </div>
      <div class="row"><button class="btn primary" data-action="rule-add" ${!this._state.playlists.length ? "disabled" : ""}><ha-icon icon="mdi:plus"></ha-icon>Add rule</button></div>`;
  }

  _screenTabHtml(screen) {
    const s = screen.settings;
    const opts = this._state.options;
    return `
      <div class="info-grid">
        <div><span>Model</span>${esc(screen.model || "—")}</div>
        <div><span>Resolution</span>${screen.width ? `${screen.width} × ${screen.height}` : "unknown (screen offline)"}</div>
        <div><span>Colours</span>${esc(SCHEME_LABELS[screen.color_scheme] || screen.color_scheme || "—")}</div>
        ${(() => {
          const b = this._battery(screen);
          return b ? `<div><span>Battery</span><button class="link plain" data-action="more-info" data-entity="${esc(b.entityId)}">${b.level === null ? "unavailable" : `${b.level}%`}${b.voltage ? ` · ${esc(b.voltage)}` : ""}</button></div>` : "";
        })()}
        <div><span>Last update</span>${screen.current?.shown_at ? esc(new Date(screen.current.shown_at).toLocaleString()) : "—"}</div>
      </div>
      <div class="settings">
        <label class="field"><span>Mounting rotation</span>
          <select data-action="screen-setting" data-key="rotation">
            ${opts.rotations.map((r) => `<option value="${r}" ${Number(s.rotation) === r ? "selected" : ""}>${r === 0 ? "Normal (0°)" : `${r}°`}</option>`).join("")}
          </select></label>
        <label class="field"><span>Dithering</span>
          <select data-action="screen-setting" data-key="dither_mode">
            ${opts.dither_modes.map((d) => `<option value="${d}" ${s.dither_mode === d ? "selected" : ""}>${DITHER_LABELS[d] || d}</option>`).join("")}
          </select></label>
        <label class="field"><span>Refresh</span>
          <select data-action="screen-setting" data-key="refresh_mode">
            ${opts.refresh_modes.map((r) => `<option value="${r}" ${s.refresh_mode === r ? "selected" : ""}>${r === "full" ? "Full (cleanest)" : "Fast (may ghost)"}</option>`).join("")}
          </select></label>
        <label class="field"><span>Tone compression: ${s.tone_compression ? `${s.tone_compression}%` : "off"}</span>
          <input type="range" min="0" max="100" step="5" value="${s.tone_compression ?? 0}" data-action="screen-setting" data-key="tone_compression" title="Lifts dark areas so detail survives on the limited e-paper palette"></label>
      </div>
      <p class="hint">Settings apply to the next image sent. Use <b>Send again</b> to apply them now. Each image can also have its own fit, rotation and dithering (click <ha-icon icon="mdi:tune-variant" class="inline"></ha-icon> on an image).</p>`;
  }

  _updateCountdown() {
    this.shadowRoot.querySelectorAll(".countdown").forEach((el) => {
      el.textContent = `Next ${relativeTime(el.dataset.time)}`;
    });
  }

  // ----------------------------------------------------------------- events

  _bindEvents() {
    const root = this.shadowRoot;
    root.addEventListener("click", (ev) => this._onClick(ev));
    root.addEventListener("change", (ev) => this._onChange(ev));
    // Drag & drop: reorder tiles, or drop files to upload.
    root.addEventListener("dragstart", (ev) => {
      const tile = ev.target.closest?.(".tile");
      if (!tile) return;
      this._dragId = tile.dataset.item;
      tile.classList.add("dragging");
      ev.dataTransfer.effectAllowed = "move";
      ev.dataTransfer.setData("text/plain", this._dragId);
    });
    root.addEventListener("dragend", () => {
      this._dragId = null;
      root.querySelectorAll(".dragging,.drop-before,.drop-after,.drop-files").forEach((el) => el.classList.remove("dragging", "drop-before", "drop-after", "drop-files"));
    });
    root.addEventListener("dragover", (ev) => {
      const grid = ev.target.closest?.(".grid, .drop-empty");
      if (!grid) return;
      ev.preventDefault();
      if (!this._dragId) {
        grid.classList.add("drop-files");
        return;
      }
      const tile = ev.target.closest(".tile");
      root.querySelectorAll(".drop-before,.drop-after").forEach((el) => el.classList.remove("drop-before", "drop-after"));
      if (tile && tile.dataset.item !== this._dragId) {
        const rect = tile.getBoundingClientRect();
        tile.classList.add(ev.clientX < rect.left + rect.width / 2 ? "drop-before" : "drop-after");
      }
    });
    root.addEventListener("dragleave", (ev) => {
      const grid = ev.target.closest?.(".grid, .drop-empty");
      if (grid && !grid.contains(ev.relatedTarget)) grid.classList.remove("drop-files");
    });
    root.addEventListener("drop", (ev) => {
      const grid = ev.target.closest?.(".grid, .drop-empty");
      if (!grid) return;
      ev.preventDefault();
      grid.classList.remove("drop-files");
      if (!this._dragId && ev.dataTransfer.files.length) {
        this._upload([...ev.dataTransfer.files], grid.dataset.playlist);
        return;
      }
      const tile = ev.target.closest(".tile");
      if (!tile || !this._dragId || tile.dataset.item === this._dragId) return;
      const playlist = this._playlist(grid.dataset.playlist);
      const ids = playlist.items.map((i) => i.id).filter((id) => id !== this._dragId);
      let index = ids.indexOf(tile.dataset.item);
      if (tile.classList.contains("drop-after")) index += 1;
      ids.splice(index, 0, this._dragId);
      // Optimistic update so the grid doesn't jump back.
      const byId = Object.fromEntries(playlist.items.map((i) => [i.id, i]));
      playlist.items = ids.map((id) => byId[id]);
      this._render();
      this._ws("playlist/reorder", { playlist_id: playlist.id, item_ids: ids });
    });
  }

  async _onClick(ev) {
    const el = ev.target.closest("[data-action]");
    if (!el || el.tagName === "SELECT" || el.tagName === "INPUT") return;
    const { action } = el.dataset;
    const screen = this._screen;
    const deviceId = screen?.device_id;
    switch (action) {
      case "reload":
        location.reload();
        break;
      case "screen":
        this._ui.screenId = el.dataset.id;
        this._ui.editPlaylistId = null;
        this._render();
        break;
      case "more-info":
        this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId: el.dataset.entity }, bubbles: true, composed: true }));
        break;
      case "tab":
        this._ui.tab = el.dataset.tab;
        this._render();
        break;
      case "step":
        await this._ws("screen/step", { device_id: deviceId, delta: Number(el.dataset.delta) });
        break;
      case "refresh":
        await this._ws("screen/refresh", { device_id: deviceId });
        break;
      case "auto-advance":
        await this._ws("screen/update", { device_id: deviceId, auto_advance: !screen.auto_advance });
        break;
      case "shuffle": {
        const p = this._playlist(el.dataset.playlist);
        await this._ws("playlist/update", { playlist_id: p.id, shuffle: !p.shuffle });
        break;
      }
      case "activate":
        await this._ws("screen/set_playlist", { device_id: deviceId, playlist_id: el.dataset.playlist, show: true });
        this._ui.editPlaylistId = el.dataset.playlist;
        break;
      case "open-playlist":
        this._ui.editPlaylistId = el.dataset.playlist;
        this._ui.tab = "playlist";
        this._render();
        break;
      case "show-item":
        ev.stopPropagation();
        await this._ws("screen/show", { device_id: deviceId, playlist_id: this._editPlaylist.id, item_id: el.dataset.item });
        break;
      case "edit-item":
        ev.stopPropagation();
        this._openImageDialog(this._editPlaylist.id, el.dataset.item);
        break;
      case "upload":
        this.shadowRoot.querySelector(".file-input")?.click();
        break;
      case "browse":
        this._openBrowser(this._editPlaylist.id);
        break;
      case "add-page":
        this._openPageDialog(this._editPlaylist.id);
        break;
      case "ai":
        this._openAiDialog({ playlistId: this._editPlaylist.id });
        break;
      case "ai-playlist":
        this._openAiDialog({ playlistId: "", mode: "prompt" });
        break;
      case "ai-keep": {
        const cur = screen.current;
        const kept = await this._ws("ai/keep", { media_content_id: cur.media_content_id, playlist_id: cur.playlist_id || null });
        this._toast(`Saved “${kept.title}”${cur.playlist_id ? " to the playlist" : " to the media library"}`);
        break;
      }
      case "new-playlist": {
        const name = await this._prompt("New playlist", "Name", "");
        if (!name) return;
        const playlist = await this._ws("playlist/create", { name, interval: 60 });
        this._ui.editPlaylistId = playlist.id;
        this._ui.tab = "playlist";
        this._render();
        break;
      }
      case "rename": {
        const p = this._playlist(el.dataset.playlist);
        const name = await this._prompt("Rename playlist", "Name", p.name);
        if (name && name !== p.name) await this._ws("playlist/update", { playlist_id: p.id, name });
        break;
      }
      case "duplicate": {
        const p = this._playlist(el.dataset.playlist);
        const name = await this._prompt("Duplicate playlist", "Name of the copy", `${p.name} copy`);
        if (name) await this._ws("playlist/create", { name, copy_from: p.id });
        break;
      }
      case "optimise-all":
        await this._ws("playlist/optimise", { playlist_id: el.dataset.playlist, enabled: true });
        break;
      case "optimise-none": {
        const ok = await this._confirm(
          "Turn off the e-paper look for every photo?",
          "Photos in this playlist will be sent as they are. Any settings you tuned for them are forgotten.",
          "Turn off"
        );
        if (ok) await this._ws("playlist/optimise", { playlist_id: el.dataset.playlist, enabled: false });
        break;
      }
      case "delete-playlist": {
        const p = this._playlist(el.dataset.playlist);
        const users = this._state.screens.filter((s) => s.playlist_id === p.id).map((s) => s.name);
        const ok = await this._confirm(
          `Delete “${p.name}”?`,
          `${p.items.length} image${p.items.length === 1 ? "" : "s"} will be removed from the playlist (the image files stay in your media library).${users.length ? ` It is currently showing on ${users.join(", ")}.` : ""}`,
          "Delete"
        );
        if (ok) await this._ws("playlist/delete", { playlist_id: p.id });
        break;
      }
      case "rule-add": {
        const rules = [...(screen.schedule || []), { time: "07:00", days: [0, 1, 2, 3, 4, 5, 6], playlist_id: screen.playlist_id || this._state.playlists[0].id, enabled: true }];
        await this._saveRules(rules);
        break;
      }
      case "rule-day": {
        const rules = structuredClone(screen.schedule);
        const rule = rules[Number(el.dataset.rule)];
        const day = Number(el.dataset.day);
        rule.days = rule.days.includes(day) ? rule.days.filter((d) => d !== day) : [...rule.days, day];
        await this._saveRules(rules);
        break;
      }
      case "rule-toggle": {
        const rules = structuredClone(screen.schedule);
        const rule = rules[Number(el.dataset.rule)];
        rule.enabled = rule.enabled === false;
        await this._saveRules(rules);
        break;
      }
      case "rule-delete": {
        const rules = screen.schedule.filter((_, i) => i !== Number(el.dataset.rule));
        await this._saveRules(rules);
        break;
      }
      default:
        break;
    }
  }

  async _onChange(ev) {
    const el = ev.target;
    if (el.classList.contains("file-input")) {
      const files = [...el.files];
      el.value = "";
      if (files.length) this._upload(files, this._editPlaylist.id);
      return;
    }
    const { action } = el.dataset;
    const screen = this._screen;
    switch (action) {
      case "set-playlist":
        await this._ws("screen/set_playlist", { device_id: screen.device_id, playlist_id: el.value || null, show: true });
        this._ui.editPlaylistId = el.value || null;
        break;
      case "edit-playlist":
        this._ui.editPlaylistId = el.value;
        this._render();
        break;
      case "interval":
        await this._ws("playlist/update", { playlist_id: el.dataset.playlist, interval: Number(el.value) });
        break;
      case "screen-setting": {
        let value = el.value;
        if (el.dataset.key === "rotation") value = Number(value);
        if (el.dataset.key === "tone_compression") value = Number(value) || null;
        await this._ws("screen/update", { device_id: screen.device_id, [el.dataset.key]: value });
        break;
      }
      case "rule-time": {
        const rules = structuredClone(screen.schedule);
        rules[Number(el.dataset.rule)].time = el.value;
        await this._saveRules(rules);
        break;
      }
      case "rule-playlist": {
        const rules = structuredClone(screen.schedule);
        rules[Number(el.dataset.rule)].playlist_id = el.value;
        await this._saveRules(rules);
        break;
      }
      default:
        break;
    }
  }

  async _saveRules(rules) {
    await this._ws("screen/update", {
      device_id: this._screen.device_id,
      schedule: rules.map((r) => ({ id: r.id, time: r.time, days: r.days, playlist_id: r.playlist_id, enabled: r.enabled !== false })),
    });
  }

  async _upload(files, playlistId) {
    const images = files.filter((f) => f.type.startsWith("image/") || /\.(jpe?g|png|webp|gif|bmp|tiff?)$/i.test(f.name));
    if (!images.length) {
      this._toast("Only image files can be uploaded");
      return;
    }
    this._uploading = images.length;
    this._render();
    const form = new FormData();
    if (playlistId) form.append("playlist_id", playlistId);
    images.forEach((file) => form.append("file", file, file.name));
    try {
      const resp = await this._hass.fetchWithAuth(`${API}/upload`, { method: "POST", body: form });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(body.message || `Upload failed (${resp.status})`);
      const count = body.items?.length || 0;
      this._toast(`Uploaded ${count} image${count === 1 ? "" : "s"}${body.errors?.length ? ` — ${body.errors.join("; ")}` : ""}`);
    } catch (err) {
      this._toast(err.message || String(err));
    } finally {
      this._uploading = 0;
      this._render();
    }
  }

  // ---------------------------------------------------------------- dialogs

  _renderDialog() {
    const host = this.shadowRoot.querySelector(".dialog-host");
    if (!host) return;
    if (!this._dialog) {
      host.innerHTML = "";
      return;
    }
    const d = this._dialog;
    let content = "";
    if (d.type === "browse") content = this._browserHtml(d);
    else if (d.type === "image") content = this._imageDialogHtml(d);
    else if (d.type === "page") content = this._pageDialogHtml(d);
    else if (d.type === "ai") content = this._aiDialogHtml(d);
    else if (d.type === "prompt") content = `
        <h2>${esc(d.title)}</h2>
        <label class="field"><span>${esc(d.label)}</span><input type="text" class="prompt-input" value="${esc(d.value)}"></label>
        <div class="dialog-actions"><button class="btn" data-dlg="cancel">Cancel</button><button class="btn primary" data-dlg="ok">OK</button></div>`;
    else if (d.type === "confirm") content = `
        <h2>${esc(d.title)}</h2><p>${esc(d.text)}</p>
        <div class="dialog-actions"><button class="btn" data-dlg="cancel">Cancel</button><button class="btn danger-fill" data-dlg="ok">${esc(d.okText)}</button></div>`;
    host.innerHTML = `<div class="backdrop" data-dlg="backdrop"><div class="dialog ${d.type}" role="dialog">${content}</div></div>`;
    this._hydrateImages(host);
    if (d.type === "image") {
      // The photo's shape decides which way the crop position can move.
      const original = host.querySelector(".frame.original img:not(.over)");
      original?.addEventListener("load", () => {
        const aspect = original.naturalWidth / original.naturalHeight;
        if (this._dialog === d && aspect && Math.abs((d.aspect || 0) - aspect) > 0.001) {
          d.aspect = aspect;
          this._renderDialog();
        }
      }, { once: true });
    }
    if (!host.dataset.bound) {
      host.dataset.bound = "1";
      host.addEventListener("click", (ev) => this._onDialogClick(ev));
      host.addEventListener("change", (ev) => this._onDialogChange(ev));
      host.addEventListener("input", (ev) => {
        const d = this._dialog;
        if ((ev.target.dataset?.opt || ev.target.dataset?.focus) && d?.type === "image") {
          this._onSliderInput(ev.target);
          return;
        }
        const key = ev.target.dataset?.dlgInput;
        if (!key || !d) return;
        d[key] = ev.target.value;
        if (key === "prompt") {
          host.querySelectorAll("[data-needs-prompt]").forEach((b) => (b.disabled = !ev.target.value.trim() || !!d.busy));
        }
        if (key === "path") {
          // Update the buttons without re-rendering (keeps the cursor in place).
          const ok = !!ev.target.value.trim();
          host.querySelectorAll('[data-dlg="page-add"], [data-dlg="page-preview"]').forEach((b) => (b.disabled = !ok));
          const title = host.querySelector('[data-dlg-input="title"]');
          if (title) title.placeholder = ev.target.value.trim();
        }
      });
      host.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape" && !this._dialog?.busy) this._closeDialog(null);
        if (ev.key === "Enter" && this._dialog?.type === "prompt") this._closeDialog(host.querySelector(".prompt-input").value.trim());
      });
    }
    const input = host.querySelector(".prompt-input");
    if (input && !d.focused) {
      d.focused = true;
      input.focus();
      input.select();
    }
  }

  _closeDialog(result) {
    const d = this._dialog;
    this._dialog = null;
    this._renderDialog();
    d?.resolve?.(result);
  }

  _prompt(title, label, value) {
    return new Promise((resolve) => {
      this._dialog = { type: "prompt", title, label, value, resolve };
      this._renderDialog();
    });
  }

  _confirm(title, text, okText = "OK") {
    return new Promise((resolve) => {
      this._dialog = { type: "confirm", title, text, okText, resolve };
      this._renderDialog();
    });
  }

  // Media library browser -------------------------------------------------

  async _openBrowser(playlistId) {
    this._dialog = { type: "browse", playlistId, path: [], items: null, selected: new Map(), loading: true };
    this._renderDialog();
    await this._browse(undefined, "Media");
  }

  async _browse(mediaContentId, title) {
    const d = this._dialog;
    if (!d || d.type !== "browse") return;
    d.loading = true;
    d.error = null;
    this._renderDialog();
    try {
      const result = await this._hass.callWS({ type: "media_source/browse_media", ...(mediaContentId ? { media_content_id: mediaContentId } : {}) });
      if (this._dialog !== d) return;
      const idx = d.path.findIndex((p) => p.id === (mediaContentId || null));
      if (idx >= 0) d.path = d.path.slice(0, idx + 1);
      else d.path.push({ id: mediaContentId || null, title: result.title || title });
      d.items = (result.children || []).filter(
        (c) => (c.can_expand || isImageItem(c)) && !String(c.media_content_id).startsWith("media-source://tts")
      );
      d.current = result;
    } catch (err) {
      d.error = err.message || String(err);
    }
    d.loading = false;
    this._renderDialog();
  }

  _browserHtml(d) {
    const crumbs = d.path
      .map((p, i) => `<button class="crumb" data-dlg="crumb" data-index="${i}">${esc(p.title)}</button>`)
      .join(`<ha-icon icon="mdi:chevron-right"></ha-icon>`);
    let body;
    if (d.loading) body = `<div class="empty"><div class="spinner"></div></div>`;
    else if (d.error) body = `<div class="empty error">${esc(d.error)}</div>`;
    else if (!d.items?.length) body = `<div class="empty">No images or folders here.</div>`;
    else {
      const inList = new Set((this._playlist(d.playlistId)?.items || []).map((i) => i.media_content_id));
      const images = d.items.filter((i) => !i.can_expand && isImageItem(i) && !inList.has(i.media_content_id));
      body = `
        ${images.length ? `<div class="row tight"><button class="link" data-dlg="select-all">${images.every((i) => d.selected.has(i.media_content_id)) ? "Select none" : `Select all ${images.length}${inList.size && images.length < d.items.filter((i) => !i.can_expand).length ? " new" : ""}`}</button></div>` : ""}
        <div class="grid browse">${d.items
          .map((item, index) => {
            if (item.can_expand && !isImageItem(item)) {
              return `<button class="folder" data-dlg="open" data-index="${index}">
                <ha-icon icon="${item.media_class === "app" ? "mdi:folder-star" : "mdi:folder"}"></ha-icon>
                ${item.thumbnail ? `<img data-src="${esc(item.thumbnail)}" alt="">` : ""}
                <span>${esc(item.title)}</span></button>`;
            }
            const selected = d.selected.has(item.media_content_id);
            const already = inList.has(item.media_content_id);
            return `<button class="tile pick ${selected ? "selected" : ""} ${already ? "in-list" : ""}" data-dlg="pick" data-index="${index}" title="${already ? "Already in this playlist" : ""}">
                ${already ? `<span class="in-list-tag">In playlist</span>` : ""}
                <img data-src="${esc(this._thumbUrl(item.media_content_id))}" alt="">
                <span class="check"><ha-icon icon="${selected ? "mdi:check-circle" : "mdi:checkbox-blank-circle-outline"}"></ha-icon></span>
                <span class="tile-title">${esc(item.title)}</span></button>`;
          })
          .join("")}</div>`;
    }
    const playlist = this._playlist(d.playlistId);
    return `
      <h2>Add from media library</h2>
      <div class="crumbs">${crumbs}</div>
      <div class="browse-body">${body}</div>
      <div class="dialog-actions">
        <span class="grow sub">Adding to <b>${esc(playlist?.name)}</b></span>
        <button class="btn" data-dlg="cancel">Cancel</button>
        <button class="btn primary" data-dlg="add" ${d.selected.size ? "" : "disabled"}>Add ${d.selected.size || ""} image${d.selected.size === 1 ? "" : "s"}</button>
      </div>`;
  }

  // Dashboard pages --------------------------------------------------------

  async _openPageDialog(playlistId) {
    const kindle = this._state.renderer?.type === "kindle";
    this._dialog = { type: "page", playlistId, kindle, dashboards: null, views: null, dashboard: "", view: "", path: kindle ? "1" : "", title: "", loading: !kindle };
    this._renderDialog();
    if (kindle) return;
    const d = this._dialog;
    try {
      const list = await this._hass.callWS({ type: "lovelace/dashboards/list" });
      d.dashboards = [{ url_path: "lovelace", title: "Overview" }, ...list.filter((x) => x.mode !== "yaml" || x.url_path)];
    } catch (err) {
      d.dashboards = [{ url_path: "lovelace", title: "Overview" }];
    }
    d.loading = false;
    if (this._dialog === d) await this._pickDashboard(d.dashboards[0].url_path);
  }

  async _pickDashboard(urlPath) {
    const d = this._dialog;
    d.dashboard = urlPath;
    d.views = null;
    d.loadingViews = true;
    this._renderDialog();
    try {
      const config = await this._hass.callWS({ type: "lovelace/config", url_path: urlPath === "lovelace" ? null : urlPath });
      d.views = (config.views || []).map((v, i) => ({ path: v.path || String(i), title: v.title || v.path || `View ${i + 1}` }));
    } catch (err) {
      d.views = [];
    }
    d.loadingViews = false;
    if (this._dialog !== d) return;
    this._pickView(d.views[0]?.path ?? "");
  }

  _pickView(viewPath) {
    const d = this._dialog;
    d.view = viewPath;
    d.path = viewPath === "" ? d.dashboard : `${d.dashboard}/${viewPath}`;
    const dash = d.dashboards?.find((x) => x.url_path === d.dashboard);
    const view = d.views?.find((v) => v.path === viewPath);
    d.title = [dash?.title, view && d.views.length > 1 ? view.title : null].filter(Boolean).join(" – ");
    this._renderDialog();
  }

  _pageDialogHtml(d) {
    const screen = this._screen;
    const playlist = this._playlist(d.playlistId);
    const path = String(d.path || "").trim().replace(/^https?:\/\/[^/]+/, "").replace(/^\/+/, "");
    const aspect = screen ? this._previewAspect(screen) : "5 / 3";
    const preview = path && screen && d.previewPath === path
      ? `<div class="frame-wrap"><div class="frame loading-img" style="aspect-ratio:${aspect};--ar:calc(${aspect})"><img data-src="${esc(this._previewUrl(screen.device_id, DASHBOARD_PREFIX + path, { mount_rotation: screen.settings.rotation, t: d.previewAt }))}" alt=""></div></div>
         <p class="hint center">Rendering takes a few seconds.</p>`
      : `<div class="row center"><button class="btn" data-dlg="page-preview" ${path && screen ? "" : "disabled"}><ha-icon icon="mdi:eye-outline"></ha-icon>Preview on ${esc(screen?.name || "screen")}</button></div>`;
    let picker;
    if (d.kindle) {
      picker = `
        <p class="sub">Your renderer is the Kindle Screensaver app: choose one of the numbered pages set up in its settings (1 is <code>HA_SCREENSHOT_URL</code>, 2 is <code>HA_SCREENSHOT_URL_2</code>…).</p>
        <label class="field"><span>Page number</span><input type="number" min="1" step="1" data-dlg-input="path" value="${esc(d.path)}"></label>`;
    } else if (d.loading) {
      picker = `<div class="empty"><div class="spinner"></div></div>`;
    } else {
      picker = `
        <div class="row wrap">
          <label class="field grow"><span>Dashboard</span>
            <select data-dlg="page-dashboard">${(d.dashboards || []).map((x) => `<option value="${esc(x.url_path)}" ${x.url_path === d.dashboard ? "selected" : ""}>${esc(x.title || x.url_path)}</option>`).join("")}</select></label>
          <label class="field grow"><span>View</span>
            <select data-dlg="page-view" ${d.loadingViews || !d.views?.length ? "disabled" : ""}>${d.loadingViews ? "<option>Loading…</option>" : (d.views || []).map((v) => `<option value="${esc(v.path)}" ${v.path === d.view ? "selected" : ""}>${esc(v.title)}</option>`).join("") || "<option>No views (type the page below)</option>"}</select></label>
        </div>
        <label class="field"><span>Page (as in the address bar; add <code>?kiosk</code> etc. if you use Kiosk Mode)</span><input type="text" data-dlg-input="path" value="${esc(d.path)}" placeholder="lovelace/0"></label>`;
    }
    return `
      <h2>Add dashboard page</h2>
      ${picker}
      <label class="field"><span>Title</span><input type="text" data-dlg-input="title" value="${esc(d.title)}" placeholder="${esc(path)}"></label>
      ${preview}
      <div class="dialog-actions">
        <span class="grow sub">Adding to <b>${esc(playlist?.name)}</b></span>
        <button class="btn" data-dlg="cancel">Cancel</button>
        <button class="btn primary" data-dlg="page-add" ${path ? "" : "disabled"}>Add page</button>
      </div>`;
  }

  // Image settings ----------------------------------------------------------

  _openImageDialog(playlistId, itemId) {
    const item = this._playlist(playlistId)?.items.find((i) => i.id === itemId);
    if (!item) return;
    const settings = this._imageSettings(item.media_content_id);
    this._dialog = { type: "image", playlistId, itemId, item, ...settings };
    this._renderDialog();
    this._fetchAutoLift(this._dialog);
  }

  /** Ask which lift automatic lift picks for this photo, to show it by the slider. */
  async _fetchAutoLift(d) {
    if (!d.optimise?.auto_lift || isDashboard(d.item.media_content_id)) return;
    const o = d.optimise;
    const key = [d.fit, d.rotation, o.midtones, o.black_point, o.white_point].join("|");
    if (d.autoLiftKey === key) return;
    d.autoLiftKey = key;
    try {
      const { lift } = await this._ws("image/lift", {
        device_id: this._screen.device_id, media_content_id: d.item.media_content_id, fit: d.fit, rotation: Number(d.rotation),
      });
      if (this._dialog !== d || d.autoLiftKey !== key) return;
      d.autoLift = lift;
      const out = this.shadowRoot.querySelector('.dialog-host [data-out="opt-lift"]');
      const slider = this.shadowRoot.querySelector('.dialog-host input[data-opt="lift"]');
      if (out) out.textContent = lift.toFixed(2);
      if (slider && d.optimise?.auto_lift) slider.value = lift;
    } catch (err) {
      d.autoLiftKey = null; // e.g. an AI item with no image yet
    }
  }

  _imageDialogHtml(d) {
    const screen = this._screen;
    const playlist = this._playlist(d.playlistId);
    const index = playlist.items.findIndex((i) => i.id === d.itemId);
    const opts = this._state.options;
    const previewSrc = this._imagePreviewSrc(d);
    const aspect = this._previewAspect(screen, d.rotation);
    const page = isDashboard(d.item.media_content_id);
    const aiItem = isAi(d.item.media_content_id);
    const original = aiItem
      ? `<figure><div class="frame original"><div class="page-tile ai-tile"><ha-icon icon="mdi:creation"></ha-icon><span>No image yet: one is generated when this item is shown.</span></div><img class="over" data-src="${esc(this._thumbUrl(d.item.media_content_id, 768))}" alt=""></div><figcaption>Latest AI image</figcaption></figure>`
      : `<figure><div class="frame original"><img data-src="${esc(this._thumbUrl(d.item.media_content_id, 768))}" alt=""></div><figcaption>Original</figcaption></figure>`;
    const aiFields = aiItem ? `
      <label class="field"><span>Prompt <small>(a new image is generated from it each time this item is shown)</small></span>
        <textarea rows="3" data-dlg-input="prompt">${esc(d.prompt ?? d.item.prompt)}</textarea></label>
      <div class="row wrap">
        ${this._aiEntities.length > 1 ? `<label class="field grow"><span>AI</span><select data-dlg="item-entity">${this._aiEntityOptions(d.item.ai_entity_id)}</select></label>` : ""}
        <label class="check-row"><input type="checkbox" data-dlg="item-epaper" ${d.item.epaper !== false ? "checked" : ""}>Ask for an e-paper friendly image</label>
        <button class="btn" data-dlg="save-prompt"><ha-icon icon="mdi:content-save-outline"></ha-icon>Save prompt</button>
        <button class="btn" data-dlg="keep-ai"><ha-icon icon="mdi:image-plus"></ha-icon>Keep latest image</button>
      </div>` : "";
    const optimise = page ? "" : this._optimiseHtml(d, aiItem);
    const crop = d.fit === "cover" ? this._cropHtml(d, screen) : "";
    return `
      <h2>${esc(d.item.title)}</h2>
      ${aiFields}
      ${page
        ? `<p class="sub">Dashboard page <code>${esc(dashboardPath(d.item.media_content_id))}</code>, rendered fresh each time it's shown.</p>
           <div class="frame-wrap"><div class="frame loading-img" style="aspect-ratio:${aspect};--ar:calc(${aspect})"><img data-src="${esc(previewSrc)}" alt=""></div></div>`
        : `<div class="preview-pair">
        ${original}
        <figure><div class="frame loading-img" style="aspect-ratio:${aspect};--ar:calc(${aspect})"><img data-preview data-src="${esc(previewSrc)}" alt=""></div><figcaption>On ${esc(screen.name)}</figcaption></figure>
      </div>
      ${optimise}
      <div class="field"><span>Fit</span><div class="seg">${opts.fit_modes
        .map((f) => `<button class="${d.fit === f ? "on" : ""}" data-dlg="fit" data-value="${f}">${FIT_LABELS[f] || f}</button>`)
        .join("")}</div></div>
      ${crop}`}
      <div class="row wrap">
        <div class="field"><span>Rotate image</span><div class="seg">${opts.rotations
          .map((r) => `<button class="${Number(d.rotation) === r ? "on" : ""}" data-dlg="rotation" data-value="${r}">${r}°</button>`)
          .join("")}</div></div>
        <label class="field grow"><span>Dithering</span>
          <select data-dlg="dither">
            <option value="" ${!d.dither_mode ? "selected" : ""}>${page ? "Page default (None: keeps text sharp)" : `Screen default (${DITHER_LABELS[screen.settings.dither_mode] || screen.settings.dither_mode})`}</option>
            ${opts.dither_modes.map((m) => `<option value="${m}" ${d.dither_mode === m ? "selected" : ""}>${DITHER_LABELS[m] || m}</option>`).join("")}
          </select></label>
      </div>
      <p class="hint">${page
        ? "Rotation and dithering are saved for this page. The page is rendered at the screen's size, so it always fills it."
        : "These settings are saved for this image, everywhere it is used."}</p>
      <div class="dialog-actions">
        <button class="icon-btn" title="Move earlier" data-dlg="move" data-delta="-1" ${index <= 0 ? "disabled" : ""}><ha-icon icon="mdi:arrow-left"></ha-icon></button>
        <button class="icon-btn" title="Move later" data-dlg="move" data-delta="1" ${index >= playlist.items.length - 1 ? "disabled" : ""}><ha-icon icon="mdi:arrow-right"></ha-icon></button>
        <button class="btn danger" data-dlg="remove"><ha-icon icon="mdi:playlist-remove"></ha-icon>Remove</button>
        <span class="grow"></span>
        ${!page && !aiItem && this._aiEntities.some((e) => e.attachments) ? `<button class="btn" data-dlg="restyle"><ha-icon icon="mdi:creation"></ha-icon>Restyle with AI</button>` : ""}
        <button class="btn" data-dlg="cancel">Close</button>
        <button class="btn primary" data-dlg="show"><ha-icon icon="mdi:monitor-arrow-down"></ha-icon>Show now</button>
      </div>`;
  }

  _imagePreviewSrc(d) {
    const screen = this._screen;
    return this._previewUrl(screen.device_id, d.item.media_content_id, {
      fit: d.fit,
      rotation: d.rotation,
      dither_mode: d.dither_mode || "",
      mount_rotation: screen.settings.rotation,
      upright: this._upright ? 1 : undefined,
      optimise: isDashboard(d.item.media_content_id) ? undefined : optimiseParam(d.optimise, this._optimiseNames),
      focus: isDashboard(d.item.media_content_id) ? undefined : focusParam(d.focus),
      t: isAi(d.item.media_content_id) ? this._aiStamp(d.item.media_content_id) : undefined,
      v: [screen.settings.dither_mode, screen.settings.tone_compression].join("|"),
    });
  }

  /** Crop position: only the direction the photo is cropped in can move. */
  _cropHtml(d, screen) {
    let frame = screen.width && screen.height ? screen.width / screen.height : 5 / 3;
    if ([90, 270].includes(Number(screen.settings.rotation))) frame = 1 / frame;
    if ([90, 270].includes(Number(d.rotation))) frame = 1 / frame; // in the photo's own orientation
    const across = !d.aspect || d.aspect > frame * 1.01;
    const down = !d.aspect || d.aspect < frame / 1.01;
    if (!across && !down) return `<p class="hint">The photo already has the screen's shape, so nothing is cropped.</p>`;
    return `
      <div class="field"><span>Crop position <small>(which part of the photo to keep)</small></span>
        <div class="sliders">
          ${across ? this._sliderHtml("focus", "0", "Across", d.focus ? d.focus[0] : 0.5, 0, 1, 0.01, "Left", "Right") : ""}
          ${down ? this._sliderHtml("focus", "1", "Down", d.focus ? d.focus[1] : 0.5, 0, 1, 0.01, "Top", "Bottom") : ""}
        </div>
        ${d.focus ? `<div><button class="link small" data-dlg="focus-centre">Centre</button></div>` : ""}
      </div>`;
  }

  _optimiseHtml(d, aiItem) {
    const on = !!d.optimise;
    const ranges = this._state.options.optimise || {};
    const groups = !on ? "" : OPTIMISE_GROUPS.map(([title, params]) => {
      const sliders = params.filter(([name]) => ranges[name]).map(([name, label, step, hint]) => {
        const [, min, max] = ranges[name];
        if (name === "lift" && ranges.auto_lift) return this._liftHtml(d, label, min, max, step, hint);
        return this._sliderHtml("opt", name, label, d.optimise[name], min, max, step, null, null, hint);
      }).join("");
      return title === "Levels"
        ? `<details class="sub-group"><summary>${title}</summary><div class="sliders">${sliders}</div></details>`
        : `<div class="group-title">${title}</div><div class="sliders">${sliders}</div>`;
    }).join("");
    return `
      <details class="adjust" ${on ? "open" : ""}>
        <summary><ha-icon icon="mdi:auto-fix"></ha-icon>Optimise for e-paper ${on ? `<em class="pill">On</em>` : ""}</summary>
        <div class="row wrap">
          <label class="check-row"><input type="checkbox" data-dlg="optimise" ${on ? "checked" : ""}>Brighter tones, local contrast and colours tuned for the screen's inks</label>
          <span class="grow"></span>
          ${on ? `<button class="btn" data-dlg="optimise-defaults">Default settings</button>` : ""}
        </div>
        ${groups}
        <p class="hint">The look is applied before the photo is dithered and sent; the original is never changed. <b>Auto</b> brightness lift suits most photos: untick it to set the lift yourself.${this._aiEntities.some((e) => e.attachments) && !aiItem ? " To redraw the photo in a new style, use <b>Restyle with AI</b>." : ""}</p>
      </details>`;
  }

  /** Brightness lift: automatic (chosen from the photo) or set by hand. */
  _liftHtml(d, label, min, max, step, hint) {
    const auto = !!d.optimise.auto_lift;
    const value = auto ? d.autoLift ?? d.optimise.lift : d.optimise.lift;
    return `
      <div class="slider" title="${esc(hint)}">
        <span>${esc(label)} <label class="auto"><input type="checkbox" data-dlg="auto-lift" ${auto ? "checked" : ""}>Auto</label></span>
        <input type="range" min="${min}" max="${max}" step="${step}" value="${Number(value)}" data-opt="lift" ${auto ? "disabled" : ""}>
        <output data-out="opt-lift">${auto && d.autoLift === undefined ? "…" : Number(value).toFixed(2)}</output>
      </div>`;
  }

  _sliderHtml(kind, key, label, value, min, max, step, minLabel = null, maxLabel = null, hint = "") {
    return `
      <label class="slider" title="${esc(hint)}"><span>${esc(label)}</span>
        ${minLabel ? `<small>${esc(minLabel)}</small>` : ""}
        <input type="range" min="${min}" max="${max}" step="${step}" value="${Number(value)}" data-${kind}="${esc(key)}">
        ${maxLabel ? `<small>${esc(maxLabel)}</small>` : `<output data-out="${kind}-${esc(key)}">${Number(value).toFixed(2)}</output>`}
      </label>`;
  }

  /** A slider moved: update its number now and the preview shortly after. */
  _onSliderInput(input) {
    const d = this._dialog;
    const value = Number(input.value);
    if (input.dataset.opt) {
      d.optimise = { ...d.optimise, [input.dataset.opt]: value };
      const out = this.shadowRoot.querySelector(`[data-out="opt-${input.dataset.opt}"]`);
      if (out) out.textContent = value.toFixed(2);
    } else {
      const focus = [...(d.focus || [0.5, 0.5])];
      focus[Number(input.dataset.focus)] = value;
      d.focus = focus;
    }
    clearTimeout(this._adjustTimer);
    this._adjustTimer = setTimeout(() => {
      const img = this.shadowRoot.querySelector(".dialog-host img[data-preview]");
      if (!img || this._dialog !== d) return;
      img.dataset.src = this._imagePreviewSrc(d);
      img.dataset.loadedSrc = img.dataset.src;
      img.classList.remove("loaded");
      this._loadImage(img);
    }, 350);
  }

  _aiEntityOptions(selected) {
    const preferred = this._state.ai?.preferred;
    return [`<option value="" ${!selected ? "selected" : ""}>Default${preferred ? ` (${esc(this._aiEntities.find((e) => e.entity_id === preferred)?.name || preferred)})` : ""}</option>`,
      ...this._aiEntities.map((e) => `<option value="${esc(e.entity_id)}" ${e.entity_id === selected ? "selected" : ""}>${esc(e.name)}</option>`)].join("");
  }

  // AI images ---------------------------------------------------------------

  /** mode: "image" (one image), "prompt" (new image each time) or "restyle" (a photo). */
  _openAiDialog({ playlistId = "", mode = "image", source = null, sourceTitle = "", fit, rotation } = {}) {
    this._dialog = {
      type: "ai", mode, playlistId, source, sourceTitle, fit, rotation,
      prompt: "", title: "", entity: "", epaper: true, newName: mode === "prompt" && !playlistId ? "AI art" : "",
      interval: 60, showNow: true, busy: false, result: null, error: null,
    };
    this._renderDialog();
  }

  _aiDialogHtml(d) {
    const screen = this._screen;
    const entities = this._aiEntities;
    const restyle = d.mode === "restyle";
    const canAttach = entities.some((e) => e.attachments);
    if (!entities.length) {
      return `
        <h2>Create with AI</h2>
        <p>No AI that can generate images is set up in Home Assistant yet.</p>
        <p>Add an AI integration that makes images, such as <b>Google Gemini</b> or <b>OpenAI</b> (Settings → Devices &amp; services), then choose it under Settings → System → AI Task. It will show up here automatically.</p>
        <div class="dialog-actions"><span class="grow"></span><button class="btn primary" data-dlg="cancel">OK</button></div>`;
    }
    const aspect = screen ? this._previewAspect(screen, d.rotation) : "5 / 3";
    const playlists = this._state.playlists;
    const playlistSelect = `
      <label class="field grow"><span>${d.mode === "prompt" ? "Add to playlist" : "Playlist"}</span>
        <select data-dlg="ai-playlist">
          ${playlists.map((p) => `<option value="${p.id}" ${p.id === d.playlistId ? "selected" : ""}>${esc(p.name)}</option>`).join("")}
          <option value="" ${!d.playlistId ? "selected" : ""}>＋ New playlist…</option>
        </select></label>
      ${!d.playlistId ? `<label class="field grow"><span>New playlist name</span><input type="text" data-dlg-input="newName" value="${esc(d.newName)}" placeholder="AI art"></label>` : ""}`;
    const modeSeg = restyle ? "" : `
      <div class="seg wide">
        <button class="${d.mode === "image" ? "on" : ""}" data-dlg="ai-mode" data-value="image"><ha-icon icon="mdi:image-outline"></ha-icon>One image</button>
        <button class="${d.mode === "prompt" ? "on" : ""}" data-dlg="ai-mode" data-value="prompt"><ha-icon icon="mdi:refresh-auto"></ha-icon>New image each time</button>
      </div>
      <p class="hint">${d.mode === "prompt"
        ? "Adds a prompt to the playlist. Each time it comes up, your AI makes a brand-new image from it, so the screen never shows the same picture twice. Each image is one request to your AI provider."
        : "Generates one image now. You can try again until you like it, then add it to a playlist or show it."}</p>`;
    const ideas = restyle ? RESTYLE_PRESETS : AI_IDEAS.map((text) => [text.replace(/\{\{.*?\}\}/g, "…").slice(0, 40), text]);
    const source = restyle ? `
      <div class="restyle-source">
        <img data-src="${esc(this._thumbUrl(d.source, 256))}" alt="">
        <div><b>${esc(d.sourceTitle)}</b><div class="sub">The AI redraws this photo using your instructions. The original is kept.</div></div>
      </div>` : "";
    let resultHtml = "";
    if (d.busy) {
      resultHtml = `<div class="status uploading"><div class="spinner small"></div>${d.mode === "prompt" ? "Adding…" : "Generating with AI… this can take up to a minute."}</div>`;
    } else if (d.error) {
      resultHtml = `<div class="status error"><ha-icon icon="mdi:alert-circle-outline"></ha-icon><span>${esc(d.error)}</span></div>`;
    } else if (d.result && screen) {
      resultHtml = `
        <div class="preview-pair">
          <figure><div class="frame original"><img data-src="${esc(this._thumbUrl(d.result.media_content_id, 768))}" alt=""></div><figcaption>Generated</figcaption></figure>
          <figure><div class="frame loading-img" style="aspect-ratio:${aspect};--ar:calc(${aspect})"><img data-src="${esc(this._previewUrl(screen.device_id, d.result.media_content_id, { mount_rotation: screen.settings.rotation, fit: d.fit, rotation: d.rotation, upright: this._upright ? 1 : undefined }))}" alt=""></div><figcaption>On ${esc(screen.name)}</figcaption></figure>
        </div>
        <p class="hint">Saved to your media library (${esc(d.result.media_content_id.split("/").slice(-2).join("/"))}).</p>`;
    }
    const busy = d.busy ? "disabled" : "";
    const noPrompt = !String(d.prompt).trim() || d.busy ? "disabled" : "";
    let actions;
    if (d.mode === "prompt") {
      actions = `
        <span class="grow"></span>
        <button class="btn" data-dlg="cancel" ${busy}>Cancel</button>
        <button class="btn primary" data-dlg="ai-add-prompt" data-needs-prompt ${noPrompt}><ha-icon icon="mdi:playlist-plus"></ha-icon>Add to playlist</button>`;
    } else if (d.result && !d.busy) {
      actions = `
        <button class="btn" data-dlg="ai-generate" data-needs-prompt ${noPrompt}><ha-icon icon="mdi:refresh"></ha-icon>Try again</button>
        <span class="grow"></span>
        <button class="btn" data-dlg="cancel">Close</button>
        <button class="btn" data-dlg="ai-add" data-show="0"><ha-icon icon="mdi:playlist-plus"></ha-icon>Add</button>
        <button class="btn primary" data-dlg="ai-add" data-show="1"><ha-icon icon="mdi:monitor-arrow-down"></ha-icon>Add &amp; show</button>`;
    } else {
      actions = `
        <span class="grow"></span>
        <button class="btn" data-dlg="cancel" ${busy}>Cancel</button>
        <button class="btn primary" data-dlg="ai-generate" data-needs-prompt ${noPrompt}><ha-icon icon="mdi:creation"></ha-icon>${restyle ? "Restyle" : "Generate"}</button>`;
    }
    return `
      <h2>${restyle ? "Restyle with AI" : "Create with AI"}</h2>
      ${modeSeg}
      ${source}
      <label class="field"><span>${restyle ? "How should it look?" : "Describe the image"}</span>
        <textarea rows="3" data-dlg-input="prompt" placeholder="${restyle ? "e.g. as a hand-painted Edwardian Christmas card" : "e.g. a cosy cottage in a snowy forest at dusk"}" ${busy}>${esc(d.prompt)}</textarea></label>
      <div class="ideas">${ideas.map(([label], i) => `<button class="chip" data-dlg="ai-idea" data-index="${i}" ${busy}>${esc(label)}</button>`).join("")}</div>
      ${d.mode === "prompt" ? `<p class="hint">Prompts can use templates, filled in each time: <code>{{ states('weather.home') }}</code>, <code>{{ now().strftime('%A') }}</code>…</p>` : ""}
      <div class="row wrap">
        ${playlistSelect}
        ${d.mode === "prompt" && !d.playlistId ? `<label class="field"><span>New image every</span><select data-dlg="ai-interval">${this._intervalOptions(d.interval)}</select></label>` : ""}
      </div>
      <div class="row wrap">
        ${entities.length > 1 ? `<label class="field grow"><span>AI</span><select data-dlg="ai-entity" ${busy}>${this._aiEntityOptions(d.entity)}</select></label>` : `<span class="sub grow">Using ${esc(entities[0].name)}</span>`}
        <label class="check-row" title="Asks for bold colours, strong contrast and simple shapes, which suit e-paper"><input type="checkbox" data-dlg="ai-epaper" ${d.epaper ? "checked" : ""} ${busy}>E-paper friendly</label>
        <label class="field"><span>Title</span><input type="text" data-dlg-input="title" value="${esc(d.title)}" placeholder="Optional" ${busy}></label>
      </div>
      ${restyle && !canAttach ? `<div class="status warn">None of your AIs accept photos, so restyling isn't available.</div>` : ""}
      ${resultHtml}
      <div class="dialog-actions">${actions}</div>`;
  }

  async _aiPlaylistId(d) {
    if (d.playlistId) return d.playlistId;
    const name = String(d.newName || "").trim() || "AI art";
    const playlist = await this._ws("playlist/create", { name, interval: d.mode === "prompt" ? Number(d.interval) : 60 });
    d.playlistId = playlist.id;
    return playlist.id;
  }

  async _aiAction(action, el) {
    const d = this._dialog;
    const screen = this._screen;
    if (action === "ai-mode") {
      d.mode = el.dataset.value;
      d.result = null;
      d.error = null;
      this._renderDialog();
    } else if (action === "ai-idea") {
      const list = d.mode === "restyle" ? RESTYLE_PRESETS : AI_IDEAS.map((t) => [t, t]);
      const [label, text] = list[Number(el.dataset.index)];
      d.prompt = text;
      if (d.mode === "restyle" && !d.title) d.title = `${String(d.sourceTitle).replace(/\.(jpe?g|png|webp|gif|bmp|tiff?)$/i, "")} – ${label}`;
      this._renderDialog();
    } else if (action === "ai-generate") {
      d.busy = true;
      d.error = null;
      this._renderDialog();
      try {
        d.result = await this._hass.callWS({
          type: `${DOMAIN}/ai/generate`,
          prompt: d.prompt,
          entity_id: d.entity || null,
          device_id: screen?.device_id || null,
          source: d.mode === "restyle" ? d.source : null,
          epaper: d.epaper,
          title: d.title || null,
        });
      } catch (err) {
        d.error = err.message || String(err);
      }
      d.busy = false;
      if (this._dialog === d) this._renderDialog();
    } else if (action === "ai-add" && d.result) {
      const show = el.dataset.show === "1";
      d.busy = true;
      this._renderDialog();
      try {
        const playlistId = await this._aiPlaylistId(d);
        const [item] = await this._ws("playlist/add_items", { playlist_id: playlistId, items: [{ media_content_id: d.result.media_content_id, media_content_type: d.result.media_content_type, title: d.result.title }] });
        if (show && screen) await this._ws("screen/show", { device_id: screen.device_id, playlist_id: playlistId, item_id: item.id });
        this._ui.editPlaylistId = playlistId;
        this._ui.tab = "playlist";
        this._closeDialog(null);
        this._toast(`Added “${d.result.title}”`);
      } catch (err) {
        d.busy = false;
        if (this._dialog === d) this._renderDialog();
      }
    } else if (action === "ai-add-prompt") {
      d.busy = true;
      this._renderDialog();
      try {
        const newPlaylist = !d.playlistId;
        const playlistId = await this._aiPlaylistId(d);
        await this._ws("ai/add_prompt", { playlist_id: playlistId, prompt: d.prompt, title: d.title || null, entity_id: d.entity || null, epaper: d.epaper });
        this._ui.editPlaylistId = playlistId;
        this._ui.tab = "playlist";
        this._closeDialog(null);
        if (newPlaylist && screen && (await this._confirm("Show it now?", `Start the new AI playlist on ${screen.name}? A first image will be generated now.`, "Show now"))) {
          await this._ws("screen/set_playlist", { device_id: screen.device_id, playlist_id: playlistId, show: true });
        } else this._toast("AI prompt added");
      } catch (err) {
        d.busy = false;
        if (this._dialog === d) this._renderDialog();
      }
    }
  }

  async _saveImageSettings(changes) {
    const d = this._dialog;
    Object.assign(d, changes);
    this._renderDialog();
    await this._ws("image/update", { media_content_id: d.item.media_content_id, ...changes });
    if (d.type === "image") this._fetchAutoLift(d);
  }

  async _onDialogClick(ev) {
    const d = this._dialog;
    if (!d) return;
    const el = ev.target.closest("[data-dlg]");
    if (!el) return;
    const action = el.dataset.dlg;
    if (action === "backdrop") {
      if (ev.target === el) this._closeDialog(null);
      return;
    }
    if (action === "cancel") return this._closeDialog(d.type === "confirm" ? false : null);
    if (action === "ok") {
      if (d.type === "prompt") return this._closeDialog(this.shadowRoot.querySelector(".prompt-input").value.trim());
      return this._closeDialog(true);
    }
    if (d.type === "browse") {
      if (action === "crumb") {
        const target = d.path[Number(el.dataset.index)];
        await this._browse(target.id || undefined, target.title);
      } else if (action === "open") {
        const item = d.items[Number(el.dataset.index)];
        await this._browse(item.media_content_id, item.title);
      } else if (action === "pick") {
        const item = d.items[Number(el.dataset.index)];
        if (d.selected.has(item.media_content_id)) d.selected.delete(item.media_content_id);
        else d.selected.set(item.media_content_id, item);
        this._renderDialog();
      } else if (action === "select-all") {
        const inList = new Set((this._playlist(d.playlistId)?.items || []).map((i) => i.media_content_id));
        const images = d.items.filter((i) => !i.can_expand && isImageItem(i) && !inList.has(i.media_content_id));
        const all = images.every((i) => d.selected.has(i.media_content_id));
        images.forEach((i) => (all ? d.selected.delete(i.media_content_id) : d.selected.set(i.media_content_id, i)));
        this._renderDialog();
      } else if (action === "add") {
        const items = [...d.selected.values()].map((i) => ({
          media_content_id: i.media_content_id,
          media_content_type: i.media_content_type,
          title: i.title,
        }));
        this._closeDialog(null);
        await this._ws("playlist/add_items", { playlist_id: d.playlistId, items });
        this._toast(`Added ${items.length} image${items.length === 1 ? "" : "s"}`);
      }
      return;
    }
    if (d.type === "page") {
      const path = String(d.path || "").trim().replace(/^https?:\/\/[^/]+/, "").replace(/^\/+/, "");
      if (action === "page-preview") {
        d.previewPath = path;
        d.previewAt = Date.now();
        this._renderDialog();
      } else if (action === "page-add" && path) {
        this._closeDialog(null);
        await this._ws("playlist/add_items", {
          playlist_id: d.playlistId,
          items: [{ media_content_id: DASHBOARD_PREFIX + path, media_content_type: "dashboard", title: d.title || path }],
        });
        this._toast(`Added ${d.title || path}`);
      }
      return;
    }
    if (d.type === "ai") {
      await this._aiAction(action, el);
      return;
    }
    if (d.type === "image") {
      if (action === "fit") await this._saveImageSettings({ fit: el.dataset.value });
      else if (action === "optimise-defaults") await this._saveImageSettings({ optimise: this._optimiseDefaults });
      else if (action === "focus-centre") await this._saveImageSettings({ focus: null });
      else if (action === "restyle") {
        this._openAiDialog({ playlistId: d.playlistId, mode: "restyle", source: d.item.media_content_id, sourceTitle: d.item.title, fit: d.fit, rotation: d.rotation });
      } else if (action === "save-prompt") {
        const prompt = String(d.prompt ?? d.item.prompt).trim();
        if (!prompt) return;
        await this._ws("playlist/update_item", { playlist_id: d.playlistId, item_id: d.itemId, prompt });
        d.item = { ...d.item, prompt };
        this._toast("Prompt saved: the next image will use it");
      } else if (action === "keep-ai") {
        const kept = await this._ws("ai/keep", { media_content_id: d.item.media_content_id, playlist_id: d.playlistId });
        this._toast(`Saved “${kept.title}” to the playlist`);
      }
      else if (action === "rotation") await this._saveImageSettings({ rotation: Number(el.dataset.value) });
      else if (action === "show") {
        this._closeDialog(null);
        await this._ws("screen/show", { device_id: this._screen.device_id, playlist_id: d.playlistId, item_id: d.itemId });
      } else if (action === "remove") {
        this._closeDialog(null);
        await this._ws("playlist/remove_item", { playlist_id: d.playlistId, item_id: d.itemId });
      } else if (action === "move") {
        const playlist = this._playlist(d.playlistId);
        const ids = playlist.items.map((i) => i.id);
        const from = ids.indexOf(d.itemId);
        const to = from + Number(el.dataset.delta);
        if (to < 0 || to >= ids.length) return;
        ids.splice(to, 0, ids.splice(from, 1)[0]);
        await this._ws("playlist/reorder", { playlist_id: d.playlistId, item_ids: ids });
      }
    }
  }

  async _onDialogChange(ev) {
    const d = this._dialog;
    if (d?.type === "page") {
      if (ev.target.dataset.dlg === "page-dashboard") await this._pickDashboard(ev.target.value);
      else if (ev.target.dataset.dlg === "page-view") this._pickView(ev.target.value);
      return;
    }
    const key = ev.target.dataset.dlg;
    if (d?.type === "ai") {
      // Text fields also fire "change" when they lose focus, possibly while the
      // dialog is being re-rendered: only selects and checkboxes re-render.
      if (key === "ai-playlist") d.playlistId = ev.target.value;
      else if (key === "ai-entity") d.entity = ev.target.value;
      else if (key === "ai-epaper") d.epaper = ev.target.checked;
      else if (key === "ai-interval") d.interval = Number(ev.target.value);
      else return;
      this._renderDialog();
      return;
    }
    if (d?.type !== "image") return;
    if (key === "dither") await this._saveImageSettings({ dither_mode: ev.target.value || null });
    else if (key === "optimise") await this._saveImageSettings({ optimise: ev.target.checked ? this._optimiseDefaults : null });
    else if (key === "auto-lift") {
      // Turning it off starts from the lift it had chosen, so the photo doesn't jump.
      const optimise = ev.target.checked
        ? { ...d.optimise, auto_lift: 1 }
        : { ...d.optimise, auto_lift: 0, lift: d.autoLift ?? d.optimise.lift };
      await this._saveImageSettings({ optimise });
    }
    else if (ev.target.dataset.opt) await this._saveImageSettings({ optimise: d.optimise });
    else if (ev.target.dataset.focus) await this._saveImageSettings({ focus: d.focus });
    else if (key === "item-epaper") {
      await this._ws("playlist/update_item", { playlist_id: d.playlistId, item_id: d.itemId, epaper: ev.target.checked });
      d.item = { ...d.item, epaper: ev.target.checked };
    } else if (key === "item-entity") {
      await this._ws("playlist/update_item", { playlist_id: d.playlistId, item_id: d.itemId, ai_entity_id: ev.target.value || null });
      d.item = { ...d.item, ai_entity_id: ev.target.value || null };
    }
  }
}

// ------------------------------------------------------------------ editor

class OpenDisplayGalleryCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = config;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (s) => ({ title: "Title", device_id: "Screen (leave empty to show all screens)", show_tabs: "Show playlist editor and settings", show_battery: "Show battery level", upright_preview: "Turn previews to show rotated images the right way up", battery_entity: "Battery sensor (optional: overrides the screen's own sensor; needs a chosen screen)" })[s.name];
      this._form.addEventListener("value-changed", (ev) => {
        const config = { ...ev.detail.value };
        Object.keys(config).forEach((k) => (config[k] === "" || config[k] === undefined) && delete config[k]);
        this._config = config;
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.data = { show_tabs: true, show_battery: true, upright_preview: true, ...this._config };
    this._form.schema = [
      { name: "title", selector: { text: {} } },
      { name: "device_id", selector: { device: { integration: "opendisplay" } } },
      { name: "show_tabs", selector: { boolean: {} } },
      { name: "upright_preview", selector: { boolean: {} } },
      { name: "show_battery", selector: { boolean: {} } },
      ...(this._config.show_battery === false ? [] : [{ name: "battery_entity", selector: { entity: { domain: "sensor", device_class: "battery" } } }]),
    ];
  }
}

// ------------------------------------------------------------------ styles

const STYLES = `
  :host { display: block; }
  ha-card { overflow: hidden; }
  .main { padding: 16px; display: flex; flex-direction: column; gap: 16px; }
  .header { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
  h1 { font-size: 1.25rem; font-weight: 500; margin: 0; color: var(--primary-text-color); }
  h2 { font-size: 1.15rem; font-weight: 500; margin: 0 0 12px; overflow-wrap: anywhere; }
  button { font: inherit; color: inherit; cursor: pointer; }
  button:disabled { opacity: .4; cursor: default; }
  ha-icon { --mdc-icon-size: 20px; }
  ha-icon.inline { --mdc-icon-size: 16px; vertical-align: -3px; }
  .screen-tabs { display: flex; gap: 6px; flex-wrap: wrap; }
  .chip { display: inline-flex; align-items: center; gap: 6px; border: 1px solid var(--divider-color); background: none; border-radius: 16px; padding: 4px 12px; }
  .chip.on { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }

  .now-showing { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr); gap: 16px; align-items: start; }
  @container (max-width: 560px) { .now-showing { grid-template-columns: 1fr; } }
  ha-card { container-type: inline-size; }
  .frame-wrap { display: flex; justify-content: center; }
  .frame { position: relative; width: 100%; max-height: 420px; background: #f4f4f0; border: 10px solid #222; border-radius: 6px; box-shadow: 0 2px 8px rgba(0,0,0,.25); overflow: hidden; display: flex; align-items: center; justify-content: center; }
  /* Portrait frames narrow so they keep their shape under the height limit. */
  .frame[style*="--ar"] { width: min(100%, calc(420px * var(--ar))); }
  .frame img { width: 100%; height: 100%; object-fit: contain; display: block; opacity: 0; transition: opacity .3s; }
  .frame img.loaded { opacity: 1; }
  .frame.busy::after { content: ""; position: absolute; inset: 0; background: linear-gradient(100deg, transparent 30%, rgba(255,255,255,.45) 50%, transparent 70%); background-size: 200% 100%; animation: sweep 1.6s linear infinite; }
  .frame.loading-img:not(:has(img.loaded))::after { content: ""; position: absolute; inset: 0; background: linear-gradient(100deg, transparent 30%, rgba(255,255,255,.45) 50%, transparent 70%); background-size: 200% 100%; animation: sweep 1.6s linear infinite; }
  .frame.original { border-width: 0; background: var(--secondary-background-color); box-shadow: none; aspect-ratio: 4/3; }
  .frame.original img { image-rendering: auto; }
  @keyframes sweep { from { background-position: 200% 0; } to { background-position: -200% 0; } }
  .placeholder { display: flex; flex-direction: column; align-items: center; gap: 6px; color: #888; padding: 24px; }
  .placeholder ha-icon { --mdc-icon-size: 40px; }
  .now-info { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
  .label { font-size: .75rem; text-transform: uppercase; letter-spacing: .06em; color: var(--secondary-text-color); }
  .title { font-size: 1.2rem; font-weight: 500; overflow-wrap: anywhere; }
  .meta { display: flex; gap: 12px; color: var(--secondary-text-color); font-size: .9rem; flex-wrap: wrap; align-items: center; }
  .battery { display: inline-flex; align-items: center; gap: 2px; border: none; background: none; padding: 2px 6px 2px 2px; border-radius: 12px; color: inherit; font-size: inherit; }
  .battery:hover { background: rgba(127,127,127,.12); }
  .battery ha-icon { --mdc-icon-size: 18px; }
  .battery.warn { color: var(--warning-color, #ff9800); }
  .battery.low { color: var(--error-color, #db4437); }
  .link.plain { text-decoration: none; color: var(--primary-text-color); text-align: left; font-size: inherit; }
  .controls { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }

  .field { display: flex; flex-direction: column; gap: 4px; font-size: .85rem; color: var(--secondary-text-color); min-width: 0; }
  .field > span { display: flex; gap: 6px; align-items: center; }
  select, input[type=text], input[type=time], input[type=number] { font: inherit; font-size: 1rem; color: var(--primary-text-color); background: var(--card-background-color, var(--secondary-background-color)); border: 1px solid var(--divider-color); border-radius: 8px; padding: 8px 10px; min-width: 0; }
  select:focus, input:focus { outline: 2px solid var(--primary-color); outline-offset: -1px; }
  input[type=range] { flex: 1; accent-color: var(--primary-color); }
  .row { display: flex; gap: 8px; align-items: flex-end; flex-wrap: wrap; }
  .row.tight { gap: 6px; align-items: center; }
  .grow { flex: 1; min-width: 0; }
  .btn { display: inline-flex; align-items: center; gap: 6px; border-radius: 18px; padding: 8px 16px; border: 1px solid var(--divider-color); background: none; color: var(--primary-color); font-weight: 500; }
  .btn.primary { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
  .btn.danger { color: var(--error-color); }
  .btn.danger-fill { background: var(--error-color); border-color: var(--error-color); color: #fff; }
  .icon-btn { display: inline-flex; align-items: center; justify-content: center; width: 40px; height: 40px; border-radius: 50%; border: none; background: none; color: var(--primary-text-color); }
  .icon-btn:hover:not(:disabled), .btn:hover:not(:disabled), .mini:hover { background: rgba(127,127,127,.15); }
  .btn.primary:hover:not(:disabled) { filter: brightness(1.1); background: var(--primary-color); }
  .icon-btn.danger { color: var(--error-color); }
  .toggle { display: inline-flex; align-items: center; gap: 6px; border: 1px solid var(--divider-color); border-radius: 18px; padding: 7px 12px; background: none; color: var(--secondary-text-color); white-space: nowrap; }
  .toggle.on { color: var(--primary-color); border-color: var(--primary-color); background: rgba(var(--rgb-primary-color, 3,169,244), .1); }
  .link { border: none; background: none; color: var(--primary-color); padding: 0; text-decoration: underline; }
  .pill { white-space: nowrap; font-style: normal; font-size: .7rem; padding: 1px 8px; border-radius: 10px; background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .hint { font-size: .85rem; color: var(--secondary-text-color); margin: 0; }
  .sub { font-size: .85rem; color: var(--secondary-text-color); }
  code { font-family: var(--code-font-family, monospace); font-size: .85em; background: var(--secondary-background-color); padding: 1px 4px; border-radius: 4px; }

  .status { display: flex; align-items: center; gap: 8px; font-size: .9rem; padding: 8px 12px; border-radius: 8px; }
  .status.uploading { background: rgba(var(--rgb-primary-color, 3,169,244), .1); color: var(--primary-color); }
  .status.error { background: rgba(219, 68, 55, .1); color: var(--error-color); }
  .status.warn { background: rgba(255, 166, 0, .12); color: var(--warning-color, #b77c00); }
  .status span { flex: 1; overflow-wrap: anywhere; }

  .tabs { display: flex; border-bottom: 1px solid var(--divider-color); gap: 4px; overflow-x: auto; }
  .tab { display: inline-flex; align-items: center; gap: 6px; border: none; background: none; padding: 10px 14px; color: var(--secondary-text-color); border-bottom: 2px solid transparent; white-space: nowrap; }
  .tab.on { color: var(--primary-color); border-bottom-color: var(--primary-color); }
  @container (max-width: 420px) { .tab span { display: none; } }
  .tab-body { display: flex; flex-direction: column; gap: 12px; }

  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: 10px; border-radius: 10px; transition: outline-color .2s; outline: 2px dashed transparent; outline-offset: 4px; }
  .grid.drop-files, .drop-empty.drop-files { outline-color: var(--primary-color); }
  .tile { position: relative; aspect-ratio: 1; border-radius: 10px; overflow: hidden; background: var(--secondary-background-color); border: 2px solid transparent; padding: 0; cursor: grab; user-select: none; }
  .tile.current { border-color: var(--primary-color); }
  .tile.dragging { opacity: .4; }
  .tile.drop-before { box-shadow: -4px 0 0 var(--primary-color); }
  .tile.drop-after { box-shadow: 4px 0 0 var(--primary-color); }
  .tile img, .cover img, .folder img { width: 100%; height: 100%; object-fit: cover; display: block; opacity: 0; transition: opacity .25s; }
  .tile img.loaded, .cover img.loaded, .folder img.loaded { opacity: 1; }
  .badge { position: absolute; top: 6px; left: 6px; background: rgba(0,0,0,.6); color: #fff; font-size: .75rem; padding: 1px 7px; border-radius: 10px; }
  .live { position: absolute; top: 4px; right: 4px; background: var(--primary-color); color: #fff; border-radius: 50%; width: 26px; height: 26px; display: flex; align-items: center; justify-content: center; }
  .live ha-icon { --mdc-icon-size: 16px; }
  .tile-bar { position: absolute; left: 0; right: 0; bottom: 0; display: flex; align-items: center; gap: 2px; padding: 18px 4px 4px 8px; background: linear-gradient(transparent, rgba(0,0,0,.75)); color: #fff; }
  .tile-title { flex: 1; font-size: .78rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; text-align: left; }
  .mini { border: none; background: none; color: #fff; width: 30px; height: 30px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; }
  .mini ha-icon { --mdc-icon-size: 18px; }
  .drop-empty { display: flex; flex-direction: column; align-items: center; gap: 6px; padding: 32px 16px; border: 2px dashed var(--divider-color); border-radius: 12px; color: var(--secondary-text-color); text-align: center; }
  .drop-empty ha-icon { --mdc-icon-size: 40px; }

  .list { display: flex; flex-direction: column; gap: 4px; }
  .list-row { display: flex; align-items: center; gap: 10px; padding: 6px; border-radius: 10px; }
  .list-row:hover { background: rgba(127,127,127,.07); }
  .cover { width: 52px; height: 52px; border-radius: 8px; overflow: hidden; background: var(--secondary-background-color); display: flex; align-items: center; justify-content: center; flex-shrink: 0; color: var(--secondary-text-color); }
  .name { font-weight: 500; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }

  .rule { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding: 8px; border: 1px solid var(--divider-color); border-radius: 10px; }
  .rule.disabled { opacity: .55; }
  .rule select { flex: 1; min-width: 140px; }
  .days { display: flex; gap: 3px; }
  .day { width: 34px; height: 34px; border-radius: 50%; border: 1px solid var(--divider-color); background: none; font-size: .8rem; padding: 0; }
  .day span { display: none; }
  .day.on { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }

  .info-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }
  .info-grid div { display: flex; flex-direction: column; font-size: .95rem; }
  .info-grid span { font-size: .75rem; color: var(--secondary-text-color); text-transform: uppercase; letter-spacing: .05em; }
  .settings { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; }

  .empty { display: flex; flex-direction: column; align-items: center; gap: 8px; padding: 24px; color: var(--secondary-text-color); text-align: center; }
  .empty.small { padding: 12px; }
  .empty.error { color: var(--error-color); }
  .spinner { width: 28px; height: 28px; border: 3px solid rgba(127,127,127,.25); border-top-color: var(--primary-color); border-radius: 50%; animation: spin .8s linear infinite; }
  .spinner.small { width: 14px; height: 14px; border-width: 2px; }
  @keyframes spin { to { transform: rotate(360deg); } }

  .backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.5); z-index: 1000; display: flex; align-items: center; justify-content: center; padding: 16px; }
  .dialog { background: var(--card-background-color, #fff); color: var(--primary-text-color); border-radius: 16px; padding: 20px; width: min(560px, 100%); max-height: calc(100vh - 32px); overflow: auto; box-shadow: 0 8px 32px rgba(0,0,0,.35); display: flex; flex-direction: column; gap: 12px; }
  .dialog.browse, .dialog.image { width: min(860px, 100%); }
  .dialog p { margin: 0; color: var(--secondary-text-color); }
  .dialog-actions { display: flex; gap: 8px; align-items: center; justify-content: flex-end; flex-wrap: wrap; margin-top: 4px; }
  .crumbs { display: flex; align-items: center; flex-wrap: wrap; gap: 2px; color: var(--secondary-text-color); }
  .crumb { border: none; background: none; color: var(--primary-color); padding: 2px 4px; }
  .crumb:last-child { color: var(--primary-text-color); font-weight: 500; }
  .browse-body { min-height: 200px; max-height: 60vh; overflow: auto; }
  .grid.browse { grid-template-columns: repeat(auto-fill, minmax(110px, 1fr)); }
  .folder { aspect-ratio: 1; border-radius: 10px; border: 1px solid var(--divider-color); background: var(--secondary-background-color); display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 4px; padding: 6px; overflow: hidden; }
  .folder ha-icon { --mdc-icon-size: 44px; color: var(--primary-color); }
  .folder img { display: none; height: 70%; width: auto; max-width: 100%; border-radius: 6px; object-fit: contain; }
  .folder img.loaded { display: block; }
  .folder img.loaded ~ ha-icon, .folder ha-icon:has(~ img.loaded) { display: none; }
  .folder span { font-size: .8rem; text-align: center; overflow: hidden; text-overflow: ellipsis; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
  .tile.pick { cursor: pointer; }
  .tile.pick .tile-title { position: absolute; left: 0; right: 0; bottom: 0; padding: 14px 6px 4px; background: linear-gradient(transparent, rgba(0,0,0,.7)); color: #fff; }
  .tile.pick.in-list:not(.selected) img { opacity: .45; }
  .in-list-tag { position: absolute; top: 6px; left: 6px; z-index: 1; background: rgba(0,0,0,.65); color: #fff; font-size: .7rem; padding: 1px 7px; border-radius: 10px; }
  .tile.pick.selected { border-color: var(--primary-color); }
  .check { position: absolute; top: 4px; right: 4px; color: #fff; filter: drop-shadow(0 0 2px rgba(0,0,0,.8)); }
  .tile.pick.selected .check { color: var(--primary-color); filter: none; background: #fff; border-radius: 50%; display: flex; }
  .page-tile { width: 100%; height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px; padding: 8px 8px 34px; box-sizing: border-box; color: var(--primary-color); background: linear-gradient(135deg, rgba(var(--rgb-primary-color, 3,169,244), .08), rgba(var(--rgb-primary-color, 3,169,244), .18)); }
  .page-tile ha-icon { --mdc-icon-size: 40px; }
  .page-tile span { font-size: 11px; color: var(--secondary-text-color); word-break: break-all; text-align: center; line-height: 1.2; max-height: 2.4em; overflow: hidden; }
  .tile img.over, .frame img.over { position: absolute; inset: 0; }
  .frame.original { position: relative; }
  .ai-tile { color: var(--accent-color, #9c27b0); }
  .ai-badge, .adj-badge { position: absolute; top: 6px; right: 6px; width: 22px; height: 22px; border-radius: 50%; display: flex; align-items: center; justify-content: center; background: rgba(0,0,0,.55); color: #fff; --mdc-icon-size: 14px; }
  .adj-badge { right: 32px; }
  .tile.ai .live { right: 32px; }
  .dialog textarea { font: inherit; font-size: 1rem; color: var(--primary-text-color); background: var(--card-background-color, var(--secondary-background-color)); border: 1px solid var(--divider-color); border-radius: 8px; padding: 8px 10px; width: 100%; box-sizing: border-box; resize: vertical; }
  .dialog.ai { width: min(760px, 100%); }
  .ideas { display: flex; flex-wrap: wrap; gap: 6px; }
  .ideas .chip { font-size: .8rem; }
  .seg.wide { align-self: flex-start; }
  .seg button ha-icon { --mdc-icon-size: 18px; margin-right: 4px; vertical-align: -3px; }
  .check-row { display: flex; align-items: center; gap: 6px; font-size: .9rem; color: var(--primary-text-color); }
  .restyle-source { display: flex; gap: 12px; align-items: center; }
  .restyle-source img { width: 72px; height: 72px; object-fit: cover; border-radius: 8px; opacity: 0; transition: opacity .25s; }
  .restyle-source img.loaded { opacity: 1; }
  details.adjust { border: 1px solid var(--divider-color); border-radius: 12px; padding: 8px 12px; display: flex; flex-direction: column; gap: 10px; }
  details.adjust[open] { padding-bottom: 12px; }
  details.adjust summary { cursor: pointer; display: flex; align-items: center; gap: 6px; font-weight: 500; list-style: none; }
  details.adjust summary::-webkit-details-marker { display: none; }
  details.adjust > * + * { margin-top: 10px; }
  .group-title { font-size: .8rem; font-weight: 500; text-transform: uppercase; letter-spacing: .04em; color: var(--secondary-text-color); }
  details.sub-group summary { cursor: pointer; font-size: .8rem; font-weight: 500; text-transform: uppercase; letter-spacing: .04em; color: var(--secondary-text-color); }
  details.sub-group .sliders { margin-top: 8px; }
  .slider small { font-size: .75rem; color: var(--secondary-text-color); }
  .slider label.auto { display: inline-flex; align-items: center; gap: 2px; margin-left: 6px; font-size: .8rem; color: var(--secondary-text-color); cursor: pointer; }
  .slider label.auto input { margin: 0; }
  .slider input[type="range"]:disabled { opacity: .45; }
  .epaper-row { align-items: center; gap: 8px; padding: 6px 10px; border-radius: 8px; background: var(--secondary-background-color); font-size: .9rem; }
  .sliders { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 20px; }
  @media (max-width: 600px) { .sliders { grid-template-columns: 1fr; } }
  .slider { display: flex; align-items: center; gap: 8px; font-size: .85rem; color: var(--secondary-text-color); }
  .slider span { width: 150px; flex-shrink: 0; }
  .slider output { width: 36px; text-align: right; font-variant-numeric: tabular-nums; color: var(--primary-text-color); }
  .link.small { font-size: .8rem; display: inline-flex; align-items: center; gap: 2px; vertical-align: middle; --mdc-icon-size: 16px; }
  .row.center, .hint.center { justify-content: center; text-align: center; }
  .dialog.page input[type="text"], .dialog.page input[type="number"] { width: 100%; box-sizing: border-box; }
  .preview-pair { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; align-items: center; }
  @media (max-width: 600px) { .preview-pair { grid-template-columns: 1fr; } }
  figure { margin: 0; display: flex; flex-direction: column; gap: 4px; align-items: center; }
  figcaption { font-size: .8rem; color: var(--secondary-text-color); }
  .seg { display: inline-flex; border: 1px solid var(--divider-color); border-radius: 18px; overflow: hidden; flex-wrap: wrap; }
  .seg button { border: none; background: none; padding: 7px 12px; color: var(--primary-text-color); font-size: .9rem; }
  .seg button + button { border-left: 1px solid var(--divider-color); }
  .seg button.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
`;

if (!customElements.get("opendisplay-gallery-card")) {
  customElements.define("opendisplay-gallery-card", OpenDisplayGalleryCard);
  customElements.define("opendisplay-gallery-card-editor", OpenDisplayGalleryCardEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "opendisplay-gallery-card",
    name: "OpenDisplay Gallery",
    description: "Now Showing, playlists, uploads and schedules for OpenDisplay e-paper screens.",
    preview: false,
    documentationURL: "https://github.com/LukeBH/ha_opendisplay",
  });
  console.info(`%c OPENDISPLAY-GALLERY-CARD %c ${CARD_VERSION} `, "background:#222;color:#fff", "background:#03a9f4;color:#fff");
}
