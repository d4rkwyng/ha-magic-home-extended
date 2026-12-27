/* A card that paints the lights of a string one by one. */

const PER_ROW = 10;
const MAX_COLORS = 32;
const MAX_UNDO = 50;
const RETRY_MS = 5000;
const PALETTE = [
  ["Red", "#ff0000"],
  ["Green", "#00ff00"],
  ["Blue", "#0000ff"],
  ["Yellow", "#ffff00"],
  ["Magenta", "#ff00ff"],
  ["Cyan", "#00ffff"],
  ["White", "#ffffff"],
];
const EFFECT_NAMES = {
  static: "None",
  flowing: "Flowing",
  twinkling_stars: "Twinkling stars",
  twinkling_stars_2: "Twinkling stars 2",
  stars_wink: "Stars wink",
  accumulate: "Accumulate",
};

const toRgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const toHex = (light) =>
  "#" + light.slice(0, 3).map((part) => part.toString(16).padStart(2, "0")).join("");
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/* Create an element. Text is never parsed as HTML. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== "list") node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children);
  return node;
}

/* [0, 1, 2, 5] becomes "1-3,6". */
function toRanges(indexes) {
  const parts = [];
  for (let i = 0; i < indexes.length; i++) {
    const start = indexes[i];
    while (indexes[i + 1] === indexes[i] + 1) i++;
    parts.push(start === indexes[i] ? `${start + 1}` : `${start + 1}-${indexes[i] + 1}`);
  }
  return parts.join(",");
}

const STYLE = `
  .body { padding: 16px; display: grid; gap: 16px; }
  .head { display: flex; align-items: center; gap: 8px; }
  .title { flex: 1; font-size: 1.25em; }
  .count { color: var(--secondary-text-color); }
  button, select, input[type="text"] {
    font: inherit; color: var(--primary-text-color); min-height: 40px;
    background: var(--secondary-background-color);
    border: 1px solid var(--divider-color); border-radius: 10px; padding: 0 12px;
    box-sizing: border-box;
  }
  button { cursor: pointer; }
  button:disabled { opacity: 0.4; cursor: default; }
  :focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  button[aria-pressed="true"] { border: 2px solid var(--primary-color); }
  button.main {
    background: var(--primary-color); color: var(--text-primary-color, #fff);
    border-color: transparent; font-weight: 500; min-height: 48px;
  }
  .string {
    container-type: inline-size; width: 100%; max-width: 520px; margin: 0 auto;
    user-select: none; -webkit-user-select: none; -webkit-touch-callout: none;
  }
  .lights { --d: 7cqw; --line: var(--divider-color); padding: 0 7cqw; }
  .row { display: grid; grid-template-columns: repeat(${PER_ROW}, 1fr); position: relative; }
  /* A finger that starts sideways paints. Up and down scrolls the page. */
  .cell { display: grid; justify-items: center; position: relative; touch-action: pan-y; }
  .cell.joined::before {
    content: ""; position: absolute; top: calc(var(--d) / 2 - 1px); height: 2px;
    width: 100%; background: var(--line);
  }
  .cell.joined.from-left::before { right: 50%; }
  .cell.joined.from-right::before { left: 50%; }
  .turn {
    position: absolute; top: calc(var(--d) / 2 - 1px); height: 100%; width: 5cqw;
    border: 2px solid var(--line); box-sizing: border-box; pointer-events: none;
  }
  .turn.right { left: calc(100% - 4.3cqw); border-left: 0; border-radius: 0 3cqw 3cqw 0; width: 8cqw; }
  .turn.left { right: calc(100% - 4.3cqw); border-right: 0; border-radius: 3cqw 0 0 3cqw; width: 8cqw; }
  .dot {
    width: var(--d); height: var(--d); min-height: 0; padding: 0; border-radius: 50%;
    border: 1px solid var(--secondary-text-color); position: relative; z-index: 1;
    /* Dark in every theme, so that off never looks like white */
    background: #48484f; touch-action: pan-y;
  }
  .number {
    height: 16px; line-height: 16px; font-size: 11px; color: var(--secondary-text-color);
  }
  .tools { display: flex; flex-wrap: wrap; gap: 8px; }
  .swatch { width: 40px; padding: 0; border-radius: 50%; }
  .swatch[aria-pressed="true"] {
    border: 3px solid var(--card-background-color, #1c1c1c);
    box-shadow: 0 0 0 3px var(--primary-color);
  }
  .custom { position: relative; display: inline-flex; align-items: center; gap: 8px; }
  .custom input {
    width: 56px; height: 40px; padding: 2px; border-radius: 10px; cursor: pointer;
    background: var(--secondary-background-color); border: 1px solid var(--divider-color);
  }
  .setting { display: grid; grid-template-columns: 90px 1fr 48px; align-items: center; gap: 8px; }
  .setting input { width: 100%; accent-color: var(--primary-color); }
  .setting select { grid-column: 2 / 4; }
  .save { display: flex; gap: 8px; }
  .save input { flex: 1; min-width: 0; }
  .status { min-height: 1.4em; color: var(--secondary-text-color); }
  .status.error { color: var(--error-color); }
  .label { color: var(--secondary-text-color); font-size: 0.9em; margin-bottom: 6px; }
  [hidden] { display: none !important; }
`;

class MagicHomePainter extends HTMLElement {
  static getConfigForm() {
    return {
      schema: [
        {
          name: "entity",
          required: true,
          selector: { entity: { filter: { integration: "flux_led", domain: "light" } } },
        },
        { name: "title", selector: { text: {} } },
      ],
    };
  }

  static getStubConfig(hass) {
    const entity = Object.values(hass.entities || {}).find(
      (entry) => entry.platform === "flux_led" && entry.entity_id.startsWith("light.")
    );
    return { entity: entity ? entity.entity_id : "" };
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._lights = [];
    this._undo = [];
    this._redo = [];
    this._designs = {};
    this._color = PALETTE[0][1];
    this._tool = "paint";
    this._settings = { effect: "static", speed: 50, density: 80, direction: 1 };
    this._brightness = 100;
  }

  setConfig(config) {
    if (!config.entity) throw new Error("Choose a light");
    const changed = this._config && this._config.entity !== config.entity;
    this._config = config;
    if (changed) {
      this._loaded = undefined;
      this._showProblem("Loading…");
    }
    if (this._hass) this.hass = this._hass;
  }

  disconnectedCallback() {
    clearTimeout(this._retry);
  }

  connectedCallback() {
    if (this._failed) this._reload();
  }

  _reload() {
    this._loaded = undefined;
    if (this._hass) this.hass = this._hass;
  }

  /* Show why there is nothing to paint on, and try again later. */
  _fail(text) {
    this._showProblem(text);
    this._failed = true;
    clearTimeout(this._retry);
    if (this.isConnected) this._retry = setTimeout(() => this._reload(), RETRY_MS);
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._config) return;
    const state = hass.states[this._config.entity];
    const usable = state && state.state !== "unavailable";
    const effects = usable ? state.attributes.effect_list : undefined;
    // Ask again when the light comes back and when designs were changed elsewhere
    const key = `${this._config.entity}|${usable}|${(effects || []).join("|")}`;
    if (this._loaded === key) return;
    this._loaded = key;
    if (usable) this._load();
    else this._showProblem(state ? "The lights are not available." : "Light not found.");
  }

  getCardSize() {
    return 14;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  /* Data */

  async _load() {
    const loaded = this._loaded;
    const entity = this._config.entity;
    clearTimeout(this._retry);
    this._failed = false;
    let data;
    try {
      data = await this._ws("get");
    } catch (err) {
      if (loaded === this._loaded) this._fail(this._text(err));
      return;
    }
    if (loaded !== this._loaded) return;
    if (!data.count) {
      this._fail("The controller did not report how many lights it has.");
      return;
    }
    this._designs = data.designs;
    this._effects = data.effects;
    if (this._entity === entity && this._count === data.count && this._grid) {
      this._drawDesigns();
      return;
    }
    this._entity = entity;
    this._count = data.count;
    this._undo = [];
    this._redo = [];
    this._name = "";
    const draft = this._readDraft();
    this._use(draft || data.current || { lights: [] });
    this._build();
    if (data.unknown && !draft) {
      this._say("The lights show a drawing that was not made here, so its colors are not known. Send to lights replaces all of it.");
    }
  }

  _ws(command, extra = {}) {
    return this._hass.callWS({
      type: `flux_led/painter/${command}`,
      entity_id: this._config.entity,
      ...extra,
    });
  }

  _text(err) {
    return (err && err.message) || "Something went wrong.";
  }

  _use(design) {
    this._lights = Array.from({ length: this._count }, (_, i) => design.lights[i] || null);
    for (const key of Object.keys(this._settings)) {
      if (design[key] !== undefined) this._settings[key] = design[key];
    }
  }

  _design() {
    return { lights: this._lights, ...this._settings };
  }

  /* An unsent drawing survives leaving the page. */
  get _draftKey() {
    return `magic-home-painter:${this._entity}`;
  }

  _readDraft() {
    try {
      const draft = JSON.parse(localStorage.getItem(this._draftKey));
      return draft && Array.isArray(draft.lights) ? draft : null;
    } catch {
      return null;
    }
  }

  _writeDraft() {
    try {
      localStorage.setItem(this._draftKey, JSON.stringify(this._design()));
    } catch {
      /* Private mode, or no space: painting still works */
    }
  }

  /* Page */

  _showProblem(text) {
    if (this._stroke) this._strokeStop();
    this._grid = undefined;
    this.shadowRoot.replaceChildren(
      el("style", { textContent: STYLE }),
      el("ha-card", {}, el("div", { className: "body" }, el("div", { className: "status error" }, text)))
    );
  }

  _build() {
    this._undoButton = el("button", { onclick: () => this._step(this._undo, this._redo) }, "Undo");
    this._redoButton = el("button", { onclick: () => this._step(this._redo, this._undo) }, "Redo");
    this._grid = this._buildGrid();
    this._swatches = PALETTE.map(([name, hex]) =>
      el("button", {
        className: "swatch",
        title: name,
        ariaLabel: name,
        style: `background:${hex}`,
        onclick: () => this._pick(hex),
      })
    );
    this._custom = el("input", {
      type: "color",
      value: this._color,
      ariaLabel: "Custom color",
      oninput: () => this._pick(this._custom.value),
    });
    this._paintButton = el("button", { onclick: () => this._setTool("paint") }, "Paint");
    this._eraseButton = el("button", { onclick: () => this._setTool("erase") }, "Erase");
    this._effectSelect = el(
      "select",
      { ariaLabel: "Movement", onchange: () => this._change("effect", this._effectSelect.value) },
      ...this._effects.map((id) => el("option", { value: id }, EFFECT_NAMES[id] || id))
    );
    this._speed = this._slider("Speed", 0, () => this._settings.speed, (v) => this._change("speed", v));
    const brightness = this._slider("Brightness", 1, () => this._brightness, (v) => {
      this._brightness = v;
    });
    this._sendButton = el("button", { className: "main", onclick: () => this._send() }, "Send to lights");
    this._status = el("div", { className: "status", role: "status" });
    this._chips = el("div", { className: "tools" });
    this._nameInput = el("input", {
      type: "text",
      maxLength: 40,
      placeholder: "Name of this design",
      ariaLabel: "Name of this design",
      oninput: () => this._disarm(),
    });
    this._saveButton = el("button", { onclick: () => this._save() }, "Save");
    this._deleteButton = el("button", { onclick: () => this._delete() }, "Delete");

    this.shadowRoot.replaceChildren(
      el("style", { textContent: STYLE }),
      el(
        "ha-card",
        {},
        el(
          "div",
          { className: "body" },
          el(
            "div",
            { className: "head" },
            el("div", { className: "title" }, this._config.title || "Paint the lights"),
            el("div", { className: "count" }, `${this._count} lights`)
          ),
          el("div", { className: "string" }, this._grid),
          el("div", { className: "tools" }, ...this._swatches, el("label", { className: "custom" }, this._custom, "Custom")),
          el(
            "div",
            { className: "tools" },
            this._paintButton,
            this._eraseButton,
            el("button", { onclick: () => this._fill() }, "Fill all"),
            el("button", { onclick: () => this._repeat(), title: "Repeat the lights from 1 to the last lit one" }, "Repeat pattern"),
            el("button", { onclick: () => this._edit(() => this._lights.fill(null)) }, "Clear"),
            this._undoButton,
            this._redoButton
          ),
          el("div", { className: "setting" }, el("span", {}, "Movement"), this._effectSelect),
          this._speed,
          brightness,
          this._sendButton,
          this._status,
          el("div", {}, el("div", { className: "label" }, "Saved designs: tap to show on the lights"), this._chips),
          el("div", { className: "save" }, this._nameInput, this._saveButton, this._deleteButton)
        )
      )
    );
    this._pick(this._color);
    this._refresh();
    this._drawDesigns();
  }

  _slider(name, min, get, set) {
    const value = el("span");
    const input = el("input", { type: "range", min, max: 100, ariaLabel: name });
    const row = el("label", { className: "setting" }, el("span", {}, name), input, value);
    row.update = () => {
      input.value = get();
      value.textContent = `${get()}%`;
    };
    input.addEventListener("input", () => {
      set(Number(input.value));
      row.update();
    });
    row.update();
    return row;
  }

  _buildGrid() {
    this._dots = [];
    const lights = el("div", { className: "lights" });
    for (let first = 0; first < this._count; first += PER_ROW) {
      const backwards = (first / PER_ROW) % 2 === 1;
      const last = Math.min(first + PER_ROW, this._count) - 1;
      const row = el("div", { className: "row" });
      for (let index = first; index <= last; index++) {
        const place = index - first;
        const dot = el("button", { className: "dot" });
        dot.dataset.index = index;
        this._dots.push(dot);
        const atEnd = index === first || index === last;
        const cell = el(
          "div",
          { className: "cell" },
          dot,
          el("span", { className: "number" }, atEnd ? `${index + 1}` : "")
        );
        cell.style.gridColumn = backwards ? PER_ROW - place : place + 1;
        cell.style.gridRow = 1;
        if (place) cell.classList.add("joined", backwards ? "from-right" : "from-left");
        row.append(cell);
      }
      if (last < this._count - 1) {
        row.append(el("div", { className: `turn ${backwards ? "left" : "right"}` }));
      }
      lights.append(row);
    }
    lights.addEventListener("pointerdown", (ev) => this._strokeStart(ev));
    lights.addEventListener("pointermove", (ev) => this._strokeMove(ev));
    for (const end of ["pointerup", "pointercancel", "lostpointercapture"]) {
      lights.addEventListener(end, (ev) => this._strokeEnd(ev));
    }
    // Keyboard and screen readers click without a pointer
    lights.addEventListener("click", (ev) => {
      if (ev.detail === 0 && ev.target.dataset.index !== undefined) {
        this._edit(() => this._paint(Number(ev.target.dataset.index)));
      }
    });
    return lights;
  }

  _refresh() {
    this._lights.forEach((light, index) => this._drawDot(index, light));
    this._undoButton.disabled = !this._undo.length;
    this._redoButton.disabled = !this._redo.length;
    this._effectSelect.value = this._settings.effect;
    this._speed.hidden = this._settings.effect === "static";
    this._speed.update();
  }

  _drawDot(index, light) {
    const dot = this._dots[index];
    dot.style.background = light ? toHex(light) : "";
    dot.setAttribute("aria-label", `Light ${index + 1}, ${light ? toHex(light) : "off"}`);
  }

  _drawDesigns() {
    const names = Object.keys(this._designs).sort((a, b) => a.localeCompare(b));
    this._chips.replaceChildren(
      ...(names.length
        ? names.map((name) =>
            el("button", { ariaPressed: String(name === this._name), onclick: () => this._show(name) }, name)
          )
        : [el("span", { className: "count" }, "None yet")])
    );
    this._deleteButton.hidden = !this._designs[this._name];
    this._disarm();
  }

  _say(text, error = false) {
    this._status.textContent = text;
    this._status.classList.toggle("error", error);
  }

  /* Painting */

  _pick(hex) {
    this._color = hex;
    this._custom.value = hex;
    this._swatches.forEach((swatch, i) => {
      swatch.setAttribute("aria-pressed", String(PALETTE[i][1] === hex));
    });
    this._setTool("paint");
  }

  _setTool(tool) {
    this._tool = tool;
    this._paintButton.setAttribute("aria-pressed", String(tool === "paint"));
    this._eraseButton.setAttribute("aria-pressed", String(tool === "erase"));
  }

  _paint(index) {
    this._lights[index] = this._tool === "erase" || this._color === "#000000" ? null : toRgb(this._color);
    this._drawDot(index, this._lights[index]);
  }

  _snapshot() {
    return { lights: [...this._lights], settings: { ...this._settings } };
  }

  /* Run a change that can be undone. */
  _edit(change) {
    const before = this._snapshot();
    change();
    this._finish(before);
  }

  _finish(before) {
    if (!same(before, this._snapshot())) {
      this._undo.push(before);
      if (this._undo.length > MAX_UNDO) this._undo.shift();
      this._redo = [];
      this._writeDraft();
      this._say("");
    }
    this._refresh();
  }

  _step(from, to) {
    if (!from.length) return;
    to.push(this._snapshot());
    const { lights, settings } = from.pop();
    this._lights = lights;
    this._settings = settings;
    this._writeDraft();
    this._refresh();
  }

  _change(key, value) {
    this._edit(() => {
      this._settings[key] = value;
    });
  }

  _fill() {
    if (this._tool === "erase") this._setTool("paint");
    this._edit(() => this._lights.forEach((_, index) => this._paint(index)));
  }

  _repeat() {
    const length = this._lights.findLastIndex((light) => light) + 1;
    if (!length || length === this._count) {
      this._say("Paint the first few lights, then repeat them along the string.");
      return;
    }
    this._edit(() => {
      this._lights = this._lights.map((_, index) => this._lights[index % length]);
    });
  }

  _strokeStart(ev) {
    const index = this._indexAt(ev.clientX, ev.clientY);
    if (index === undefined || ev.button !== 0 || this._stroke) return;
    ev.preventDefault();
    ev.currentTarget.setPointerCapture(ev.pointerId);
    this._stroke = { id: ev.pointerId, before: this._snapshot(), x: ev.clientX, y: ev.clientY };
    this._paint(index);
  }

  _strokeMove(ev) {
    const stroke = this._stroke;
    if (!stroke || stroke.id !== ev.pointerId) return;
    // A fast drag skips lights, so look at the points in between too
    const dx = ev.clientX - stroke.x;
    const dy = ev.clientY - stroke.y;
    const steps = Math.max(1, Math.ceil(Math.hypot(dx, dy) / 6));
    for (let i = 1; i <= steps; i++) {
      const index = this._indexAt(stroke.x + (dx * i) / steps, stroke.y + (dy * i) / steps);
      if (index !== undefined) this._paint(index);
    }
    stroke.x = ev.clientX;
    stroke.y = ev.clientY;
  }

  _strokeEnd(ev) {
    if (!this._stroke || this._stroke.id !== ev.pointerId) return;
    // The finger turned out to scroll the page, so it did not mean to paint
    if (ev.type === "pointercancel") this._lights = this._stroke.before.lights;
    this._strokeStop();
  }

  _strokeStop() {
    const { before } = this._stroke;
    this._stroke = undefined;
    this._finish(before);
  }

  _indexAt(x, y) {
    const hit = this.shadowRoot.elementFromPoint(x, y);
    const cell = hit && hit.closest(".cell");
    return cell ? Number(cell.querySelector(".dot").dataset.index) : undefined;
  }

  /* Lights and designs */

  _items() {
    const groups = new Map();
    this._lights.forEach((light, index) => {
      if (!light) return;
      const key = JSON.stringify(light);
      groups.set(key, [...(groups.get(key) || []), index]);
    });
    return [
      { lights: "all", colors: "off" },
      ...[...groups].map(([key, indexes]) => {
        const [r, g, b, blink, speed] = JSON.parse(key);
        const item = { lights: toRanges(indexes), colors: [r, g, b] };
        return blink ? { ...item, blink, blink_speed: speed } : item;
      }),
    ];
  }

  /* Run one command at a time. The card may be rebuilt for another light meanwhile. */
  async _busy(text, action, done) {
    if (this._working) return false;
    const { entity } = this._config;
    const here = () => entity === this._config.entity;
    this._working = true;
    this._sendButton.disabled = true;
    this._say(text);
    try {
      await action();
      if (here()) this._say(typeof done === "function" ? done() : done);
      return here();
    } catch (err) {
      if (here()) this._say(this._text(err), true);
      return false;
    } finally {
      this._working = false;
      this._sendButton.disabled = false;
    }
  }

  _tooManyColors() {
    const colors = new Set(this._lights.map((light) => JSON.stringify(light)));
    if (colors.size <= MAX_COLORS) return false;
    this._say(`Use at most ${MAX_COLORS} different colors. Off counts as one.`, true);
    return true;
  }

  get _bright() {
    return Math.max(1, Math.round(this._brightness * 2.55));
  }

  _send() {
    if (this._tooManyColors()) return;
    const now = () => [this._snapshot(), this._brightness];
    const sent = now();
    this._busy(
      "Sending…",
      () =>
        this._hass.callService(
          "flux_led",
          "set_lights",
          {
            entity_id: this._config.entity,
            lights: this._items(),
            brightness: this._bright,
            effect: this._settings.effect,
            speed_pct: this._settings.speed,
            density: this._settings.density,
            direction: this._settings.direction === 2 ? "right_to_left" : "left_to_right",
          },
          undefined,
          false
        ),
      () =>
        same(sent, now())
          ? "Sent. The controller switched to individual lights."
          : "Sent. Your changes since then are not on the lights yet."
    );
  }

  _show(name) {
    const entity = this._config.entity;
    this._busy(
      `Showing ${name}…`,
      async () => {
        // It may have been changed in another browser
        const { designs } = await this._ws("get");
        if (entity !== this._config.entity) return;
        this._designs = designs;
        if (!designs[name]) {
          this._drawDesigns();
          throw new Error(`${name} was deleted.`);
        }
        this._edit(() => this._use(designs[name]));
        this._name = name;
        this._nameInput.value = name;
        this._drawDesigns();
        await this._hass.callService(
          "light",
          "turn_on",
          { entity_id: entity, effect: name, brightness: this._bright },
          undefined,
          false
        );
      },
      `Showing ${name}.`
    );
  }

  /* The first tap on a button that loses something only asks. */
  _confirmed(button, question) {
    if (this._armed === button) {
      this._disarm();
      return true;
    }
    this._disarm();
    this._armed = button;
    button.dataset.text = button.textContent;
    button.textContent = question;
    return false;
  }

  _disarm() {
    if (!this._armed) return;
    this._armed.textContent = this._armed.dataset.text;
    this._armed = undefined;
  }

  async _save() {
    const name = this._nameInput.value.trim();
    if (!name) {
      this._say("Give the design a name first.", true);
      this._nameInput.focus();
      return;
    }
    if (this._tooManyColors()) return;
    if (this._designs[name] && name !== this._name && !this._confirmed(this._saveButton, "Replace?")) return;
    const design = structuredClone(this._design());
    if (await this._busy("Saving…", () => this._ws("save", { name, design }), `Saved ${name}.`)) {
      this._designs = { ...this._designs, [name]: design };
      this._name = name;
      this._drawDesigns();
    }
  }

  async _delete() {
    const name = this._name;
    if (!this._confirmed(this._deleteButton, "Really delete?")) return;
    if (await this._busy("Deleting…", () => this._ws("delete", { name }), `Deleted ${name}.`)) {
      const { [name]: _, ...rest } = this._designs;
      this._designs = rest;
      this._name = "";
      this._nameInput.value = "";
      this._drawDesigns();
    }
  }
}

if (!customElements.get("magic-home-painter")) {
  customElements.define("magic-home-painter", MagicHomePainter);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "magic-home-painter",
    name: "Magic Home painter",
    description: "Paint the lights of a string one by one, and save designs.",
    documentationURL: "https://github.com/d4rkwyng/ha-magic-home-extended",
  });
}
