"""Webhook genérico para canais externos (WhatsApp, Telegram, etc.).

Um conector (Meta Cloud API, Twilio, Evolution API...) deve encaminhar a mensagem recebida para
POST /webhooks/channel com o cabeçalho X-Webhook-Token e JSON:
    {"slug": "clinica-vida-plena", "channel": "whatsapp", "from": "5549999999999",
     "name": "Maria", "text": "Quero marcar uma consulta"}
A resposta traz {"reply": "..."}; o conector envia esse texto de volta ao cliente.
Se `reply` for nulo, a conversa está com atendimento humano.
"""
import hmac
from flask import Blueprint, request, jsonify, current_app

from ..services import conversation as svc

bp = Blueprint("webhooks", __name__, url_prefix="/webhooks")


@bp.post("/channel")
def channel_webhook():
    expected = current_app.config["WEBHOOK_TOKEN"]
    given = request.headers.get("X-Webhook-Token", "")
    if not expected or not hmac.compare_digest(expected, given):
        return jsonify(error="não autorizado"), 401
    data = request.get_json(silent=True) or {}
    sender = str(data.get("from", "")).strip()
    if not sender or not data.get("slug"):
        return jsonify(error="campos 'slug' e 'from' são obrigatórios"), 400
    channel = str(data.get("channel", "whatsapp"))[:20]
    result = svc.process_message(data["slug"], f"{channel}:{sender}"[:64].replace(":", "_"),
                                 data.get("text", ""), channel, str(data.get("name", ""))[:80])
    if "error" in result:
        return jsonify(error=result["error"]), result["code"]
    return jsonify(reply=result["reply"], status=result["status"])
