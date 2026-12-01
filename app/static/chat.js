(function () {
  const root = document.getElementById("chat");
  const slug = root.dataset.slug;
  const botName = root.dataset.assistant;
  const log = document.getElementById("log");
  const form = document.getElementById("form");
  const input = document.getElementById("input");
  const send = document.getElementById("send");
  const notice = document.getElementById("notice");

  const clock = () => new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });

  // cria a linha da mensagem (textContent evita injeção de HTML)
  function add(role, text, time) {
    const mine = role === "user";
    const row = document.createElement("div");
    row.className = "msgrow " + (mine ? "out" : "in");
    if (!mine) {
      const av = document.createElement("span");
      av.className = "avatar sm bot";
      av.textContent = (role === "human" ? "A" : botName.charAt(0).toUpperCase());
      row.appendChild(av);
    }
    const col = document.createElement("div");
    col.className = "mcol";
    const meta = document.createElement("div");
    meta.className = "meta";
    const who = document.createElement("b");
    who.textContent = mine ? "Você" : role === "human" ? "Atendente" : botName;
    meta.append(who, " • " + (time || clock()));
    const bubble = document.createElement("div");
    bubble.className = "bubble " + (mine ? "me" : role === "human" ? "human" : "");
    bubble.textContent = text;
    col.append(meta, bubble);
    row.appendChild(col);
    log.appendChild(row);
    log.scrollTop = log.scrollHeight;
    return row;
  }
  const hhmm = (m) => (m.created_at || "").slice(11, 16);

  if (root.dataset.ready !== "1") {
    add("assistant", "Este atendimento está indisponível no momento.");
    input.disabled = send.disabled = true;
    return;
  }

  // identificador anônimo da conversa, guardado só neste navegador
  let session = null;
  try { session = localStorage.getItem("sv_session_" + slug); } catch (e) {}
  if (!session) {
    const bytes = crypto.getRandomValues(new Uint8Array(18));
    session = Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
    try { localStorage.setItem("sv_session_" + slug, session); } catch (e) {}
  }

  let lastId = 0, busy = false;
  function setStatus(status) { notice.hidden = status !== "human_handoff"; }

  async function api(path, options) {
    const res = await fetch("/api/chat/" + slug + path, options);
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || "Erro de conexão");
    return res.json();
  }

  async function start() {
    const data = await api("/start", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session }) });
    data.messages.forEach(m => { add(m.role, m.content, hhmm(m)); lastId = Math.max(lastId, m.id); });
    setStatus(data.status);
  }

  async function poll() {
    if (busy) return;
    try {
      const data = await api("/messages?session=" + session + "&after=" + lastId);
      data.messages.forEach(m => { add(m.role, m.content, hhmm(m)); lastId = Math.max(lastId, m.id); });
      setStatus(data.status);
    } catch (e) { /* tenta de novo no próximo ciclo */ }
  }

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const text = input.value.trim();
    if (!text || busy) return;
    input.value = "";
    busy = true; send.disabled = true;
    add("user", text);
    const typing = add("assistant", "Digitando…");
    typing.querySelector(".bubble").classList.add("typing");
    try {
      const data = await api("/message", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session, message: text }) });
      typing.remove();
      if (data.reply) add("assistant", data.reply);
      lastId = Math.max(lastId, data.last_id || 0);
      setStatus(data.status);
    } catch (e) {
      typing.remove();
      add("assistant", "Não foi possível enviar sua mensagem. Verifique sua conexão e tente de novo.");
    } finally {
      busy = false; send.disabled = false; input.focus();
    }
  });

  start().catch(() => add("assistant", "Não foi possível iniciar o atendimento. Recarregue a página."));
  setInterval(poll, 5000);
})();
