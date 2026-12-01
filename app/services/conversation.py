"""Orquestra uma conversa: persistência, histórico, chamada ao Gemini e transferência para humano.

É independente de canal: o chat web e o webhook de WhatsApp usam as mesmas funções.
"""
import logging
from flask import current_app

from .. import db
from . import assistant, gemini_service

log = logging.getLogger(__name__)

FALLBACK = ("Desculpe, estou com uma instabilidade no momento. Pode tentar novamente em instantes "
            "ou, se preferir, falar com a nossa equipe pelo telefone.")
NOT_CONFIGURED = "O atendimento automático ainda não foi configurado. Por favor, entre em contato diretamente com a equipe."


def get_establishment_by_slug(slug: str):
    est = db.query("SELECT * FROM establishments WHERE slug = ?", (slug,), one=True)
    if not est:
        return None, None
    asst = db.query("SELECT * FROM assistants WHERE establishment_id = ? AND active = 1 ORDER BY id LIMIT 1",
                    (est["id"],), one=True)
    return est, asst


def add_message(conv_id: int, role: str, content: str) -> int:
    mid = db.execute("INSERT INTO messages (conversation_id, role, content) VALUES (?,?,?)", (conv_id, role, content))
    db.execute("UPDATE conversations SET updated_at = datetime('now','localtime') WHERE id = ?", (conv_id,))
    return mid


def get_conversation(est_id: int, token: str):
    return db.query("SELECT * FROM conversations WHERE establishment_id = ? AND session_token = ?",
                    (est_id, token), one=True)


def start_conversation(est, asst, token: str, channel: str = "web", customer_name: str = ""):
    conv = get_conversation(est["id"], token)
    if conv:
        return conv
    cid = db.execute(
        "INSERT INTO conversations (establishment_id, assistant_id, session_token, channel, customer_name) VALUES (?,?,?,?,?)",
        (est["id"], asst["id"] if asst else None, token, channel, customer_name or ""))
    if asst:
        greeting = asst["greeting"] or (
            f"Olá! Sou {asst['name']}, assistente virtual de {est['name']}. Como posso ajudar você hoje?")
        add_message(cid, "assistant", greeting)
    return db.query("SELECT * FROM conversations WHERE id = ?", (cid,), one=True)


def list_messages(conv_id: int, after: int = 0):
    return db.query("SELECT id, role, content, created_at FROM messages WHERE conversation_id = ? AND id > ? ORDER BY id",
                    (conv_id, after))


def _history(conv_id: int) -> list[tuple[str, str]]:
    limit = current_app.config["HISTORY_LIMIT"]
    rows = db.query("SELECT role, content FROM (SELECT * FROM messages WHERE conversation_id = ? ORDER BY id DESC LIMIT ?) ORDER BY id",
                    (conv_id, limit))
    merged: list[list[str]] = []
    for r in rows:
        role = "user" if r["role"] == "user" else "model"
        text = r["content"] if r["role"] != "human" else f"[Atendente humano]: {r['content']}"
        if merged and merged[-1][0] == role:
            merged[-1][1] += "\n" + text
        else:
            merged.append([role, text])
    while merged and merged[0][0] != "user":   # o Gemini espera começar pelo cliente
        merged.pop(0)
    return [(r, t) for r, t in merged]


def process_message(slug: str, token: str, text: str, channel: str = "web", customer_name: str = "") -> dict:
    est, asst = get_establishment_by_slug(slug)
    if not est:
        return {"error": "Estabelecimento não encontrado", "code": 404}
    if not asst:
        return {"error": "Nenhuma secretária ativa neste estabelecimento", "code": 503}

    text = (text or "").strip()[: current_app.config["MAX_MESSAGE_LENGTH"]]
    if not text:
        return {"error": "Mensagem vazia", "code": 400}

    conv = start_conversation(est, asst, token, channel, customer_name)
    if conv["status"] == "closed":
        db.execute("UPDATE conversations SET status = 'active' WHERE id = ?", (conv["id"],))
    add_message(conv["id"], "user", text)

    reply = None
    if conv["status"] != "human_handoff":
        try:
            reply = gemini_service.generate_reply(
                assistant.build_system_prompt(est, asst), _history(conv["id"]),
                assistant.build_tools(est["id"], conv["id"]))
            reply = reply or FALLBACK
        except gemini_service.GeminiUnavailable:
            reply = NOT_CONFIGURED
        except Exception:
            log.exception("Falha ao chamar o Gemini")
            reply = FALLBACK
        add_message(conv["id"], "assistant", reply)

    conv = db.query("SELECT * FROM conversations WHERE id = ?", (conv["id"],), one=True)
    last = db.query("SELECT MAX(id) AS m FROM messages WHERE conversation_id = ?", (conv["id"],), one=True)["m"]
    return {"reply": reply, "status": conv["status"], "last_id": last, "conversation_id": conv["id"]}
