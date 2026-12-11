// Адмін-панель: довідники, реєстрація та блокування міток.

function adminPanel() {
  return {
    auth: sessionStorage.getItem("vahta_auth") || "",
    login: { user: "", pass: "" },
    tab: "tags",
    users: [], rooms: [], tags: [], devices: [],
    tag: { uid: "", kind: "card", user_id: "", room_id: "", copy_number: 1 },
    blockUid: "",
    userForm: {}, roomForm: { id: null, room_number: "", floor: "", note: "", restricted: false, agp_allowed: true, allowed_user_ids: [] },
    allowQuery: "",
    toast: { text: "", ok: true },

    async init() {
      this.resetUser();
      if (this.auth) await this.loadAll().catch(() => this.logout());
      this.connectWs();
    },

    async call(path, opts = {}) {
      const res = await fetch(path, {
        method: opts.method || "GET",
        headers: { "Content-Type": "application/json", Authorization: "Basic " + this.auth },
        body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      });
      if (res.status === 401) { this.logout(); throw new Error("Потрібно увійти"); }
      if (!res.ok) {
        let msg = res.statusText;
        try { const d = (await res.json()).detail; msg = typeof d === "string" ? d : JSON.stringify(d); } catch (_) {}
        throw new Error(msg);
      }
      return res.json();
    },

    async doLogin() {
      this.auth = btoa(unescape(encodeURIComponent(`${this.login.user}:${this.login.pass}`)));
      try {
        await this.call("/api/tags");
        sessionStorage.setItem("vahta_auth", this.auth);
        await this.loadAll();
      } catch (e) { this.notify("Невірний логін або пароль", false); }
    },
    logout() { this.auth = ""; sessionStorage.removeItem("vahta_auth"); },

    async loadAll() {
      [this.users, this.rooms, this.tags, this.devices] = await Promise.all([
        this.call("/api/users?include_inactive=true"),
        this.call("/api/rooms?include_inactive=true"),
        this.call("/api/tags"),
        this.call("/api/devices"),
      ]);
    },

    connectWs() {
      const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/dashboard`);
      ws.onmessage = (m) => {
        const { event, data } = JSON.parse(m.data);
        if (event === "unknown_tag") { this.tag.uid = data.uid; this.tab = "tags"; this.notify(`Зчитано нову мітку ${data.uid}`); }
      };
      ws.onclose = () => setTimeout(() => this.connectWs(), 3000);
    },

    async pullUnknown() {
      this.devices = await this.call("/api/devices");
      for (const d of this.devices) {
        try { const r = await this.call(`/api/devices/${encodeURIComponent(d.device_id)}/last-unknown`); this.tag.uid = r.uid; return; } catch (_) {}
      }
      this.notify("Невідомих міток ще не прикладали", false);
    },

    async registerTag() {
      try {
        if (this.tag.kind === "key") {
          await this.call("/api/tags/key", { method: "POST", body: { uid: this.tag.uid, room_id: Number(this.tag.room_id), copy_number: this.tag.copy_number || 1 } });
        } else {
          await this.call("/api/tags/user", { method: "POST", body: { uid: this.tag.uid, user_id: Number(this.tag.user_id), tag_type: this.tag.kind } });
        }
        this.notify("Мітку зареєстровано");
        this.tag.uid = "";
        this.tags = await this.call("/api/tags");
      } catch (e) { this.notify(e.message, false); }
    },

    async deactivate(uid) {
      if (!uid) return;
      try {
        await this.call(`/api/tags/${encodeURIComponent(uid)}/deactivate`, { method: "PATCH" });
        this.notify(`Мітку ${uid} заблоковано`);
        this.blockUid = "";
        this.tags = await this.call("/api/tags");
      } catch (e) { this.notify(e.message, false); }
    },

    // ----- працівники -----
    resetUser() { this.userForm = { id: null, full_name: "", short_name: "", department: "", phone: "", category: "staff", _autoShort: true }; },
    autoShort() {
      // «Коваленко Ігор Петрович» -> «Коваленко І.П.»
      if (!this.userForm._autoShort) return;
      const [last, first, middle] = this.userForm.full_name.trim().split(/\s+/);
      this.userForm.short_name = [last, (first ? first[0] + "." : "") + (middle ? middle[0] + "." : "")].filter(Boolean).join(" ").slice(0, 30);
    },
    editUser(u) { this.userForm = { ...u, _autoShort: false }; },
    async saveUser() {
      const { id, _autoShort, is_active, ...body } = this.userForm;
      try {
        if (id) await this.call(`/api/users/${id}`, { method: "PATCH", body });
        else await this.call("/api/users", { method: "POST", body });
        this.notify("Збережено");
        this.resetUser();
        this.users = await this.call("/api/users?include_inactive=true");
      } catch (e) { this.notify(e.message, false); }
    },
    async archiveUser(u) {
      await this.call(`/api/users/${u.id}`, { method: "DELETE" });
      this.users = await this.call("/api/users?include_inactive=true");
    },
    async restoreUser(u) {
      await this.call(`/api/users/${u.id}`, { method: "PATCH", body: { is_active: true } });
      this.users = await this.call("/api/users?include_inactive=true");
    },

    // ----- аудиторії -----
    resetRoom(floor = "") {
      this.roomForm = { id: null, room_number: "", floor, note: "", restricted: false, agp_allowed: true, allowed_user_ids: [] };
      this.allowQuery = "";
    },
    editRoom(r) {
      this.roomForm = { id: r.id, _orig: r.room_number, room_number: r.room_number, floor: r.floor || "", note: r.note || "",
        restricted: r.restricted, agp_allowed: r.agp_allowed, allowed_user_ids: [...r.allowed_user_ids] };
      this.allowQuery = "";
      this.$refs.roomCard.scrollIntoView({ behavior: "smooth", block: "center" });
      this.$nextTick(() => this.$refs.roomNum.focus());
    },
    async saveRoom() {
      const f = this.roomForm;
      const body = { room_number: f.room_number.trim(), floor: f.floor.trim() || null, note: f.note.trim() || null,
        restricted: f.restricted, agp_allowed: f.agp_allowed, allowed_user_ids: f.allowed_user_ids };
      if (!body.room_number) return;
      try {
        if (f.id) await this.call(`/api/rooms/${f.id}`, { method: "PATCH", body });
        else await this.call("/api/rooms", { method: "POST", body });
        this.notify(f.id ? `Аудиторію ${body.room_number} збережено` : `Аудиторію ${body.room_number} додано`);
        this.resetRoom(f.id ? "" : f.floor);
        this.rooms = await this.call("/api/rooms?include_inactive=true");
      } catch (e) { this.notify(e.message, false); }
    },
    async setRoomActive(r, active) {
      await this.call(`/api/rooms/${r.id}`, { method: "PATCH", body: { is_active: active } });
      this.rooms = await this.call("/api/rooms?include_inactive=true");
    },

    get allowMatches() {
      const q = this.allowQuery.trim().toLowerCase();
      if (q.length < 2) return [];
      return this.users.filter((u) => u.is_active && !this.roomForm.allowed_user_ids.includes(u.id) &&
        u.full_name.toLowerCase().includes(q)).slice(0, 8);
    },
    addAllowed(u) { this.roomForm.allowed_user_ids = [...this.roomForm.allowed_user_ids, u.id]; this.allowQuery = ""; },
    userName(id) { return (this.users.find((u) => u.id === id) || {}).full_name || "—"; },
    roomName(id) { return (this.rooms.find((r) => r.id === id) || {}).room_number || "—"; },
    notify(text, ok = true) {
      this.toast = { text, ok };
      clearTimeout(this._t);
      this._t = setTimeout(() => (this.toast.text = ""), 3500);
    },
  };
}
