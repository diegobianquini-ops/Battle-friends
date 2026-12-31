(() => {
  const state = {
    user: null,
    ws: null,
    roomCode: null,
    room: null,
    reconnectTimer: null,
    manualLeave: false,
  };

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

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || "Erro na requisição");
    return data;
  }

  function showView(view) {
    $("auth-view").classList.toggle("hidden", view !== "auth");
    $("home-view").classList.toggle("hidden", view !== "home");
    $("room-view").classList.toggle("hidden", view !== "room");
  }

  function renderUserBar() {
    if (!state.user) {
      $("user-bar").classList.add("hidden");
      return;
    }
    $("user-bar").classList.remove("hidden");
    const pill = $("user-pill");
    pill.innerHTML = "";
    pill.appendChild(makeAvatarEl(state.user.username));
    const nameSpan = document.createElement("span");
    nameSpan.textContent = state.user.username;
    pill.appendChild(nameSpan);
    $("admin-link").classList.toggle("hidden", !state.user.is_admin);
  }

  function sendWS(payload) {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify(payload));
    } else {
      showToast("Reconectando à sala...");
    }
  }

  function connectRoom(code) {
    state.manualLeave = false;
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
      const msg = JSON.parse(ev.data);
      if (msg.type === "error") {
        showToast(msg.message);
      } else if (msg.type === "snapshot") {
        state.room = msg.room;
        const url = new URL(location.href);
        url.searchParams.set("room", state.roomCode);
        history.replaceState(null, "", url);
        showView("room");
        renderRoom();
      }
    };

    ws.onclose = () => {
      if (!state.manualLeave && state.roomCode && state.user) {
        state.reconnectTimer = setTimeout(() => connectRoom(state.roomCode), 1500);
      }
    };
  }

  function playerById(id) {
    return (state.room?.players || []).find((p) => p.id === id);
  }

  function renderPlayers() {
    const r = state.room;
    $("player-count").textContent = String(r.players.length);
    const list = $("players-list");
    list.innerHTML = "";
    const isHost = state.user.id === r.host_id;

    r.players.forEach((p) => {
      const row = document.createElement("div");
      row.className = "player-row";

      const left = document.createElement("div");
      left.className = "user-pill";
      left.appendChild(makeAvatarEl(p.username));

      const info = document.createElement("div");
      const nameEl = document.createElement("div");
      nameEl.textContent = p.username + (p.id === r.host_id ? " (Host)" : "");
      const meta = document.createElement("div");
      meta.className = "muted";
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
    renderPlayers();

    const stage = $("stage-card");
    stage.innerHTML = "";
    const meId = state.user.id;
    const isHost = meId === r.host_id;
    const responder = playerById(r.responder_id);
    const spinner = playerById(r.spinner_id);

    if (r.state === "LOBBY") {
      const h = document.createElement("h2");
      h.textContent = "Aguardando jogadores...";
      const p = document.createElement("p");
      p.className = "muted";
      p.textContent = "Compartilhe o código ou link da sala. Mínimo 2 jogadores para iniciar.";
      stage.append(h, p);
      if (isHost) {
        const btn = document.createElement("button");
        btn.textContent = "Sortear Ordem e Iniciar Partida";
        btn.disabled = r.players.length < 2;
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
      const b = document.createElement("div");
      b.className = "banner info";
      b.textContent = "Sorteando ordem dos jogadores...";
      stage.appendChild(b);
      return;
    }

    if (r.state === "SPINNING_CATEGORY") {
      const title = document.createElement("h2");
      title.textContent = `Rodada ${r.round_number}`;
      const info = document.createElement("p");
      info.innerHTML = "";
      info.textContent = `Quem responde: ${responder?.username || "-"} • Quem gira a roleta: ${spinner?.username || "-"}`;
      stage.append(title, info);

      if (meId === r.spinner_id) {
        const b = document.createElement("div");
        b.className = "banner warn";
        b.textContent = "SUA VEZ DE GIRAR A ROLETA DE CATEGORIAS!";
        const btn = document.createElement("button");
        btn.textContent = "Girar Roleta";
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

    if (r.state === "ANSWERING" || r.state === "RESULT_CORRECT") {
      const q = r.current_question;
      const meta = document.createElement("div");
      meta.className = "row";
      meta.style.marginBottom = "10px";
      const catBadge = document.createElement("span");
      catBadge.className = "badge";
      catBadge.textContent = r.current_category?.name || "Categoria";
      const lvlBadge = document.createElement("span");
      lvlBadge.className = `badge level-${q.difficulty}`;
      lvlBadge.textContent = `Nível ${q.difficulty}`;
      meta.append(catBadge, lvlBadge);
      stage.appendChild(meta);

      const banner = document.createElement("div");
      if (r.state === "RESULT_CORRECT") {
        banner.className = "banner success";
        banner.textContent = `${responder?.username} ACERTOU! (+1 ponto)`;
      } else if (meId === r.responder_id) {
        banner.className = "banner warn";
        banner.textContent = "SUA VEZ! Escolha a alternativa correta:";
      } else {
        banner.className = "banner info";
        banner.textContent = `${responder?.username} está respondendo...`;
      }
      stage.appendChild(banner);

      const promptEl = document.createElement("h2");
      promptEl.textContent = q.prompt;
      stage.appendChild(promptEl);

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
        btn.disabled = r.state !== "ANSWERING" || meId !== r.responder_id;
        if (r.state === "RESULT_CORRECT" && q.correct_option === letter) {
          btn.classList.add("correct");
        }
        btn.onclick = () => sendWS({ action: "answer", option: letter });
        stage.appendChild(btn);
      });

      if (r.state === "RESULT_CORRECT" && (meId === r.responder_id || isHost)) {
        const nextBtn = document.createElement("button");
        nextBtn.className = "success";
        nextBtn.textContent = "Próxima Rodada";
        nextBtn.onclick = () => sendWS({ action: "next" });
        stage.appendChild(nextBtn);
      }
      return;
    }

    if (r.state === "DARE_INPUT") {
      const q = r.current_question;
      const b = document.createElement("div");
      b.className = "banner danger";
      b.textContent = `${responder?.username} ERROU! Gabarito: ${q?.correct_option || "-"}`;
      stage.appendChild(b);

      if (meId === r.spinner_id) {
        const h = document.createElement("h3");
        h.textContent = `Escolha a prenda para ${responder?.username}:`;
        const ta = document.createElement("textarea");
        ta.maxLength = 280;
        ta.placeholder = "Digite a prenda aqui (até 280 caracteres)...";
        const btn = document.createElement("button");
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
      const h = document.createElement("h2");
      h.textContent = `PRENDA PARA ${responder?.username?.toUpperCase() || ""}`;
      const sub = document.createElement("p");
      sub.className = "muted";
      sub.textContent = `Escolhida por ${spinner?.username || ""}:`;
      const box = document.createElement("div");
      box.className = "dare-box";
      box.textContent = r.current_dare || "";
      stage.append(h, sub, box);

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
      const h = document.createElement("h2");
      h.textContent = "Ranking Final";
      stage.appendChild(h);

      r.placements.forEach((uid, idx) => {
        const p = playerById(uid);
        const row = document.createElement("div");
        row.className = "player-row";
        const left = document.createElement("strong");
        left.textContent = `${idx + 1}º lugar — ${p?.username || "?"}`;
        const right = document.createElement("span");
        right.className = "muted";
        right.textContent = `${p?.score ?? 0} pts`;
        row.append(left, right);
        stage.appendChild(row);
      });

      if (isHost) {
        const btn = document.createElement("button");
        btn.style.marginTop = "14px";
        btn.textContent = "Jogar Novamente";
        btn.onclick = () => sendWS({ action: "restart" });
        stage.appendChild(btn);
      }
    }
  }

  // Auth tab toggles
  $("tab-login").onclick = () => {
    $("login-form").classList.remove("hidden");
    $("register-form").classList.add("hidden");
    $("tab-login").classList.remove("secondary");
    $("tab-register").classList.add("secondary");
  };
  $("tab-register").onclick = () => {
    $("register-form").classList.remove("hidden");
    $("login-form").classList.add("hidden");
    $("tab-register").classList.remove("secondary");
    $("tab-login").classList.add("secondary");
  };

  $("reg-username").oninput = (e) => {
    const val = e.target.value.trim();
    const pv = $("avatar-preview");
    pv.textContent = initials(val);
    pv.style.background = avatarColor(val);
  };

  $("login-form").onsubmit = async (e) => {
    e.preventDefault();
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
    try {
      state.user = await api("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          username: $("reg-username").value,
          email: $("reg-email").value,
          password: $("reg-pass").value,
        }),
      });
      afterLogin();
    } catch (err) {
      showToast(err.message);
    }
  };

  $("logout-btn").onclick = async () => {
    state.manualLeave = true;
    if (state.ws) state.ws.close();
    await api("/api/auth/logout", { method: "POST" }).catch(() => {});
    state.user = null;
    state.roomCode = null;
    state.room = null;
    renderUserBar();
    showView("auth");
  };

  $("create-room-btn").onclick = async () => {
    try {
      const target = parseInt($("target-score").value, 10) || 5;
      const res = await api("/api/rooms", {
        method: "POST",
        body: JSON.stringify({ target_score: target }),
      });
      connectRoom(res.code);
    } catch (err) {
      showToast(err.message);
    }
  };

  $("join-room-btn").onclick = async () => {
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
    if (state.ws) state.ws.close();
    state.roomCode = null;
    state.room = null;
    const url = new URL(location.href);
    url.searchParams.delete("room");
    history.replaceState(null, "", url);
    showView("home");
  };

  function afterLogin() {
    renderUserBar();
    const roomParam = new URLSearchParams(location.search).get("room");
    if (roomParam) {
      $("join-code").value = roomParam.toUpperCase();
      connectRoom(roomParam);
    } else {
      showView("home");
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
