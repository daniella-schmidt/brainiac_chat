(function () {
  const root = document.getElementById("adminchat");
  if (!root) return;
  const log = root.querySelector(".log");
  const form = root.querySelector("form");
  const input = form.querySelector("textarea");
  const send = form.querySelector("button");
  const state = document.getElementById("chatstate");

  let lastId = 0, busy = false;
  const hhmm = (m) => (m.created_at || "").slice(11, 16);

  function add(m) {
    const human = m.role === "human";
    const client = m.role === "user";
    const row = document.createElement("div");
    row.className = "msgrow " + (human ? "out" : "in");

    const col = document.createElement("div");
    col.className = "mcol";
    const meta = document.createElement("div");
    meta.className = "meta";
    const who = document.createElement("b");
    who.textContent = human ? "Atendente" : client ? "Cliente" : "IA";
    meta.append(who, " • " + hhmm(m));
    const bubble = document.createElement("div");
    bubble.className = "bubble " + (human ? "me" : "");
    bubble.textContent = m.content;   // textContent evita injeção de HTML
    col.append(meta, bubble);
    row.appendChild(col);
    log.appendChild(row);
  }

  function setStatus(s) {
    if (!state) return;
    state.textContent = s === "human_handoff" ? "Atendente humano (IA pausada)"
                      : s === "closed" ? "Encerrada" : "IA respondendo";
  }

  async function poll() {
    try {
      const res = await fetch(root.dataset.poll + "?after=" + lastId);
      if (!res.ok) return;
      const data = await res.json();
      const bottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 40;
      data.messages.forEach(m => { add(m); lastId = Math.max(lastId, m.id); });
      if (data.messages.length && bottom) log.scrollTop = log.scrollHeight;
      setStatus(data.status);
    } catch (e) { /* tenta no próximo ciclo */ }
  }

  async function sendReply() {
    const text = input.value.trim();
    if (!text || busy) return;
    busy = true; send.disabled = true;
    try {
      await fetch(root.dataset.reply, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text })
      });
      input.value = "";
      await poll();
      log.scrollTop = log.scrollHeight;
    } finally {
      busy = false; send.disabled = false; input.focus();
    }
  }

  form.addEventListener("submit", (ev) => { ev.preventDefault(); sendReply(); });
  input.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); sendReply(); }
  });

  poll().then(() => { log.scrollTop = log.scrollHeight; });
  setInterval(poll, 3000);
})();