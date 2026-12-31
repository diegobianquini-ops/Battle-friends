(() => {
  const $ = (id) => document.getElementById(id);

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

  async function loadAll() {
    const [cats, qs] = await Promise.all([
      api("/api/admin/categories"),
      api("/api/admin/questions"),
    ]);

    const catList = $("cat-list");
    const catSelect = $("q-cat");
    catList.innerHTML = "";
    catSelect.innerHTML = "";

    cats.forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.id;
      opt.textContent = c.name;
      catSelect.appendChild(opt);

      const row = document.createElement("div");
      row.className = "player-row";
      const label = document.createElement("span");
      label.textContent = `${c.name} (${c.question_count} perguntas) — ${c.active ? "Ativa" : "Inativa"}`;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "secondary sm";
      btn.textContent = c.active ? "Desativar" : "Ativar";
      btn.onclick = async () => {
        await api(`/api/admin/categories/${c.id}`, {
          method: "PATCH",
          body: JSON.stringify({ active: !c.active }),
        });
        loadAll();
      };
      row.append(label, btn);
      catList.appendChild(row);
    });

    const qList = $("q-list");
    qList.innerHTML = "";
    qs.forEach((q) => {
      const row = document.createElement("div");
      row.className = "player-row";
      const info = document.createElement("div");
      const top = document.createElement("div");
      top.textContent = `[${q.category_name} • N${q.difficulty}] ${q.prompt}`;
      const sub = document.createElement("div");
      sub.className = "muted";
      sub.textContent = `A) ${q.option_a} | B) ${q.option_b} | C) ${q.option_c} | D) ${q.option_d} — Correta: ${q.correct_option}`;
      info.append(top, sub);

      const del = document.createElement("button");
      del.type = "button";
      del.className = "danger sm";
      del.textContent = "Excluir";
      del.onclick = async () => {
        await api(`/api/admin/questions/${q.id}`, { method: "DELETE" });
        loadAll();
      };
      row.append(info, del);
      qList.appendChild(row);
    });
  }

  $("cat-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("/api/admin/categories", {
        method: "POST",
        body: JSON.stringify({ name: $("cat-name").value }),
      });
      $("cat-name").value = "";
      showToast("Categoria criada!", false);
      loadAll();
    } catch (err) {
      showToast(err.message);
    }
  };

  $("q-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("/api/admin/questions", {
        method: "POST",
        body: JSON.stringify({
          category_id: parseInt($("q-cat").value, 10),
          difficulty: parseInt($("q-diff").value, 10),
          prompt: $("q-prompt").value,
          option_a: $("q-a").value,
          option_b: $("q-b").value,
          option_c: $("q-c").value,
          option_d: $("q-d").value,
          correct_option: $("q-correct").value,
        }),
      });
      $("q-form").reset();
      showToast("Pergunta salva!", false);
      loadAll();
    } catch (err) {
      showToast(err.message);
    }
  };

  $("import-btn").onclick = async () => {
    try {
      const items = JSON.parse($("import-json").value);
      const res = await api("/api/admin/questions/import", {
        method: "POST",
        body: JSON.stringify(items),
      });
      $("import-json").value = "";
      showToast(`${res.inserted} perguntas importadas!`, false);
      loadAll();
    } catch (err) {
      showToast(err.message);
    }
  };

  (async function boot() {
    try {
      const me = await api("/api/auth/me");
      if (!me.is_admin) throw new Error("forbidden");
      $("admin-panel").classList.remove("hidden");
      await loadAll();
    } catch {
      $("auth-warning").classList.remove("hidden");
    }
  })();
})();
