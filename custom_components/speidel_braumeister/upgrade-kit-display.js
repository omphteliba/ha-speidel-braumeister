// Lovelace card for the real 800 × 480 touchscreen. No device credentials enter the browser.
const germanLabels = {
  "Live display": "Live-Display",
  "Pause": "Pause",
  "Resume": "Fortsetzen",
  "Pause live display": "Livebild pausieren",
  "Resume live display": "Livebild fortsetzen",
  "Braumeister touchscreen controller V2": "Braumeister mit Touchscreen-Steuerung V2",
  "Live display of the touchscreen controller V2": "Livebild der Touchscreen-Steuerung V2",
  "Home Assistant disconnected": "HA-Verbindung unterbrochen",
  "Could not load the image": "Bild konnte nicht geladen werden",
  "Select the display entity for the touchscreen controller V2 (image.…).": "Bitte die Display-Entität der Touchscreen-Steuerung V2 wählen (image.…).",
  "Connecting…": "Verbinde …",
  "Display unavailable": "Display nicht erreichbar",
  "Paused": "Pausiert",
  "Reconnecting…": "Display verbindet neu …",
  "Control enabled": "Bedienbar",
  "View only": "Nur Anzeige",
  "Input expired": "Eingabe abgelaufen",
  "Input was not acknowledged": "Eingabe nicht bestätigt"
};

class SpeidelKitDisplay extends HTMLElement {
  constructor() {
    super();
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host { display:block }
        ha-card { overflow:hidden }
        header { padding:16px; display:flex; flex-wrap:wrap; align-items:baseline; gap:4px 12px }
        h2 { margin:0; font:var(--ha-font-title-large,500 1.25rem/1.4 var(--primary-font-family,sans-serif)) }
        output { margin-inline-start:auto; color:var(--secondary-text-color); font-size:.875rem }
        button { color:var(--primary-color); background:transparent; border:1px solid var(--divider-color);
          border-radius:var(--ha-border-radius-sm,8px); font:inherit; padding:5px 9px; cursor:pointer }
        .screen { position:relative; aspect-ratio:5 / 3; background:var(--secondary-background-color);
          user-select:none; -webkit-user-select:none; -webkit-touch-callout:none; }
        .screen[data-control] { cursor:pointer; touch-action:none }
        img { position:absolute; inset:0; width:100%; height:100%; pointer-events:none; display:block }
        img:not([src]) { visibility:hidden }
      </style>
      <ha-card><header><h2></h2><output role="status"></output><button type="button" aria-label="Pause live display">Pause</button></header>
        <div class="screen" role="group" aria-label="Braumeister touchscreen controller V2">
          <img alt="Live display of the touchscreen controller V2" draggable="false">
        </div></ha-card>`;
    this.surface = root.querySelector(".screen");
    this.image = root.querySelector("img");
    this.status = root.querySelector("output");
    this.heading = root.querySelector("h2");
    this.german = navigator.language.toLowerCase().startsWith("de");
    this.pauseButton = root.querySelector("button");
    this.updateLabels();
    this.pauseButton.addEventListener("click", () => {
      this.paused = !this.paused;
      this.updateLabels();
      if (this.paused) this.stop();
      else this.updateWatch();
    });
    this.epoch = 0;
    this.gesture = 0;
    this.queue = Promise.resolve();
    this.pointer = null;
    this.visible = false;
    this.onVisibility = () => this.updateWatch();
    this.onDisconnect = () => this.stop("Home Assistant disconnected");
    this.onReady = () => this.updateWatch();
    this.onBlur = () => this.cancel();
    this.surface.addEventListener("pointerdown", e => this.down(e));
    this.surface.addEventListener("pointermove", e => this.move(e));
    this.surface.addEventListener("pointerup", e => this.up(e));
    for (const kind of ["pointercancel", "lostpointercapture"]) {
      this.surface.addEventListener(kind, e => { if (e.pointerId === this.pointer) this.cancel(); });
    }
    this.surface.addEventListener("wheel", e => this.wheel(e), { passive: false });
    this.surface.addEventListener("contextmenu", e => { if (this.control) e.preventDefault(); });
    this.image.addEventListener("error", () => { if (this.image.hasAttribute("src")) this.retry("Could not load the image"); });
  }

  text(message) {
    return this.german ? (germanLabels[message] || message) : message;
  }

  updateLabels() {
    this.heading.textContent = this.cardTitle || this.text("Live display");
    this.pauseButton.textContent = this.text(this.paused ? "Resume" : "Pause");
    this.pauseButton.setAttribute("aria-label", this.text(this.paused ? "Resume live display" : "Pause live display"));
    this.surface.setAttribute("aria-label", this.text("Braumeister touchscreen controller V2"));
    this.image.alt = this.text("Live display of the touchscreen controller V2");
    if (this.statusMessage) this.status.textContent = this.text(this.statusMessage);
  }

  setStatus(message) {
    this.statusMessage = message;
    this.status.textContent = this.text(message);
  }

  setConfig(config) {
    if (!/^image\.[a-z0-9_]+$/.test(config.entity || "")) {
      throw new Error(this.text("Select the display entity for the touchscreen controller V2 (image.…)."));
    }
    if (this.entity !== config.entity) this.stop();
    this.entity = config.entity;
    this.cardTitle = config.title;
    this.updateLabels();
    this.updateWatch();
  }

  set hass(hass) {
    const language = hass.locale?.language || hass.language || navigator.language;
    const german = language.toLowerCase().startsWith("de");
    if (german !== this.german) {
      this.german = german;
      this.updateLabels();
    }
    if (this.connection === hass.connection) return;
    this.detachConnection();
    this.stop();
    this.connection = hass.connection;
    if (this.isConnected) this.attachConnection();
    this.updateWatch();
  }

  attachConnection() {
    this.connection?.removeEventListener("disconnected", this.onDisconnect);
    this.connection?.removeEventListener("ready", this.onReady);
    this.connection?.addEventListener("disconnected", this.onDisconnect);
    this.connection?.addEventListener("ready", this.onReady);
  }

  detachConnection() {
    this.connection?.removeEventListener("disconnected", this.onDisconnect);
    this.connection?.removeEventListener("ready", this.onReady);
  }

  connectedCallback() {
    this.attachConnection();
    document.addEventListener("visibilitychange", this.onVisibility);
    window.addEventListener("blur", this.onBlur);
    this.observer = new IntersectionObserver(entries => {
      this.visible = entries[entries.length - 1].isIntersecting;
      this.updateWatch();
    });
    this.observer.observe(this);
  }

  disconnectedCallback() {
    this.visible = false;
    this.observer?.disconnect();
    document.removeEventListener("visibilitychange", this.onVisibility);
    window.removeEventListener("blur", this.onBlur);
    this.detachConnection();
    this.stop();
  }

  async updateWatch() {
    if (this.paused || !this.isConnected || !this.visible || document.hidden || !this.connection?.connected || !this.entity) {
      if (this.watching) this.stop();
      return;
    }
    if (this.watching || this.retryTimer) return;
    const epoch = ++this.epoch;
    this.watching = true;
    this.setStatus("Connecting…");
    try {
      const unsubscribe = await this.connection.subscribeMessage(
        frame => { if (epoch === this.epoch) this.showFrame(frame); },
        { type: "speidel_braumeister/display/subscribe", entity_id: this.entity },
        { resubscribe: false },
      );
      if (epoch === this.epoch) this.unsubscribe = unsubscribe;
      else await unsubscribe();
    } catch (error) {
      if (epoch === this.epoch) this.retry(error.message || "Display unavailable");
    }
  }

  stop(message = "Paused") {
    ++this.epoch;
    this.watching = false;
    clearTimeout(this.retryTimer);
    this.retryTimer = null;
    this.dropPointer();
    ++this.gesture;
    this.queue = Promise.resolve();
    this.setControl(false);
    this.view = null;
    this.image.removeAttribute("src");
    this.setStatus(message);
    const unsubscribe = this.unsubscribe;
    this.unsubscribe = null;
    if (unsubscribe) Promise.resolve(unsubscribe()).catch(() => {});
  }

  retry(message) {
    this.stop(message);
    this.retryTimer = setTimeout(() => {
      this.retryTimer = null;
      this.updateWatch();
    }, 2000);
  }

  showFrame(frame) {
    if (frame.ended) { this.retry("Reconnecting…"); return; }
    if (frame.error) {
      this.cancel();
      this.setControl(false);
      this.image.removeAttribute("src");
      this.setStatus(frame.error);
      return;
    }
    if (frame.image) this.image.src = "data:" + frame.mime + ";base64," + frame.image;
    this.view = frame.view;
    this.lastFrame = performance.now();
    if (!frame.control) this.cancel();
    this.setControl(Boolean(frame.control && this.image.hasAttribute("src")));
    this.setStatus(this.control ? "Control enabled" : "View only");
  }

  setControl(enabled) {
    this.control = enabled;
    this.surface.toggleAttribute("data-control", enabled);
  }

  point(event) {
    const r = this.surface.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0 || event.clientX < r.left || event.clientY < r.top
        || event.clientX >= r.right || event.clientY >= r.bottom) return null;
    return { x: Math.floor((event.clientX - r.left) * 800 / r.width),
             y: Math.floor((event.clientY - r.top) * 480 / r.height) };
  }

  send(event) {
    const view = this.view, epoch = this.epoch, gesture = this.gesture, created = performance.now();
    const job = this.queue.then(async () => {
      if (epoch !== this.epoch || gesture !== this.gesture || !view || view !== this.view) return;
      if (!this.connection?.connected || !this.control || performance.now() - this.lastFrame > 3000
          || performance.now() - created > 750) throw new Error("Input expired");
      await this.connection.sendMessagePromise({
        type: "speidel_braumeister/display/input", entity_id: this.entity, view, event
      });
    });
    this.queue = job.catch(error => {
      if (epoch === this.epoch && gesture === this.gesture) {
        this.cancel(true);
        this.setStatus(error.message || "Input was not acknowledged");
      }
    });
    return this.queue;
  }

  down(e) {
    if (!this.control || !this.image.naturalWidth || e.button !== 0) return;
    if (e.isPrimary === false || this.pointer !== null) { this.cancel(); return; }
    const p = this.point(e);
    if (!p || performance.now() - this.lastFrame > 3000) return;
    e.preventDefault();
    this.pointer = e.pointerId;
    this.surface.setPointerCapture(e.pointerId);
    this.send({ kind: "down", ...p });
    this.beat = setInterval(() => {
      if (this.beatPending) return;
      this.beatPending = true;
      this.send({ kind: "heartbeat" }).finally(() => { this.beatPending = false; });
    }, 150);
  }

  move(e) {
    if (e.pointerId !== this.pointer) return;
    const p = this.point(e);
    if (!p) { this.cancel(); return; }
    this.pendingMove = p;
    this.flushMove();
  }

  flushMove() {
    if (this.movePending || !this.pendingMove || this.pointer === null) return;
    const p = this.pendingMove;
    this.pendingMove = null;
    this.movePending = true;
    this.send({ kind: "move", ...p }).finally(() => {
      this.movePending = false;
      this.flushMove();
    });
  }

  up(e) {
    if (e.pointerId !== this.pointer) return;
    const p = this.point(e);
    if (!p) { this.cancel(); return; }
    if (this.pendingMove) this.send({ kind: "move", ...this.pendingMove });
    this.dropPointer();
    this.send({ kind: "up", ...p });
  }

  dropPointer() {
    clearInterval(this.beat);
    const pointer = this.pointer;
    this.pointer = null;
    this.pendingMove = null;
    if (pointer != null && this.surface.hasPointerCapture(pointer)) this.surface.releasePointerCapture(pointer);
  }

  cancel(force = false) {
    if (!force && this.pointer === null) return;
    this.dropPointer();
    ++this.gesture;
    const view = this.view, epoch = this.epoch;
    // Let an already transmitted down finish before cancelling it. Discard queued moves.
    this.queue = this.queue.then(() => {
      if (epoch === this.epoch && view && this.connection?.connected)
        return this.connection.sendMessagePromise({
          type: "speidel_braumeister/display/input", entity_id: this.entity, view, event: { kind: "cancel" }
        });
    }).catch(() => {});
  }

  wheel(e) {
    if (!this.control || !this.image.naturalWidth || this.pointer !== null) return;
    const p = this.point(e);
    if (!p) return;
    e.preventDefault();
    if (this.wheelPending) return;
    const unit = e.deltaMode === 1 ? 20 : e.deltaMode === 2 ? 240 : 1;
    const delta = Math.round(Math.max(-240, Math.min(240, e.deltaY * unit)));
    if (!delta) return;
    this.wheelPending = true;
    this.send({ kind: "wheel", ...p, delta }).finally(() => { this.wheelPending = false; });
  }

  getCardSize() { return 5; }
}

if (!customElements.get("speidel-kit-display")) customElements.define("speidel-kit-display", SpeidelKitDisplay);
