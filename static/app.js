(() => {
  const WHEEL_COLORS = [
    "#0284c7", "#7c3aed", "#db2777", "#d97706", "#059669",
    "#dc2626", "#4f46e5", "#0d9488", "#ea580c", "#16a34a",
    "#9333ea", "#0891b2",
  ];

  const IDLE_LOGOUT_MS = 30 * 60 * 1000; // 30 min idle auto-logout

  const state = {
    user: null,
    ws: null,
    roomCode: null,
    room: null,
    reconnectTimer: null,
    idleTimer: null,
    manualLeave: false,
    // Wheel spin & timer animation state
    animatedRound: 0,
    spinInProgress: false,
    spinTimer: null,
    timerRaf: null,
    clockOffsetMs: 0,
    muted: false,
    lastStateKey: "",
    lastTickSec: -1,
    lastReactAt: 0,
    regAvatar: { gender: "male", base: 1, eyes: 1, mouth: 1, hair: 1, outfit: 1 },
    editAvatar: { gender: "male", base: 1, eyes: 1, mouth: 1, hair: 1, outfit: 1 },
    createLocalMode: false,
    createChallengeMode: false,
    availableCategories: [],
    selectedCategoryIds: new Set(),
  };

  const AVATAR_TABS = [
    ["base", "Cor"],
    ["eyes", "Olhos"],
    ["mouth", "Boca"],
    ["hair", "Cabelo"],
    ["outfit", "Roupa"],
  ];

  const AVATAR_POOLS = {
    male: {
      base: [1, 2, 3, 4, 5],
      eyes: [1, 2, 3, 4, 5],
      mouth: [1, 2, 3, 4, 5],
      hair: [1, 2, 3, 4, 5],
      outfit: [1, 2, 3, 4, 5],
    },
    female: {
      base: [1, 2, 3, 4, 5],
      eyes: [6, 7, 8],
      mouth: [6, 7, 8],
      hair: [6, 7, 8, 9, 10],
      outfit: [6, 7, 8, 9, 10],
    },
  };

  const GENDER_ICONS = {
    male: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10" cy="14" r="5"></circle><path d="M19 5l-5.4 5.4"></path><path d="M15 5h4v4"></path></svg>`,
    female: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="9" r="5"></circle><path d="M12 14v7"></path><path d="M9 18h6"></path></svg>`,
  };

  function normalizeAvatar(cfg) {
    const c = cfg && typeof cfg === "object" ? cfg : {};
    const gender = c.gender === "female" ? "female" : "male";
    return {
      gender,
      base: Math.min(5, Math.max(1, Number(c.base) || 1)),
      eyes: Math.min(8, Math.max(1, Number(c.eyes) || (gender === "female" ? 6 : 1))),
      mouth: Math.min(8, Math.max(1, Number(c.mouth) || (gender === "female" ? 6 : 1))),
      hair: Math.min(10, Math.max(1, Number(c.hair) || (gender === "female" ? 6 : 1))),
      outfit: Math.min(10, Math.max(1, Number(c.outfit) || (gender === "female" ? 6 : 1))),
    };
  }

  const LONG_HAIRS = new Set([2, 6, 7, 9, 10]);
  const ARMS_OUTFITS = new Set([6, 7, 9]);

  function makeFunkoAvatarEl(avatarConfig, sizeClass = "funko-sm") {
    const cfg = normalizeAvatar(avatarConfig);
    const wrap = document.createElement("div");
    wrap.className = `funko-avatar ${sizeClass}`;
    if (LONG_HAIRS.has(cfg.hair)) {
      const backHair = document.createElement("img");
      backHair.src = `/static/avatar/hair-${cfg.hair}.png`;
      backHair.alt = "";
      backHair.className = `funko-layer layer-hair-back layer-hair-${cfg.hair}`;
      wrap.appendChild(backHair);
    }
    if (ARMS_OUTFITS.has(cfg.outfit)) {
      const arms = document.createElement("img");
      arms.src = `/static/avatar/base-${cfg.base}.png`;
      arms.alt = "";
      arms.className = `funko-layer layer-base-arms layer-base-${cfg.base}`;
      wrap.appendChild(arms);
    }
    ["base", "outfit", "eyes", "mouth", "hair"].forEach((part) => {
      const img = document.createElement("img");
      img.src = `/static/avatar/${part}-${cfg[part]}.png`;
      img.alt = "";
      const extra = part === "hair" && LONG_HAIRS.has(cfg.hair) ? " layer-hair-front" : "";
      img.className = `funko-layer layer-${part} layer-${part}-${cfg[part]}${extra}`;
      wrap.appendChild(img);
    });
    return wrap;
  }

  function mountAvatarBuilder(container, cfgObj, { readOnly = false } = {}) {
    let activeTab = "base";
    if (!cfgObj.gender) cfgObj.gender = "male";

    function switchGender(g) {
      cfgObj.gender = g;
      const pool = AVATAR_POOLS[g];
      ["eyes", "mouth", "hair", "outfit"].forEach((part) => {
        if (!pool[part].includes(cfgObj[part])) {
          cfgObj[part] = pool[part][0];
        }
      });
      render();
    }

    function render() {
      container.innerHTML = "";
      const box = document.createElement("div");
      box.className = "avatar-builder";

      if (!readOnly) {
        const gRow = document.createElement("div");
        gRow.className = "gender-toggle";
        [
          ["male", "Masculino"],
          ["female", "Feminino"],
        ].forEach(([g, label]) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = `gender-btn ${g}` + (cfgObj.gender === g ? " active" : "");
          btn.innerHTML = `${GENDER_ICONS[g]} <span>${label}</span>`;
          btn.onclick = () => switchGender(g);
          gRow.appendChild(btn);
        });
        box.appendChild(gRow);
      }

      box.appendChild(makeFunkoAvatarEl(cfgObj, "funko-lg"));

      if (!readOnly) {
        const pool = AVATAR_POOLS[cfgObj.gender || "male"];

        const randBtn = document.createElement("button");
        randBtn.type = "button";
        randBtn.className = "secondary sm";
        randBtn.textContent = "Sortear Avatar Aleatório";
        randBtn.onclick = () => {
          ["base", "eyes", "mouth", "hair", "outfit"].forEach((k) => {
            const arr = pool[k];
            cfgObj[k] = arr[Math.floor(Math.random() * arr.length)];
          });
          render();
        };
        box.appendChild(randBtn);

        const tabs = document.createElement("div");
        tabs.className = "avatar-tabs";
        AVATAR_TABS.forEach(([key, label]) => {
          const t = document.createElement("button");
          t.type = "button";
          t.className = "avatar-tab" + (activeTab === key ? " active" : "");
          t.textContent = label;
          t.onclick = () => {
            activeTab = key;
            render();
          };
          tabs.appendChild(t);
        });
        box.appendChild(tabs);

        const options = pool[activeTab];
        const grid = document.createElement("div");
        grid.className = "avatar-grid";
        grid.style.gridTemplateColumns = `repeat(${options.length}, 1fr)`;
        options.forEach((idNum) => {
          const opt = document.createElement("button");
          opt.type = "button";
          opt.className = "avatar-opt" + (cfgObj[activeTab] === idNum ? " selected" : "");
          const img = document.createElement("img");
          img.src = `/static/avatar/${activeTab}-${idNum}.png`;
          img.alt = `${activeTab} ${idNum}`;
          opt.appendChild(img);
          opt.onclick = () => {
            cfgObj[activeTab] = idNum;
            render();
          };
          grid.appendChild(opt);
        });
        box.appendChild(grid);
      }

      container.appendChild(box);
    }

    render();
  }

  // Lightweight Web Audio MIDI-like quiz background loop + game-show SFX (zero external files)
  const QuizMusic = (() => {
    let ctx = null;
    let unlocked = false;
    let intervalId = null;
    let step = 0;
    const notes = [261.63, 329.63, 392.0, 523.25, 392.0, 329.63, 293.66, 349.23, 440.0, 523.25, 440.0, 349.23];

    function ensureCtx() {
      if (!ctx && (window.AudioContext || window.webkitAudioContext)) {
        const AC = window.AudioContext || window.webkitAudioContext;
        ctx = new AC();
      }
      if (ctx && ctx.state === "suspended") ctx.resume().catch(() => {});
      return ctx;
    }

    function unlock() {
      const ac = ensureCtx();
      if (!ac) return;
      if (ac.state === "suspended") ac.resume().catch(() => {});
      if (!unlocked) {
        try {
          // Prime 1-sample silent buffer inside user gesture (required by iOS Safari / mobile Chrome)
          const buf = ac.createBuffer(1, 1, 22050);
          const src = ac.createBufferSource();
          src.buffer = buf;
          src.connect(ac.destination);
          src.start(0);
          unlocked = true;
        } catch {}
      }
      if (state.room?.state === "ANSWERING" && !state.spinInProgress && !state.muted && !intervalId) {
        start();
      }
    }

    function tone(freq, dur = 0.22, type = "triangle", vol = 0.095, delay = 0) {
      if (state.muted) return;
      const ac = ensureCtx();
      if (!ac) return;
      if (ac.state === "suspended") {
        ac.resume().catch(() => {});
        return;
      }
      const t0 = ac.currentTime + delay;
      const osc = ac.createOscillator();
      const gain = ac.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, t0);
      gain.gain.setValueAtTime(0.0001, t0);
      gain.gain.exponentialRampToValueAtTime(vol, t0 + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      osc.connect(gain).connect(ac.destination);
      osc.start(t0);
      osc.stop(t0 + dur + 0.02);
    }

    function start() {
      if (intervalId || state.muted) return;
      ensureCtx();
      step = 0;
      tone(notes[0]);
      intervalId = setInterval(() => {
        if (state.muted) return;
        step = (step + 1) % notes.length;
        tone(notes[step]);
      }, 360);
    }

    function stop() {
      if (intervalId) {
        clearInterval(intervalId);
        intervalId = null;
      }
    }

    function sfxCorrect() {
      tone(523.25, 0.14, "triangle", 0.14, 0);
      tone(659.25, 0.14, "triangle", 0.14, 0.11);
      tone(783.99, 0.26, "triangle", 0.15, 0.22);
    }

    function sfxWrong() {
      tone(220, 0.18, "sawtooth", 0.1, 0);
      tone(165, 0.32, "sawtooth", 0.1, 0.16);
    }

    function sfxTick() {
      tone(880, 0.06, "sine", 0.1, 0);
    }

    function sfxPop() {
      tone(620, 0.07, "sine", 0.07, 0);
    }

    return { start, stop, unlock, sfxCorrect, sfxWrong, sfxTick, sfxPop };
  })();

  // Unlock mobile audio on any first tap/touch anywhere on the page
  ["touchstart", "pointerdown", "click"].forEach((evt) => {
    window.addEventListener(evt, () => QuizMusic.unlock(), { passive: true });
  });

  const REACTION_LABELS = {
    clap: "Aplauso!",
    laugh: "Hahaha!",
    fire: "Em chamas!",
    shock: "Eita!!",
  };

  function ensureLayer(cls) {
    let el = document.querySelector("." + cls);
    if (!el) {
      el = document.createElement("div");
      el.className = cls;
      document.body.appendChild(el);
    }
    return el;
  }

  function spawnReaction(fromName, kind) {
    const layer = ensureLayer("reaction-layer");
    const pill = document.createElement("div");
    pill.className = "reaction-float";
    pill.style.left = `${12 + Math.random() * 62}%`;
    pill.textContent = `${fromName}: ${REACTION_LABELS[kind] || kind}`;
    layer.appendChild(pill);
    QuizMusic.sfxPop();
    setTimeout(() => pill.remove(), 2200);
  }

  function launchConfetti() {
    const layer = ensureLayer("confetti-layer");
    const colors = ["#38bdf8", "#f59e0b", "#22c55e", "#ef4444", "#a855f7", "#fde047"];
    for (let i = 0; i < 36; i++) {
      const p = document.createElement("div");
      p.className = "confetti-piece";
      p.style.left = `${Math.random() * 100}%`;
      p.style.background = colors[i % colors.length];
      p.style.animationDelay = `${(Math.random() * 0.45).toFixed(2)}s`;
      layer.appendChild(p);
      setTimeout(() => p.remove(), 3000);
    }
  }

  const $ = (id) => document.getElementById(id);

  function avatarColor(name) {
    const palette = ["#0284c7", "#7c3aed", "#db2777", "#ea580c", "#16a34a", "#0d9488", "#4f46e5"];
    let h = 0;
    for (let i = 0; i < (name || "").length; i++) h = (h * 31 + name.charCodeAt(i)) >>> 0;
    return palette[h % palette.length];
  }

  function initials(name) {
    return (name || "?").trim().slice(0, 2).toUpperCase();
  }

  function makeAvatarEl(name) {
    const el = document.createElement("span");
    el.className = "avatar";
    el.style.background = avatarColor(name);
    el.textContent = initials(name);
    return el;
  }

  function showToast(msg, isError = true) {
    const t = $("toast");
    t.textContent = msg;
    t.style.background = isError ? "#ef4444" : "#22c55e";
    t.classList.remove("hidden");
    clearTimeout(t._timer);
    t._timer = setTimeout(() => t.classList.add("hidden"), 3500);
  }

  function clearRoomParam() {
    const url = new URL(location.href);
    if (url.searchParams.has("room")) {
      url.searchParams.delete("room");
      history.replaceState(null, "", url);
    }
  }

  async function forceLogout(reason = "") {
    state.manualLeave = true;
    clearTimeout(state.reconnectTimer);
    clearTimeout(state.idleTimer);
    stopAnimations();
    if (state.ws) {
      state.ws.onclose = null;
      state.ws.close();
      state.ws = null;
    }
    await fetch("/api/auth/logout", { method: "POST" }).catch(() => {});
    state.user = null;
    state.roomCode = null;
    state.room = null;
    clearRoomParam();
    renderUserBar();
    showView("auth");
    if (reason) showToast(reason);
  }

  function resetIdleTimer() {
    clearTimeout(state.idleTimer);
    if (!state.user) return;
    state.idleTimer = setTimeout(() => {
      if (state.user) {
        forceLogout("Sessão encerrada por inatividade. Entre novamente.");
      }
    }, IDLE_LOGOUT_MS);
  }

  ["touchstart", "pointerdown", "click", "keydown"].forEach((evt) => {
    window.addEventListener(evt, () => resetIdleTimer(), { passive: true });
  });

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (res.status === 401 && state.user && !url.startsWith("/api/auth/")) {
      forceLogout("Sua sessão expirou. Entre novamente.");
      throw new Error("Sessão expirada");
    }
    if (!res.ok) throw new Error(data.detail || "Erro na requisição");
    resetIdleTimer();
    return data;
  }

  function showView(view) {
    $("auth-view").classList.toggle("hidden", view !== "auth");
    $("home-view").classList.toggle("hidden", view !== "home");
    $("room-view").classList.toggle("hidden", view !== "room");
    $("settings-view").classList.toggle("hidden", view !== "settings");
    const inRoom = view === "room";
    $("room-topbar").classList.toggle("hidden", !inRoom);
    $("hero-logo-wrap").classList.toggle("hidden", inRoom || view === "settings");
    $("topbar-logo").classList.toggle("hidden", !inRoom && view !== "settings");
    if (!inRoom) {
      document.body.classList.remove("mode-game");
      document.body.classList.add("mode-lobby");
    }
  }

  function renderUserBar() {
    if (!state.user) {
      $("user-bar").classList.add("hidden");
      return;
    }
    $("user-bar").classList.remove("hidden");
    const pill = $("user-pill");
    pill.innerHTML = "";
    pill.appendChild(makeFunkoAvatarEl(state.user.avatar_config, "funko-sm"));
    const nameSpan = document.createElement("span");
    nameSpan.textContent = state.user.username;
    pill.appendChild(nameSpan);
    $("admin-link").classList.toggle("hidden", !state.user.is_admin);
  }

  function stopAnimations() {
    clearTimeout(state.spinTimer);
    state.spinInProgress = false;
    if (state.timerRaf) {
      cancelAnimationFrame(state.timerRaf);
      state.timerRaf = null;
    }
    QuizMusic.stop();
  }

  function sendWS(payload) {
    QuizMusic.unlock();
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify(payload));
    } else {
      showToast("Reconectando à sala...");
    }
  }

  function connectRoom(code) {
    state.manualLeave = false;
    state.animatedRound = 0;
    state.roomCode = code.trim().toUpperCase();
    clearTimeout(state.reconnectTimer);
    if (state.ws) {
      state.ws.onclose = null;
      state.ws.close();
    }

    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/ws/rooms/${encodeURIComponent(state.roomCode)}`);
    state.ws = ws;

    ws.onmessage = (ev) => {
      resetIdleTimer();
      const msg = JSON.parse(ev.data);
      if (msg.type === "error") {
        showToast(msg.message);
      } else if (msg.type === "reaction") {
        spawnReaction(msg.from || "Jogador", msg.kind);
      } else if (msg.type === "snapshot") {
        state.room = msg.room;
        if (msg.room.server_now) {
          state.clockOffsetMs = msg.room.server_now * 1000 - Date.now();
        }
        const url = new URL(location.href);
        url.searchParams.set("room", state.roomCode);
        history.replaceState(null, "", url);
        showView("room");
        renderRoom();
      }
    };

    ws.onclose = (ev) => {
      if (ev.code === 1008) {
        // Policy violation: invalid/closed room or expired session — do not loop forever
        state.roomCode = null;
        state.room = null;
        clearRoomParam();
        if (state.user) {
          showView("home");
          showToast("Essa sala não existe mais ou foi encerrada.");
        }
        return;
      }
      if (!state.manualLeave && state.roomCode && state.user) {
        state.reconnectTimer = setTimeout(() => connectRoom(state.roomCode), 1500);
      }
    };
  }

  function playerById(id) {
    return (state.room?.players || []).find((p) => p.id === id);
  }

  function buildWheelSVG(categories) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "-110 -110 220 220");
    svg.setAttribute("class", "wheel-svg");

    const cats = categories.length ? categories : [{ id: 0, name: "Categorias" }];
    const n = cats.length;
    const step = (2 * Math.PI) / n;

    cats.forEach((cat, i) => {
      const start = i * step - Math.PI / 2;
      const end = start + step;
      const x1 = 100 * Math.cos(start);
      const y1 = 100 * Math.sin(start);
      const x2 = 100 * Math.cos(end);
      const y2 = 100 * Math.sin(end);
      const largeArc = step > Math.PI ? 1 : 0;

      const path = document.createElementNS(ns, "path");
      path.setAttribute("d", `M 0 0 L ${x1.toFixed(2)} ${y1.toFixed(2)} A 100 100 0 ${largeArc} 1 ${x2.toFixed(2)} ${y2.toFixed(2)} Z`);
      path.setAttribute("fill", WHEEL_COLORS[i % WHEEL_COLORS.length]);
      path.setAttribute("stroke", "#0c1222");
      path.setAttribute("stroke-width", "2");
      svg.appendChild(path);

      const midDeg = ((start + end) / 2) * (180 / Math.PI);
      const text = document.createElementNS(ns, "text");
      text.setAttribute("x", "63");
      text.setAttribute("y", "3.5");
      text.setAttribute("fill", "#ffffff");
      text.setAttribute("font-size", n >= 10 ? "7.2" : n > 8 ? "8.2" : "10");
      text.setAttribute("font-weight", "700");
      text.setAttribute("text-anchor", "middle");
      text.setAttribute("transform", `rotate(${midDeg.toFixed(1)})`);
      const maxLen = n >= 10 ? 11 : 13;
      const label = cat.name.length > maxLen ? cat.name.slice(0, maxLen - 1) + "…" : cat.name;
      text.textContent = label;
      svg.appendChild(text);
    });

    const hub = document.createElementNS(ns, "circle");
    hub.setAttribute("cx", "0");
    hub.setAttribute("cy", "0");
    hub.setAttribute("r", "16");
    hub.setAttribute("fill", "#0c1222");
    hub.setAttribute("stroke", "#f8fafc");
    hub.setAttribute("stroke-width", "3");
    svg.appendChild(hub);

    return svg;
  }

  function makePlayerAvatarEl(player, sizeClass = "funko-sm") {
    if (player?.is_local) {
      const el = makeAvatarEl(player.username);
      if (sizeClass === "funko-md") {
        el.style.width = "52px";
        el.style.height = "52px";
        el.style.fontSize = "1.15rem";
      }
      return el;
    }
    return makeFunkoAvatarEl(player?.avatar_config, sizeClass);
  }

  function makeDuelSide(player, roleText, isSpinner = false) {
    const col = document.createElement("div");
    col.className = "duel-side";
    col.appendChild(makePlayerAvatarEl(player, "funko-md"));
    const nm = document.createElement("div");
    nm.className = "duel-name";
    nm.textContent = player?.username || "-";
    const tag = document.createElement("span");
    tag.className = "duel-role" + (isSpinner ? " spinner" : "");
    tag.textContent = roleText;
    col.append(nm, tag);
    return col;
  }

  function makeWheelStage(categories, responder, spinner, soloMode = false) {
    const wrap = document.createElement("div");
    wrap.className = "wheel-stage";

    const container = document.createElement("div");
    container.className = "wheel-container";

    const pointer = document.createElement("div");
    pointer.className = "wheel-pointer";
    pointer.innerHTML = `<svg width="26" height="26" viewBox="0 0 28 28" aria-hidden="true"><polygon points="14,26 2,4 26,4" fill="#f8fafc" stroke="#0c1222" stroke-width="2"/></svg>`;

    const svg = buildWheelSVG(categories);
    container.append(pointer, svg);

    if (soloMode) {
      wrap.appendChild(container);
    } else {
      const duelRow = document.createElement("div");
      duelRow.className = "wheel-duel-row";
      duelRow.append(
        makeDuelSide(responder, "Responde", false),
        container,
        makeDuelSide(spinner, "Gira", true),
      );
      wrap.appendChild(duelRow);
    }

    const resLabel = document.createElement("div");
    resLabel.className = "wheel-result";
    wrap.appendChild(resLabel);
    return { wrap, svg, resLabel };
  }

  function renderQuestionView(stage, r) {
    const meId = state.user.id;
    const isHost = meId === r.host_id;
    const canActAsResponder = meId === r.responder_id || (r.local_mode && isHost);
    const responder = playerById(r.responder_id);
    const q = r.current_question;

    const meta = document.createElement("div");
    meta.className = "row";
    meta.style.marginBottom = "12px";
    meta.style.justifyContent = "space-between";
    const catBadge = document.createElement("span");
    catBadge.className = "badge";
    catBadge.textContent = r.current_category?.name || "Categoria";
    const lvlBadge = document.createElement("span");
    lvlBadge.className = `badge level-${q.difficulty}`;
    lvlBadge.textContent = `Nível ${q.difficulty}`;
    meta.append(catBadge, lvlBadge);
    stage.appendChild(meta);

    if (r.state === "ANSWERING") {
      if ((r.question_duration || 0) > 0 && r.question_deadline_ts) {
        const durationSec = r.question_duration;
        const timerWrap = document.createElement("div");
        timerWrap.className = "timer-wrap";
        timerWrap.innerHTML = `
          <div class="timer-header">
            <span class="timer-label">
              <img src="/static/assets/icon-timer.png" alt="" class="ui-icon ui-icon-sm" />
              Tempo restante
            </span>
            <span id="timer-seconds" class="timer-seconds">${durationSec}s</span>
          </div>
          <div class="timer-track"><div id="timer-fill" class="timer-fill"></div></div>
        `;
        stage.appendChild(timerWrap);

        const durationMs = durationSec * 1000;
        const deadlineMs = r.question_deadline_ts * 1000;

        const tick = () => {
          const nowServer = Date.now() + state.clockOffsetMs;
          const remaining = Math.max(0, Math.min(durationMs, deadlineMs - nowServer));
          const pct = remaining / durationMs;
          const sec = Math.ceil(remaining / 1000);
          const fill = $("timer-fill");
          const secEl = $("timer-seconds");
          if (!fill || !secEl) return;
          fill.style.transform = `scaleX(${pct.toFixed(4)})`;
          secEl.textContent = `${sec}s`;
          fill.classList.toggle("warn", sec <= 12 && sec > 7);
          fill.classList.toggle("urgent", sec <= 7);
          if (sec <= 5 && sec >= 1 && sec !== state.lastTickSec) {
            state.lastTickSec = sec;
            QuizMusic.sfxTick();
          }
          if (remaining > 0 && state.room?.state === "ANSWERING") {
            state.timerRaf = requestAnimationFrame(tick);
          }
        };
        state.lastTickSec = -1;
        if (state.timerRaf) cancelAnimationFrame(state.timerRaf);
        state.timerRaf = requestAnimationFrame(tick);
      }
      QuizMusic.start();
    } else {
      QuizMusic.stop();
    }

    const banner = document.createElement("div");
    if (r.state === "RESULT_CORRECT") {
      banner.className = "banner success";
      const streakTxt = (responder?.streak || 0) >= 2 ? ` • Em chamas (${responder.streak}x)!` : "";
      banner.textContent = `${responder?.username} ACERTOU! (+1 ponto)${streakTxt}`;
    } else if (r.solo_mode) {
      banner.className = "banner warn";
      banner.textContent = "MODO SOLO — Escolha a alternativa correta:";
    } else if (r.local_mode) {
      banner.className = "banner warn";
      banner.textContent = `Passe o celular para ${responder?.username} responder!`;
    } else if (meId === r.responder_id) {
      banner.className = "banner warn";
      banner.textContent = "SUA VEZ! Escolha a alternativa correta:";
    } else {
      banner.className = "banner info";
      banner.textContent = `${responder?.username} está respondendo...`;
    }
    stage.appendChild(banner);

    const activeResponder = playerById(r.responder_id);
    if (r.state === "ANSWERING" && canActAsResponder) {
      const pBar = document.createElement("div");
      pBar.className = "powerup-bar";
      const btn50 = document.createElement("button");
      btn50.type = "button";
      btn50.className = "btn-5050";
      const alreadyUsed = Boolean(activeResponder?.used_fifty_fifty) || (r.eliminated_options || []).length > 0;
      btn50.disabled = alreadyUsed;
      btn50.textContent = alreadyUsed ? "50/50 já usado" : "Poder 50/50 (1x na partida)";
      btn50.onclick = () => sendWS({ action: "fifty_fifty" });
      pBar.appendChild(btn50);
      stage.appendChild(pBar);
    }

    const promptEl = document.createElement("h2");
    promptEl.textContent = q.prompt;
    stage.appendChild(promptEl);

    const eliminated = new Set(r.eliminated_options || []);
    const opts = [
      ["A", q.option_a],
      ["B", q.option_b],
      ["C", q.option_c],
      ["D", q.option_d],
    ];
    opts.forEach(([letter, text]) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "option-btn";
      btn.textContent = `${letter}) ${text}`;
      const isElim = eliminated.has(letter);
      if (isElim) btn.classList.add("eliminated");
      btn.disabled = r.state !== "ANSWERING" || !canActAsResponder || isElim;
      if (r.state === "RESULT_CORRECT" && q.correct_option === letter) {
        btn.classList.add("correct");
      }
      btn.onclick = () => sendWS({ action: "answer", option: letter });
      stage.appendChild(btn);
    });

    // Audience Bet Box ("Acerta ou Paga Prenda?") — multiplayer only
    const bets = r.audience_bets || {};
    const hitNames = [];
    const missNames = [];
    Object.entries(bets).forEach(([uid, ch]) => {
      const p = playerById(Number(uid));
      if (!p) return;
      if (ch === "hit") hitNames.push(p.username);
      else if (ch === "miss") missNames.push(p.username);
    });

    if (!r.local_mode && r.state === "ANSWERING" && meId !== r.responder_id) {
      const myBet = bets[String(meId)];
      const betBox = document.createElement("div");
      betBox.className = "bet-box";
      const t = document.createElement("div");
      t.className = "bet-title";
      t.textContent = `Aposta da plateia: ${responder?.username} acerta ou paga prenda?`;
      const row = document.createElement("div");
      row.className = "grid-2";

      const hitBtn = document.createElement("button");
      hitBtn.type = "button";
      hitBtn.className = "success sm bet-btn" + (myBet === "hit" ? " selected" : "");
      hitBtn.style.width = "100%";
      hitBtn.textContent = `Vai acertar (${hitNames.length})`;
      hitBtn.onclick = () => sendWS({ action: "bet", choice: "hit" });

      const missBtn = document.createElement("button");
      missBtn.type = "button";
      missBtn.className = "danger sm bet-btn" + (myBet === "miss" ? " selected" : "");
      missBtn.style.width = "100%";
      missBtn.textContent = `Vai pagar prenda (${missNames.length})`;
      missBtn.onclick = () => sendWS({ action: "bet", choice: "miss" });

      row.append(hitBtn, missBtn);
      betBox.append(t, row);
      stage.appendChild(betBox);
    } else if (r.state === "RESULT_CORRECT" && (hitNames.length || missNames.length)) {
      const sum = document.createElement("p");
      sum.className = "bet-summary";
      sum.textContent = `Apostas — Confiaram: ${hitNames.join(", ") || "ninguém"} • Secaram: ${missNames.join(", ") || "ninguém"}`;
      stage.appendChild(sum);
    }

    if (r.state === "RESULT_CORRECT" && (meId === r.responder_id || isHost)) {
      const nextBtn = document.createElement("button");
      nextBtn.className = "success";
      nextBtn.textContent = "Próxima Rodada";
      nextBtn.onclick = () => sendWS({ action: "next" });
      stage.appendChild(nextBtn);
    }
  }

  function renderPlayers() {
    const r = state.room;
    $("player-count").textContent = String(r.players.length);
    $("player-limit").textContent = String(r.max_players || 12);
    const list = $("players-list");
    list.innerHTML = "";
    const isHost = state.user.id === r.host_id;

    r.players.forEach((p) => {
      const row = document.createElement("div");
      row.className = "player-row";

      const left = document.createElement("div");
      left.className = "user-pill";
      left.appendChild(makePlayerAvatarEl(p, "funko-sm"));

      const info = document.createElement("div");
      const nameEl = document.createElement("div");
      nameEl.textContent = p.username + (p.id === r.host_id ? " (Host)" : "");
      if ((p.streak || 0) >= 2 && !p.finished) {
        const sb = document.createElement("span");
        sb.className = "streak-badge";
        sb.textContent = `Em chamas ${p.streak}x`;
        nameEl.appendChild(sb);
      }
      const meta = document.createElement("div");
      meta.className = "muted tabular";
      const placeIdx = r.placements.indexOf(p.id);
      if (placeIdx >= 0) {
        meta.textContent = `${placeIdx + 1}º lugar • ${p.score}/${r.target_score} pts`;
      } else {
        const tags = [`${p.score}/${r.target_score} pts`];
        if (p.id === r.responder_id) tags.push("Responde");
        if (p.id === r.spinner_id) tags.push("Gira roleta");
        if (!p.connected) tags.push("Offline");
        meta.textContent = tags.join(" • ");
      }
      info.append(nameEl, meta);
      left.appendChild(info);
      row.appendChild(left);

      if (isHost && r.state !== "LOBBY" && r.state !== "FINISHED" && !p.finished) {
        const controls = document.createElement("div");
        controls.style.display = "flex";
        controls.style.gap = "6px";
        const skipBtn = document.createElement("button");
        skipBtn.type = "button";
        skipBtn.className = "secondary sm";
        skipBtn.textContent = "Pular";
        skipBtn.onclick = () => sendWS({ action: "skip_player", target_user_id: p.id });
        controls.appendChild(skipBtn);
        if (p.id !== state.user.id) {
          const rmBtn = document.createElement("button");
          rmBtn.type = "button";
          rmBtn.className = "danger sm";
          rmBtn.textContent = "Remover";
          rmBtn.onclick = () => sendWS({ action: "remove_player", target_user_id: p.id });
          controls.appendChild(rmBtn);
        }
        row.appendChild(controls);
      }
      list.appendChild(row);
    });
  }

  function renderRoom() {
    const r = state.room;
    $("room-code-display").textContent = r.code;
    $("room-target").textContent = String(r.target_score);
    $("room-max-players").textContent = String(r.max_players || 12);
    renderPlayers();

    const stage = $("stage-card");
    const meId = state.user.id;
    const isHost = meId === r.host_id;
    const responder = playerById(r.responder_id);
    const spinner = playerById(r.spinner_id);

    const activeMatch = r.state !== "LOBBY";
    document.body.classList.toggle("mode-game", activeMatch);
    document.body.classList.toggle("mode-lobby", !activeMatch);
    $("reaction-bar").classList.toggle("hidden", !activeMatch || r.local_mode);
    $("copy-link-btn").classList.toggle("hidden", Boolean(r.local_mode));
    stage.classList.toggle("stage-question", r.state === "ANSWERING" || r.state === "RESULT_CORRECT");
    stage.classList.toggle("stage-dare", r.state === "DARE_INPUT" || r.state === "DARE_DISPLAY");

    // One-shot SFX & confetti on state transitions
    const stateKey = `${r.round_number}:${r.state}:${(r.placements || []).length}`;
    if (stateKey !== state.lastStateKey) {
      state.lastStateKey = stateKey;
      if (r.state === "RESULT_CORRECT") {
        QuizMusic.sfxCorrect();
        if ((r.placements || []).length === 1 && r.placements[0] === r.responder_id) {
          launchConfetti();
        }
      } else if (r.state === "DARE_INPUT") {
        QuizMusic.sfxWrong();
      } else if (r.state === "FINISHED") {
        QuizMusic.sfxCorrect();
        launchConfetti();
      }
    }

    if (r.state !== "ANSWERING") {
      stopAnimations();
    }

    if (r.state === "LOBBY") {
      state.animatedRound = 0;
      stage.innerHTML = "";
      const h = document.createElement("h2");
      h.textContent = r.solo_mode ? "Modo Solo pronto!" : "Aguardando jogadores...";
      const p = document.createElement("p");
      p.className = "muted";
      p.textContent = r.solo_mode
        ? `Meta de ${r.target_score} pontos • ${r.question_duration ? `${r.question_duration}s por pergunta` : "Sem tempo"}.`
        : `Compartilhe o código ou link da sala. Mínimo 2 e máximo ${r.max_players || 12} jogadores.`;
      stage.append(h, p);
      if (isHost) {
        const btn = document.createElement("button");
        btn.className = "btn-arcade-accent";
        btn.textContent = r.solo_mode ? "Iniciar Partida Solo" : "Sortear Ordem e Iniciar Partida";
        btn.disabled = !r.solo_mode && r.players.length < 2;
        btn.onclick = () => sendWS({ action: "start" });
        stage.appendChild(btn);
      } else {
        const b = document.createElement("div");
        b.className = "banner info";
        b.textContent = "Aguardando o criador da sala iniciar...";
        stage.appendChild(b);
      }
      return;
    }

    if (r.state === "ORDER_DRAW") {
      stage.innerHTML = "";
      const b = document.createElement("div");
      b.className = "banner info";
      b.textContent = "Sorteando ordem dos jogadores...";
      stage.appendChild(b);
      return;
    }

    if (r.state === "SPINNING_CATEGORY") {
      stage.innerHTML = "";
      const title = document.createElement("h2");
      title.textContent = `Rodada ${r.round_number}`;
      const info = document.createElement("p");
      info.className = "muted";
      info.textContent = r.solo_mode
        ? `Modo Solo • Jogador: ${responder?.username || "-"}`
        : `Responde: ${responder?.username || "-"} • Gira a roleta: ${spinner?.username || "-"}`;
      stage.append(title, info);

      const { wrap } = makeWheelStage(r.categories || [], responder, spinner, Boolean(r.solo_mode));
      stage.appendChild(wrap);

      const canSpin = meId === r.spinner_id || (r.local_mode && isHost);
      if (canSpin) {
        const b = document.createElement("div");
        b.className = "banner warn";
        b.textContent = r.solo_mode
          ? "SUA VEZ DE GIRAR A ROLETA!"
          : r.local_mode
            ? `Passe o celular para ${spinner?.username} girar a roleta!`
            : "SUA VEZ DE GIRAR A ROLETA!";
        const btn = document.createElement("button");
        btn.className = "btn-arcade-accent";
        const ic = document.createElement("img");
        ic.src = "/static/assets/icon-roulette.png";
        ic.alt = "";
        ic.className = "ui-icon ui-icon-sm";
        btn.append(ic, document.createTextNode((r.categories || []).length <= 1 ? "Sortear Pergunta" : "Girar Roleta de Categorias"));
        btn.onclick = () => sendWS({ action: "spin" });
        stage.append(b, btn);
      } else {
        const b = document.createElement("div");
        b.className = "banner info";
        b.textContent = `Aguardando ${spinner?.username || "oponente"} girar a roleta...`;
        stage.appendChild(b);
      }
      return;
    }

    if (r.state === "ANSWERING") {
      const nowServer = Date.now() + state.clockOffsetMs;
      const remainingTotalSec = ((r.question_deadline_ts || 0) * 1000 - nowServer) / 1000;
      const shouldSpin =
        state.animatedRound !== r.round_number &&
        (r.categories || []).length > 1 &&
        (r.spin_duration || 0) > 0 &&
        (!r.question_deadline_ts || remainingTotalSec > (r.question_duration || 25) - 0.5);

      if (shouldSpin) {
        state.animatedRound = r.round_number;
        state.spinInProgress = true;
        stage.innerHTML = "";

        const h = document.createElement("h2");
        h.textContent = `Rodada ${r.round_number} — Girando roleta...`;
        stage.appendChild(h);

        const cats = r.categories || [];
        const { wrap, svg, resLabel } = makeWheelStage(cats, responder, spinner, Boolean(r.solo_mode));
        stage.appendChild(wrap);

        const idx = Math.max(0, cats.findIndex((c) => c.id === r.current_category?.id));
        const sliceDeg = 360 / cats.length;
        const targetDeg = 360 * 5 + (360 - (idx * sliceDeg + sliceDeg / 2));
        const spinMs = Math.round(((r.spin_duration || 2.8) - 0.4) * 1000);

        // Commit initial 0deg transform before starting transition so freshly mounted SVG always spins
        svg.style.transform = "rotate(0deg)";
        void svg.getBoundingClientRect();
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            svg.style.transition = `transform ${spinMs}ms cubic-bezier(0.12, 0.88, 0.22, 1)`;
            svg.style.transform = `rotate(${targetDeg.toFixed(1)}deg)`;
          });
        });

        clearTimeout(state.spinTimer);
        state.spinTimer = setTimeout(() => {
          resLabel.textContent = `Categoria sorteada: ${r.current_category?.name || ""}!`;
          state.spinTimer = setTimeout(() => {
            state.spinInProgress = false;
            if (state.room?.state === "ANSWERING" && state.room.round_number === r.round_number) {
              stage.innerHTML = "";
              renderQuestionView(stage, state.room);
            }
          }, 450);
        }, spinMs);
        return;
      }

      if (state.spinInProgress) return;
      state.animatedRound = r.round_number;
      stage.innerHTML = "";
      renderQuestionView(stage, r);
      return;
    }

    if (r.state === "RESULT_CORRECT") {
      stage.innerHTML = "";
      renderQuestionView(stage, r);
      return;
    }

    if (r.state === "DARE_INPUT") {
      stage.innerHTML = "";
      const q = r.current_question;
      const b = document.createElement("div");
      b.className = "banner danger";
      b.textContent = r.timed_out
        ? `TEMPO ESGOTADO! ${responder?.username} não respondeu a tempo. Gabarito: ${q?.correct_option || "-"}`
        : `${responder?.username} ERROU! Gabarito: ${q?.correct_option || "-"}`;
      stage.appendChild(b);

      const bets = r.audience_bets || {};
      const hitNames = [];
      const missNames = [];
      Object.entries(bets).forEach(([uid, ch]) => {
        const p = playerById(Number(uid));
        if (!p) return;
        if (ch === "hit") hitNames.push(p.username);
        else if (ch === "miss") missNames.push(p.username);
      });
      if (hitNames.length || missNames.length) {
        const sum = document.createElement("p");
        sum.className = "bet-summary";
        sum.textContent = `Apostas — Acertaram a seca: ${missNames.join(", ") || "ninguém"} • Confiaram: ${hitNames.join(", ") || "ninguém"}`;
        stage.appendChild(sum);
      }

      if (meId === r.spinner_id) {
        const h = document.createElement("h3");
        h.className = "section-title";
        const ic = document.createElement("img");
        ic.src = "/static/assets/icon-dare.png";
        ic.alt = "";
        ic.className = "ui-icon";
        h.append(ic, document.createTextNode(`Escolha a prenda para ${responder?.username}:`));
        const ta = document.createElement("textarea");
        ta.maxLength = 280;
        ta.placeholder = "Digite a prenda aqui (até 280 caracteres)...";
        const btn = document.createElement("button");
        btn.className = "btn-arcade-primary";
        btn.textContent = "Enviar Prenda para Todos";
        btn.onclick = () => sendWS({ action: "dare", text: ta.value });
        stage.append(h, ta, btn);
      } else {
        const p = document.createElement("p");
        p.className = "muted";
        p.textContent = `Aguardando ${spinner?.username} digitar a prenda...`;
        stage.appendChild(p);
      }
      return;
    }

    if (r.state === "DARE_DISPLAY") {
      stage.innerHTML = "";
      const q = r.current_question;
      if (r.local_mode && q?.correct_option) {
        const errB = document.createElement("div");
        errB.className = "banner danger";
        errB.textContent = r.timed_out
          ? `TEMPO ESGOTADO! ${responder?.username} não respondeu a tempo. Gabarito: ${q.correct_option}`
          : `${responder?.username} ERROU! Gabarito: ${q.correct_option}`;
        stage.appendChild(errB);
      }
      if (r.solo_mode) {
        const btn = document.createElement("button");
        btn.className = "success";
        btn.textContent = "Próxima Pergunta";
        btn.onclick = () => sendWS({ action: "confirm_dare" });
        stage.appendChild(btn);
        return;
      }

      const hero = document.createElement("div");
      hero.className = "dare-hero";
      const ic = document.createElement("img");
      ic.src = "/static/assets/icon-dare.png";
      ic.alt = "";
      ic.className = "ui-icon ui-icon-lg";
      const h = document.createElement("h2");
      h.textContent = `PRENDA PARA ${responder?.username?.toUpperCase() || ""}`;
      const sub = document.createElement("p");
      sub.className = "muted";
      sub.textContent = r.local_mode
        ? `${spinner?.username || "Oponente"} fala a prenda na hora!`
        : `Escolhida por ${spinner?.username || ""}:`;
      const box = document.createElement("div");
      box.className = "dare-box";
      box.textContent = r.local_mode
        ? `${spinner?.username || "Oponente"}, diga a prenda para ${responder?.username || "o jogador"} cumprir agora!`
        : (r.current_dare || "");
      hero.append(ic, h, sub, box);
      stage.appendChild(hero);

      if (meId === r.spinner_id || isHost) {
        const btn = document.createElement("button");
        btn.className = "success";
        btn.textContent = "Prenda paga — Próxima rodada";
        btn.onclick = () => sendWS({ action: "confirm_dare" });
        stage.appendChild(btn);
      } else {
        const b = document.createElement("div");
        b.className = "banner info";
        b.textContent = `Aguardando ${spinner?.username} confirmar que a prenda foi paga...`;
        stage.appendChild(b);
      }
      return;
    }

    if (r.state === "FINISHED") {
      stage.innerHTML = "";
      const h = document.createElement("h2");
      h.className = "section-title";
      const ic = document.createElement("img");
      ic.src = "/static/assets/icon-trophy.png";
      ic.alt = "";
      ic.className = "ui-icon";
      h.append(ic, document.createTextNode("Ranking Final"));
      stage.appendChild(h);

      r.placements.forEach((uid, idx) => {
        const p = playerById(uid);
        const row = document.createElement("div");
        row.className = "player-row";
        const left = document.createElement("div");
        left.className = "user-pill";
        left.appendChild(makePlayerAvatarEl(p, "funko-md"));
        const nameStrong = document.createElement("strong");
        nameStrong.textContent = `${idx + 1}º lugar — ${p?.username || "?"}`;
        left.appendChild(nameStrong);
        const right = document.createElement("span");
        right.className = "muted tabular";
        right.textContent = `${p?.score ?? 0} pts`;
        row.append(left, right);
        stage.appendChild(row);
      });

      if (isHost) {
        const btn = document.createElement("button");
        btn.className = "btn-arcade-accent";
        btn.style.marginTop = "14px";
        btn.textContent = "Jogar Novamente";
        btn.onclick = () => sendWS({ action: "restart" });
        stage.appendChild(btn);
      }
    }
  }

  // Sound toggle
  $("mute-btn").onclick = () => {
    state.muted = !state.muted;
    $("mute-btn").classList.toggle("is-muted", state.muted);
    if (state.muted) {
      QuizMusic.stop();
    } else {
      QuizMusic.unlock();
      QuizMusic.sfxPop();
      if (state.room?.state === "ANSWERING" && !state.spinInProgress) {
        QuizMusic.start();
      }
    }
  };

  // Live reaction buttons (rate-limited to 1 every 700ms per phone)
  document.querySelectorAll(".react-btn").forEach((btn) => {
    btn.onclick = () => {
      const now = Date.now();
      if (now - state.lastReactAt < 700) return;
      state.lastReactAt = now;
      sendWS({ action: "react", kind: btn.dataset.react });
    };
  });

  // Auth screen switching (single Entrar button + link to register)
  $("show-register-btn").onclick = () => {
    $("login-form").classList.add("hidden");
    $("register-form").classList.remove("hidden");
    mountAvatarBuilder($("reg-avatar-builder"), state.regAvatar);
  };
  $("show-login-btn").onclick = () => {
    $("register-form").classList.add("hidden");
    $("login-form").classList.remove("hidden");
  };

  $("avatar-settings-btn").onclick = () => {
    if (!state.user) return;
    const rem = state.user.avatar_edits_remaining ?? 0;
    state.editAvatar = normalizeAvatar(state.user.avatar_config);
    const badge = $("settings-edit-badge");
    const saveBtn = $("save-avatar-btn");
    if (rem > 0) {
      badge.className = "banner success";
      badge.textContent = `Você tem ${rem} alteração de avatar disponível.`;
      saveBtn.classList.remove("hidden");
      mountAvatarBuilder($("settings-avatar-builder"), state.editAvatar, { readOnly: false });
    } else {
      badge.className = "banner warn";
      badge.textContent = "Você já utilizou sua 1 alteração de avatar permitida.";
      saveBtn.classList.add("hidden");
      mountAvatarBuilder($("settings-avatar-builder"), state.editAvatar, { readOnly: true });
    }
    showView("settings");
  };

  $("close-settings-btn").onclick = () => {
    showView(state.room ? "room" : "home");
  };

  $("save-avatar-btn").onclick = async () => {
    try {
      state.user = await api("/api/auth/avatar", {
        method: "PUT",
        body: JSON.stringify({ avatar_config: state.editAvatar }),
      });
      renderUserBar();
      showToast("Avatar salvo com sucesso!", false);
      showView(state.room ? "room" : "home");
    } catch (err) {
      showToast(err.message);
    }
  };

  $("login-form").onsubmit = async (e) => {
    e.preventDefault();
    QuizMusic.unlock();
    try {
      state.user = await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: $("login-email").value, password: $("login-pass").value }),
      });
      afterLogin();
    } catch (err) {
      showToast(err.message);
    }
  };

  $("register-form").onsubmit = async (e) => {
    e.preventDefault();
    QuizMusic.unlock();
    try {
      state.user = await api("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          username: $("reg-username").value,
          email: $("reg-email").value,
          password: $("reg-pass").value,
          avatar_config: state.regAvatar,
        }),
      });
      afterLogin();
    } catch (err) {
      showToast(err.message);
    }
  };

  $("logout-btn").onclick = () => forceLogout();

  function addLocalPlayerInput(initial = "") {
    const list = $("local-players-list");
    if (list.children.length >= 11) return showToast("Máximo de 12 jogadores (incluindo você)");
    const row = document.createElement("div");
    row.className = "local-player-row";
    const inp = document.createElement("input");
    inp.type = "text";
    inp.maxLength = 24;
    inp.placeholder = `Nome do jogador ${list.children.length + 2}`;
    inp.value = initial;
    const rm = document.createElement("button");
    rm.type = "button";
    rm.className = "danger sm";
    rm.textContent = "X";
    rm.onclick = () => row.remove();
    row.append(inp, rm);
    list.appendChild(row);
  }

  function renderChallengeChips() {
    const wrap = $("challenge-cats-list");
    wrap.innerHTML = "";
    state.availableCategories.forEach((c) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "cat-chip" + (state.selectedCategoryIds.has(c.id) ? " selected" : "");
      btn.textContent = c.name;
      btn.onclick = () => {
        if (state.selectedCategoryIds.has(c.id)) state.selectedCategoryIds.delete(c.id);
        else state.selectedCategoryIds.add(c.id);
        renderChallengeChips();
      };
      wrap.appendChild(btn);
    });
  }

  async function loadPublicCategories() {
    try {
      state.availableCategories = await api("/api/categories");
      renderChallengeChips();
    } catch {}
  }

  $("mode-online-btn").onclick = () => {
    state.createLocalMode = false;
    $("mode-online-btn").classList.add("active");
    $("mode-local-btn").classList.remove("active");
    $("max-players-wrap").classList.remove("hidden");
    $("local-players-wrap").classList.add("hidden");
  };
  $("mode-local-btn").onclick = () => {
    state.createLocalMode = true;
    $("mode-local-btn").classList.add("active");
    $("mode-online-btn").classList.remove("active");
    $("max-players-wrap").classList.add("hidden");
    $("local-players-wrap").classList.remove("hidden");
    $("local-host-row").textContent = `1º jogador: ${state.user?.username || "Você"} (Avatar Funko POP) — deixe sem outros nomes para jogar Solo.`;
  };
  $("no-timer-btn").onclick = () => {
    $("local-timer").value = "0";
  };
  $("add-local-player-btn").onclick = () => addLocalPlayerInput();

  $("type-normal-btn").onclick = () => {
    state.createChallengeMode = false;
    $("type-normal-btn").classList.add("active");
    $("type-challenge-btn").classList.remove("active");
    $("challenge-cats-wrap").classList.add("hidden");
  };
  $("type-challenge-btn").onclick = () => {
    state.createChallengeMode = true;
    $("type-challenge-btn").classList.add("active");
    $("type-normal-btn").classList.remove("active");
    $("challenge-cats-wrap").classList.remove("hidden");
    if (!state.availableCategories.length) loadPublicCategories();
    else renderChallengeChips();
  };

  $("create-room-btn").onclick = async () => {
    QuizMusic.unlock();
    try {
      const target = parseInt($("target-score").value, 10) || 5;
      const maxPlayers = parseInt($("max-players").value, 10) || 12;
      const categoryIds = state.createChallengeMode ? Array.from(state.selectedCategoryIds) : [];
      if (state.createChallengeMode && categoryIds.length === 0) {
        return showToast("Selecione pelo menos 1 categoria para a Sala Desafio");
      }
      const localPlayers = state.createLocalMode
        ? Array.from($("local-players-list").querySelectorAll("input"))
            .map((i) => i.value.trim())
            .filter(Boolean)
        : [];
      const rawTimer = parseInt($("local-timer").value, 10);
      const questionTime = state.createLocalMode ? (Number.isNaN(rawTimer) ? 25 : rawTimer) : 25;
      const res = await api("/api/rooms", {
        method: "POST",
        body: JSON.stringify({
          target_score: target,
          max_players: maxPlayers,
          challenge_mode: state.createChallengeMode,
          category_ids: categoryIds,
          local_mode: state.createLocalMode,
          local_players: localPlayers,
          question_time: questionTime,
        }),
      });
      connectRoom(res.code);
    } catch (err) {
      showToast(err.message);
    }
  };

  $("join-room-btn").onclick = async () => {
    QuizMusic.unlock();
    const code = $("join-code").value.trim().toUpperCase();
    if (!code) return showToast("Informe o código da sala");
    try {
      await api(`/api/rooms/${encodeURIComponent(code)}`);
      connectRoom(code);
    } catch (err) {
      showToast(err.message);
    }
  };

  $("copy-link-btn").onclick = async () => {
    const link = `${location.origin}/?room=${encodeURIComponent(state.roomCode)}`;
    try {
      await navigator.clipboard.writeText(link);
      showToast("Link da sala copiado!", false);
    } catch {
      showToast(`Código: ${state.roomCode}`, false);
    }
  };

  $("leave-room-btn").onclick = () => {
    state.manualLeave = true;
    stopAnimations();
    if (state.ws) state.ws.close();
    state.roomCode = null;
    state.room = null;
    const url = new URL(location.href);
    url.searchParams.delete("room");
    history.replaceState(null, "", url);
    showView("home");
  };

  async function afterLogin() {
    renderUserBar();
    resetIdleTimer();
    showView("home");
    loadPublicCategories();
    const roomParam = new URLSearchParams(location.search).get("room");
    if (roomParam) {
      const code = roomParam.trim().toUpperCase();
      $("join-code").value = code;
      try {
        await api(`/api/rooms/${encodeURIComponent(code)}`);
        connectRoom(code);
      } catch {
        clearRoomParam();
        showToast("Essa sala não existe mais ou já foi encerrada.");
      }
    }
  }

  (async function boot() {
    try {
      state.user = await api("/api/auth/me");
      afterLogin();
    } catch {
      showView("auth");
    }
  })();
})();
