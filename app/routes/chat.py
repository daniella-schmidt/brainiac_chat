"""Interface de atendimento do cliente (chat web) e API JSON."""
import re
from flask import Blueprint, render_template, request, jsonify, abort

from ..services import conversation as svc

bp = Blueprint("chat", __name__)
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


def _token():
    data = request.get_json(silent=True) or {}
    token = data.get("session") or request.args.get("session", "")
    if not TOKEN_RE.match(token or ""):
        abort(400, "Sessão inválida")
    return token, data


def _messages_payload(conv, after=0):
    return [dict(id=m["id"], role=m["role"], content=m["content"], created_at=m["created_at"]) for m in svc.list_messages(conv["id"], after)]


@bp.get("/chat/<slug>")
def page(slug):
    est, asst = svc.get_establishment_by_slug(slug)
    if not est:
        abort(404)
    return render_template("chat.html", est=est, asst=asst)


@bp.post("/api/chat/<slug>/start")
def start(slug):
    token, _ = _token()
    est, asst = svc.get_establishment_by_slug(slug)
    if not est or not asst:
        return jsonify(error="Atendimento indisponível"), 404
    conv = svc.start_conversation(est, asst, token)
    return jsonify(status=conv["status"], messages=_messages_payload(conv))


@bp.post("/api/chat/<slug>/message")
def message(slug):
    token, data = _token()
    result = svc.process_message(slug, token, data.get("message", ""), "web", (data.get("name") or "")[:80])
    if "error" in result:
        return jsonify(error=result["error"]), result["code"]
    return jsonify(result)


@bp.get("/api/chat/<slug>/messages")
def poll(slug):
    token, _ = _token()
    est, _asst = svc.get_establishment_by_slug(slug)
    if not est:
        return jsonify(error="não encontrado"), 404
    conv = svc.get_conversation(est["id"], token)
    if not conv:
        return jsonify(status="active", messages=[])
    after = request.args.get("after", 0, type=int)
    return jsonify(status=conv["status"], messages=_messages_payload(conv, after))
