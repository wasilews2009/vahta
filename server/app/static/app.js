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
    issue: { open: false, room_id: "", query: "", found: [], sel: 0, user: null, reason: "", comment: "" },
    ret: { open: false, entry: null, comment: "" },
    toast: { text: "", ok: true },

    async init() {
      await Promise.all([this.loadActive(), this.loadGrid(), this.loadDirectories(), this.loadDevices()]);
      this.connectWs();
      setInterval(() => { this.now = Date.now(); this.tickWaiting(); }, 1000);
      setInterval(() => this.loadDevices(), 10000);
      setInterval(() => this.loadActive(), 60000); // оновлення тривалості/прострочення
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
        this.tickWaiting();
      } else if (event === "issued") {
        if (data.session_expires_at && this.waiting) this.waiting.expires_at = data.session_expires_at;
        this.lastEvent = `ВИДАНО: ауд. ${data.room_number} — ${data.short_name}`;
        this.refresh();
      } else if (event === "returned") {
        this.lastEvent = `ПОВЕРНУТО: ауд. ${data.room_number} (${data.short_name})`;
        this.refresh();
      } else if (event === "voided") {
        this.lastEvent = `Анульовано видачу: ауд. ${data.room_number}`;
        this.refresh();
      } else if (event === "unknown_tag") {
        this.lastEvent = `Невідома мітка: ${data.uid}`;
      } else if (event === "blocked_tag") {
        this.lastEvent = `Заблокована мітка: ${data.uid}`;
      } else if (event === "device_online") {
        this.loadDevices();
      }
    },

    tickWaiting() {
      if (!this.waiting) return;
      this.waitLeft = Math.max(0, Math.round((Date.parse(this.waiting.expires_at) - Date.now()) / 1000));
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
      this.issue = { open: true, room_id: room ? String(room.id) : "", query: "", found: [], sel: 0, user: null, reason: "", comment: "" };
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
      try {
        const e = await api("/api/keys/manual-issue", { method: "POST", body: {
          user_id: this.issue.user.id, room_id: Number(this.issue.room_id),
          reason: this.issue.reason || null, comment: this.issue.comment || null } });
        this.issue.open = false;
        this.notify(`Видано ключ від ауд. ${e.room_number}`);
        this.refresh();
      } catch (err) { this.notify(err.message, false); }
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
