// Табло вахтера. Alpine.js підключено локально (без CDN).

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch (_) {}
    if (typeof msg !== "string") msg = JSON.stringify(msg);
    throw new Error(msg);
  }
  return res.status === 204 ? null : res.json();
}

const pad = (n) => String(n).padStart(2, "0");

function dashboard() {
  return {
    tab: "active",
    active: [], grid: [], logs: [], users: [], rooms: [], devices: [],
    wsOnline: false, waiting: null, waitLeft: 0, lastEvent: "", now: Date.now(),
    f: { date_from: new Date().toISOString().slice(0, 10), date_to: "", room_id: "", user_id: "", mode: "" },
    reasons: ["Забув перепустку", "Не спрацювала мітка", "Заміна викладача"],
    issue: { open: false, room_ids: [], pick: "", query: "", found: [], sel: 0, user: null, reason: "", comment: "" },
    ret: { open: false, entry: null, comment: "" },
    toast: { text: "", ok: true },
    // табло: інтерактив і анімації
    waitTotal: 0, filter: "all", q: "", flash: {}, spot: null, feed: [], slider: { left: 4, width: 0 },
    sound: localStorage.getItem("vahta.sound") === "1",
    filters: [
      { id: "all", label: "Усі" }, { id: "available", label: "На вахті" },
      { id: "issued", label: "Видані" }, { id: "overdue", label: "Прострочені" },
    ],

    async init() {
      await Promise.all([this.loadActive(), this.loadGrid(), this.loadDirectories(), this.loadDevices()]);
      this.connectWs();
      setInterval(() => { this.now = Date.now(); this.tickWaiting(); }, 1000);
      setInterval(() => this.loadDevices(), 10000);
      setInterval(() => this.loadActive(), 60000); // оновлення тривалості/прострочення
      window.addEventListener("resize", () => this.updateSlider());
    },

    connectWs() {
      const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/dashboard`);
      ws.onopen = () => { this.wsOnline = true; this.loadActive(); this.loadGrid(); };
      ws.onclose = () => { this.wsOnline = false; setTimeout(() => this.connectWs(), 3000); };
      ws.onmessage = (m) => this.onEvent(JSON.parse(m.data));
      setInterval(() => ws.readyState === 1 && ws.send("ping"), 25000);
    },

    onEvent({ event, data }) {
      if (event === "wait_key") {
        this.waiting = data;
        this.waitTotal = 0;
        this.tickWaiting();
        this.beep([660]);
      } else if (event === "issued") {
        if (data.session_expires_at && this.waiting) { this.waiting.expires_at = data.session_expires_at; this.waitTotal = 0; }
        this.lastEvent = `ВИДАНО: ауд. ${data.room_number} — ${data.short_name}`;
        this.announce("issued", "🔑", "Видано", data.room_number, data.short_name || data.full_name);
        this.refresh();
      } else if (event === "returned") {
        this.lastEvent = `ПОВЕРНУТО: ауд. ${data.room_number} (${data.short_name})`;
        this.announce("returned", "✅", "Повернуто", data.room_number, data.short_name || data.full_name);
        this.refresh();
      } else if (event === "voided") {
        this.lastEvent = `Анульовано видачу: ауд. ${data.room_number}`;
        this.announce("void", "↺", "Анульовано", data.room_number, data.short_name || "");
        this.refresh();
      } else if (event === "denied") {
        this.lastEvent = `НЕМАЄ ДОСТУПУ: ауд. ${data.room_number} — ${data.user_name}`;
        this.announce("warn", "⛔", "Немає доступу", data.room_number, `${data.user_name}: ${data.reason}`);
      } else if (event === "unknown_tag") {
        this.lastEvent = `Невідома мітка: ${data.uid}`;
        this.announce("warn", "❓", "Невідома мітка", "?", data.uid);
      } else if (event === "blocked_tag") {
        this.lastEvent = `Заблокована мітка: ${data.uid}`;
        this.announce("warn", "⛔", "Заблокована мітка", "⛔", data.uid);
      } else if (event === "device_online") {
        this.pushFeed("device", "📡", `Термінал ${data.device_id}`, "на зв'язку");
        this.loadDevices();
      }
    },

    tickWaiting() {
      if (!this.waiting) return;
      this.waitLeft = Math.max(0, Math.round((Date.parse(this.waiting.expires_at) - Date.now()) / 1000));
      if (this.waitLeft > this.waitTotal) this.waitTotal = this.waitLeft;
      if (this.waitLeft <= 0) this.waiting = null;
    },

    refresh() { this.loadActive(); this.loadGrid(); if (this.tab === "log") this.loadLogs(); },
    async loadActive() { try { this.active = await api("/api/keys/active"); } catch (e) {} },
    async loadGrid() { try { this.grid = await api("/api/rooms/status"); } catch (e) {} },
    async loadDevices() { try { this.devices = await api("/api/devices"); } catch (e) { this.devices = []; } },
    async loadDirectories() {
      [this.users, this.rooms] = await Promise.all([api("/api/users"), api("/api/rooms")]);
    },
    logQuery() {
      const p = new URLSearchParams();
      for (const [k, v] of Object.entries(this.f)) if (v) p.set(k, v);
      return p.toString();
    },
    async loadLogs() { this.logs = await api("/api/logs?" + this.logQuery()); },
    exportLogs(format) { location.href = `/api/logs/export?format=${format}&` + this.logQuery(); },

    // ----- ручна видача -----
    openIssue(room) {
      this.issue = { open: true, room_ids: room ? [String(room.id)] : [], pick: "", query: "", found: [], sel: 0, user: null, reason: "", comment: "" };
      this.$nextTick(() => this.$refs.userInput.focus());
    },
    async searchUsers() {
      this.issue.user = null;
      const q = this.issue.query.trim();
      this.issue.found = q.length >= 2 ? await api("/api/users?limit=10&q=" + encodeURIComponent(q)) : [];
      this.issue.sel = 0;
    },
    pickUser(u) { this.issue.user = u; this.issue.query = u.full_name; this.issue.found = []; },
    async submitIssue() {
      const done = [], errors = [];
      for (const id of this.issue.room_ids) {
        try {
          const e = await api("/api/keys/manual-issue", { method: "POST", body: {
            user_id: this.issue.user.id, room_id: Number(id),
            reason: this.issue.reason || null, comment: this.issue.comment || null } });
          done.push(e.room_number);
        } catch (err) { errors.push(err.message); }
      }
      this.refresh();
      if (errors.length) {
        this.issue.room_ids = this.issue.room_ids.filter((id) => !done.includes(this.roomById(id)?.room_number));
        this.notify(errors.join("; "), false);
      } else {
        this.issue.open = false;
        this.notify(done.length > 1 ? `Видано ключі: ауд. ${done.join(", ")}` : `Видано ключ від ауд. ${done[0]}`);
      }
    },
    // ----- права доступу (дублює Room.access_denied_reason на сервері) -----
    roomById(id) { return this.grid.find((r) => String(r.id) === String(id)); },
    denyReason(room, user) {
      if (!room || !user) return "";
      const listed = (room.allowed_user_ids || []).includes(user.id);
      if (user.category === "agp") return room.agp_allowed || (room.restricted && listed) ? "" : `ауд. ${room.room_number} закрита для АГП`;
      return room.restricted && !listed ? `ауд. ${room.room_number}: немає в переліку дозволених` : "";
    },
    get issueDenied() {
      if (!this.issue.user) return [];
      return this.issue.room_ids.map((id) => this.denyReason(this.roomById(id), this.issue.user)).filter(Boolean);
    },

    // ----- повернення / скасування -----
    openReturn(entry) { this.ret = { open: true, entry, comment: "" }; },
    async submitReturn() {
      try {
        await api("/api/keys/manual-return", { method: "POST", body: { log_id: this.ret.entry.id, comment: this.ret.comment || null } });
        this.ret.open = false;
        this.notify(`Ключ від ауд. ${this.ret.entry.room_number} повернуто`);
        this.refresh();
      } catch (err) { this.notify(err.message, false); }
    },
    canVoid(e) { return e.is_manual && !e.is_void && this.now - Date.parse(e.issued_at) < 5 * 60 * 1000; },
    async voidIssue(e) {
      try {
        await api(`/api/keys/${e.id}/void`, { method: "POST" });
        this.notify(`Видачу ауд. ${e.room_number} анульовано`);
        this.refresh();
      } catch (err) { this.notify(err.message, false); }
    },

    // ----- табло: обчислювані дані -----
    get clock() {
      const d = new Date(this.now);
      return { h: pad(d.getHours()), m: pad(d.getMinutes()), s: pad(d.getSeconds()),
        date: d.toLocaleDateString("uk-UA", { weekday: "long", day: "numeric", month: "long", year: "numeric" }).replace(/^./, (c) => c.toUpperCase()) };
    },
    get stats() {
      let total = 0, free = 0;
      for (const r of this.grid) { total += r.copies_total; free += r.copies_available; }
      const late = this.active.filter((e) => e.overdue).length;
      return { total, free, out: this.active.length, late, pct: total ? Math.round((free / total) * 100) : 0 };
    },
    get floors() { return [...new Set(this.grid.map((r) => r.floor).filter(Boolean))]; },
    plural(n, one, few, many) {
      const m10 = n % 10, m100 = n % 100;
      return m10 === 1 && m100 !== 11 ? one : m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14) ? few : many;
    },
    tileState(r) { return r.issued.some((i) => i.overdue) ? "overdue" : r.state; },
    tileTitle(r) {
      const access = [r.restricted && `🔒 Обмежений доступ: ${r.allowed_user_ids.map((id) => this.userName(id)).join(", ") || "перелік порожній"}`,
        !r.agp_allowed && "АГП не дозволено"].filter(Boolean).join("\n");
      const note = (r.note ? `${r.note}\n` : "") + (access ? `${access}\n` : "") + (r.note || access ? "\n" : "");
      if (r.state === "no_keys") return note + "Для аудиторії не зареєстровано брелок";
      if (r.state === "available") return note + "Натисніть, щоб видати ключ вручну";
      return note + r.issued.map((i) => `${i.full_name}, з ${this.fmtTime(i.issued_at)}`).join("\n") + "\nНатисніть, щоб оформити повернення";
    },
    get issueRoomNote() {
      const r = this.roomById(this.issue.room_ids[this.issue.room_ids.length - 1]);
      return (r && r.note) || "";
    },
    matches(r, f) {
      const st = this.tileState(r);
      if (f === "available") return r.state === "available";
      if (f === "issued") return r.issued.length > 0;
      if (f === "overdue") return st === "overdue";
      return true;
    },
    countBy(f) { return this.grid.filter((r) => this.matches(r, f)).length; },
    get gridGroups() {
      const q = this.q.trim().toLowerCase();
      const rooms = this.grid.filter((r) => this.matches(r, this.filter) && (!q ||
        r.room_number.toLowerCase().includes(q) || (r.note || "").toLowerCase().includes(q) || r.issued.some((i) => (i.full_name || "").toLowerCase().includes(q))));
      const groups = new Map();
      for (const r of rooms) {
        const b = r.floor || "";
        if (!groups.has(b)) groups.set(b, []);
        groups.get(b).push(r);
      }
      return [...groups].map(([name, rooms]) => ({ name, rooms }));
    },

    // ----- табло: взаємодія -----
    setTab(t) {
      this.tab = t;
      if (t === "grid") this.loadGrid();
      if (t === "log") this.loadLogs();
    },
    showGrid(f) { this.filter = f; this.setTab("grid"); },
    updateSlider() {
      const btn = this.$refs.seg && this.$refs.seg.querySelector(`[data-tab="${this.tab}"]`);
      if (btn) this.slider = { left: btn.offsetLeft, width: btn.offsetWidth };
    },
    hotkey(e) {
      const typing = /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName);
      if (typing || e.ctrlKey || e.metaKey || e.altKey || this.issue.open || this.ret.open) return;
      const k = e.key.toLowerCase();
      if (k === "1") this.setTab("active");
      else if (k === "2") this.setTab("grid");
      else if (k === "3") this.setTab("log");
      else if (k === "n" || k === "т") { e.preventDefault(); this.openIssue(); }
      else if (k === "f" || k === "а") this.toggleFullscreen();
      else if (k === "/" || k === ".") { e.preventDefault(); this.setTab("grid"); this.$nextTick(() => this.$refs.search.focus()); }
    },
    toggleFullscreen() {
      if (document.fullscreenElement) document.exitFullscreen();
      else if (document.documentElement.requestFullscreen) document.documentElement.requestFullscreen().catch(() => {});
    },
    spotlight(e) {
      const t = e.target.closest && e.target.closest(".tile");
      if (!t) return;
      const b = t.getBoundingClientRect();
      t.style.setProperty("--mx", `${e.clientX - b.left}px`);
      t.style.setProperty("--my", `${e.clientY - b.top}px`);
    },
    // плавний відлік чисел у лічильниках
    countTo(el, to) {
      const from = Number(el.dataset.v || 0);
      el.dataset.v = to;
      if (from === to || matchMedia("(prefers-reduced-motion: reduce)").matches) { el.textContent = to; return; }
      const t0 = performance.now(), dur = 700;
      const step = (t) => {
        const p = Math.min(1, (t - t0) / dur), ease = 1 - Math.pow(1 - p, 3);
        el.textContent = Math.round(from + (to - from) * ease);
        if (p < 1 && Number(el.dataset.v) === to) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    },
    pushFeed(kind, icon, title, sub) {
      const d = new Date();
      this.feed = [{ id: d.getTime() + Math.random(), kind, icon, title, sub, time: `${pad(d.getHours())}:${pad(d.getMinutes())}` },
        ...this.feed].slice(0, 30);
    },
    announce(kind, icon, title, room, name) {
      const isRoom = kind === "issued" || kind === "returned" || kind === "void";
      this.pushFeed(kind, icon, isRoom ? `${title}: ауд. ${room}` : title, name || "");
      this.spot = { kind, title, room, name };
      clearTimeout(this._spot);
      this._spot = setTimeout(() => (this.spot = null), 4000);
      if (isRoom) {
        this.flash = { ...this.flash, [room]: kind === "void" ? "returned" : kind };
        setTimeout(() => { const f = { ...this.flash }; delete f[room]; this.flash = f; }, 2600);
      }
      this.beep(kind === "issued" ? [523, 784] : kind === "returned" ? [784, 523] : [220, 180]);
    },
    toggleSound() {
      this.sound = !this.sound;
      localStorage.setItem("vahta.sound", this.sound ? "1" : "0");
      if (this.sound) this.beep([523, 659, 784]);
    },
    beep(freqs) {
      if (!this.sound) return;
      try {
        this._ac = this._ac || new (window.AudioContext || window.webkitAudioContext)();
        const ac = this._ac;
        freqs.forEach((f, i) => {
          const o = ac.createOscillator(), g = ac.createGain(), t = ac.currentTime + i * 0.12;
          o.type = "sine"; o.frequency.value = f;
          g.gain.setValueAtTime(0.0001, t);
          g.gain.exponentialRampToValueAtTime(0.18, t + 0.02);
          g.gain.exponentialRampToValueAtTime(0.0001, t + 0.18);
          o.connect(g).connect(ac.destination); o.start(t); o.stop(t + 0.2);
        });
      } catch (_) {}
    },

    userName(id) { return (this.users.find((u) => u.id === id) || {}).short_name || `#${id}`; },

    tileClick(r) {
      if (r.state === "available") this.openIssue(r);
      else if (r.state === "issued" && r.issued.length) this.openReturn(r.issued[0]);
    },

    notify(text, ok = true) {
      this.toast = { text, ok };
      clearTimeout(this._t);
      this._t = setTimeout(() => (this.toast.text = ""), 3500);
    },

    // ----- форматування -----
    fmtTime(iso) { const d = new Date(iso); return `${pad(d.getHours())}:${pad(d.getMinutes())}`; },
    fmtDateTime(iso) { const d = new Date(iso); return `${pad(d.getDate())}.${pad(d.getMonth() + 1)} ${pad(d.getHours())}:${pad(d.getMinutes())}`; },
    fmtSeconds(s) { const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h} год ${m} хв` : `${m} хв`; },
    fmtDuration(iso) { return this.fmtSeconds(Math.max(0, (this.now - Date.parse(iso)) / 1000)); },
  };
}
