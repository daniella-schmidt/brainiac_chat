// Mostra **texto** como negrito e "* item" como "• item" (o Gemini responde em markdown).
// Monta os nós com textContent, nunca innerHTML: mensagem de cliente não injeta HTML.
// Mesma regra do filtro `rich` em app/ui.py (mensagens renderizadas no servidor).
window.fillRich = function (el, text) {
  el.textContent = "";
  String(text || "").replace(/^(\s*)\* /gm, "$1• ").split(/\*\*(.+?)\*\*/s).forEach(function (part, i) {
    if (i % 2) {
      var b = document.createElement("strong");
      b.textContent = part;
      el.appendChild(b);
    } else if (part) {
      el.appendChild(document.createTextNode(part));
    }
  });
  return el;
};
