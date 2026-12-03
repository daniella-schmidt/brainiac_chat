"""Painel administrativo."""
import hmac
from datetime import timedelta

from flask import (Blueprint, render_template, request, redirect, url_for,
                   flash, session, abort, current_app, jsonify)
from .. import db
from ..services import scheduling, conversation as conv_svc
from ..services.assistant import TOPICS
from ..utils import slugify
from .. import ui

bp = Blueprint("admin", __name__, url_prefix="/admin")

TONES = ["acolhedor", "profissional", "descontraído", "objetivo", "empático"]
FORMALITIES = ["formal", "neutro", "informal"]
APPT_STATUS = scheduling.APPOINTMENT_STATUSES


@bp.before_request
def require_login():
    if request.endpoint == "admin.login":
        return None
    if not session.get("admin"):
        return redirect(url_for("admin.login", next=request.path))
    return None


@bp.context_processor
def nav_context():
    if not session.get("admin"):
        return {}
    return {
        "nav_ests": db.query("SELECT id, name FROM establishments ORDER BY name"),
        "nav_handoff": db.query("SELECT COUNT(*) n FROM conversations WHERE status = 'human_handoff'", one=True)["n"],
    }


def _trend(table, est_id=None):
    """Total, últimos 7 dias e variação % em relação aos 7 dias anteriores."""
    if table == "messages":
        base, col, est_col = "FROM messages m JOIN conversations c ON c.id = m.conversation_id", "m.created_at", "c.establishment_id"
    else:
        base, col, est_col = f"FROM {table} t", "t.created_at", "t.establishment_id"
    flt = f" AND {est_col} = ?" if est_id else ""
    args = (est_id,) if est_id else ()
    one = lambda extra: db.query(f"SELECT COUNT(*) n {base} WHERE 1=1{extra}{flt}", args, one=True)["n"]
    cur = one(f" AND date({col}) >= date('now','localtime','-6 days')")
    prev = one(f" AND date({col}) >= date('now','localtime','-13 days') AND date({col}) < date('now','localtime','-6 days')")
    return {"total": one(""), "recent": cur,
            "delta": round((cur - prev) * 100 / prev, 1) if prev else None}


def _chart(est_id=None, days=14):
    now = scheduling.now_local()
    flt = " AND establishment_id = ?" if est_id else ""
    rows = {r["d"]: r["n"] for r in db.query(
        f"""SELECT date(created_at) d, COUNT(*) n FROM conversations
            WHERE date(created_at) >= date('now','localtime','-{days - 1} days'){flt} GROUP BY d""",
        (est_id,) if est_id else ())}
    labels = [(now - timedelta(days=i)).date() for i in range(days - 1, -1, -1)]
    values = [rows.get(d.isoformat(), 0) for d in labels]
    chart = ui.smooth_area(values)
    chart["xlabels"] = [{"x": chart["xs"][i], "t": d.strftime("%d/%m")} for i, d in enumerate(labels) if i % 2 == 0]
    chart["series"] = values
    chart["dates"] = [d.strftime("%d/%m") for d in labels]
    return chart


def _recent_conversations(est_id=None, limit=5):
    flt = "WHERE c.establishment_id = ?" if est_id else ""
    return db.query(
        f"""SELECT c.*, e.name AS est_name FROM conversations c JOIN establishments e ON e.id = c.establishment_id
            {flt} ORDER BY c.updated_at DESC LIMIT {limit}""", (est_id,) if est_id else ())


def _waiting(est_id=None):
    flt = "AND c.establishment_id = ?" if est_id else ""
    return db.query(
        f"""SELECT c.*, e.name AS est_name FROM conversations c JOIN establishments e ON e.id = c.establishment_id
            WHERE c.status = 'human_handoff' {flt} ORDER BY c.updated_at DESC LIMIT 6""", (est_id,) if est_id else ())


def get_est(est_id):
    est = db.query("SELECT * FROM establishments WHERE id = ?", (est_id,), one=True)
    if not est:
        abort(404)
    return est


def to_int(value, default, minimum=1, maximum=1440):
    try:
        return max(minimum, min(maximum, int(value)))
    except (TypeError, ValueError):
        return default


def unique_slug(name, ignore_id=None):
    base = slugify(name)
    slug, n = base, 2
    while True:
        row = db.query("SELECT id FROM establishments WHERE slug = ?", (slug,), one=True)
        if not row or row["id"] == ignore_id:
            return slug
        slug, n = f"{base}-{n}", n + 1


# ---------- autenticação ----------
@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        pwd = request.form.get("password", "")
        if hmac.compare_digest(pwd, current_app.config["ADMIN_PASSWORD"]):
            session["admin"] = True
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/admin") else url_for("admin.dashboard"))
        flash("Senha incorreta.", "error")
    return render_template("login.html")


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("admin.login"))


# ---------- visão geral ----------
@bp.get("/")
def dashboard():
    now = scheduling.now_local().strftime(scheduling.FMT)
    ests = db.query(
        """SELECT e.*,
           (SELECT COUNT(*) FROM conversations c WHERE c.establishment_id = e.id) AS n_conv,
           (SELECT COUNT(*) FROM conversations c WHERE c.establishment_id = e.id AND c.status = 'human_handoff') AS n_handoff,
           (SELECT COUNT(*) FROM appointments a WHERE a.establishment_id = e.id
              AND a.status IN ('agendado','confirmado') AND a.start_at >= ?) AS n_appt
           FROM establishments e ORDER BY e.name""", (now,))
    return render_template(
        "dashboard.html", ests=ests, chart=_chart(), recent=_recent_conversations(), waiting=_waiting(),
        t_conv=_trend("conversations"), t_msg=_trend("messages"), t_appt=_trend("appointments"),
        n_ests=len(ests), n_waiting=sum(e["n_handoff"] for e in ests))


# ---------- estabelecimentos ----------
@bp.route("/establishments/new", methods=["GET", "POST"])
def establishment_new():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("Informe o nome do estabelecimento.", "error")
            return render_template("est_new.html")
        est_id = db.execute(
            "INSERT INTO establishments (slug, name, segment) VALUES (?,?,?)",
            (unique_slug(name), name, request.form.get("segment", "").strip()))
        db.execute("INSERT INTO assistants (establishment_id, name, personality) VALUES (?,?,?)",
                   (est_id, "Assistente", "cordial, atenciosa e eficiente"))
        for wd in range(7):
            db.execute("INSERT INTO business_hours (establishment_id, weekday, open_time, close_time, closed) VALUES (?,?,?,?,?)",
                       (est_id, wd, "09:00", "18:00", 1 if wd >= 5 else 0))
        flash("Estabelecimento criado. Agora configure a secretária e os serviços.", "ok")
        return redirect(url_for("admin.est_overview", est_id=est_id))
    return render_template("est_new.html")


@bp.get("/e/<int:est_id>/")
def est_overview(est_id):
    est = get_est(est_id)
    q = lambda sql, *a: db.query(sql, (est_id, *a), one=True)["n"]
    total = q("SELECT COUNT(*) n FROM conversations WHERE establishment_id = ?")
    handoff_ever = q("SELECT COUNT(*) n FROM conversations WHERE establishment_id = ? AND handoff_reason != ''")
    now = scheduling.now_local(est["timezone"]).strftime(scheduling.FMT)
    stats = {
        "autonomia": round(100 * (total - handoff_ever) / total) if total else 0,
        "agendamentos_futuros": q("SELECT COUNT(*) n FROM appointments WHERE establishment_id = ? AND status IN ('agendado','confirmado') AND start_at >= ?", now),
        "agendamentos_ia": q("SELECT COUNT(*) n FROM appointments WHERE establishment_id = ? AND source = 'ia'"),
        "cancelamentos": q("SELECT COUNT(*) n FROM appointments WHERE establishment_id = ? AND status = 'cancelado'"),
    }
    upcoming = db.query(
        """SELECT a.*, s.name AS service_name FROM appointments a LEFT JOIN services s ON s.id = a.service_id
           WHERE a.establishment_id = ? AND a.status IN ('agendado','confirmado') AND a.start_at >= ?
           ORDER BY a.start_at LIMIT 5""", (est_id, now))
    topics = db.query("""SELECT COALESCE(topic,'sem classificação') t, COUNT(*) n FROM conversations
                         WHERE establishment_id = ? GROUP BY t ORDER BY n DESC""", (est_id,))
    return render_template(
        "est_overview.html", est=est, section="overview", stats=stats, chart=_chart(est_id), upcoming=upcoming,
        topics=topics, recent=_recent_conversations(est_id), waiting=_waiting(est_id),
        t_conv=_trend("conversations", est_id), t_msg=_trend("messages", est_id), t_appt=_trend("appointments", est_id))


@bp.route("/e/<int:est_id>/info", methods=["GET", "POST"])
def est_info(est_id):
    est = get_est(est_id)
    if request.method == "POST":
        f = request.form
        name = f.get("name", "").strip()
        if not name:
            flash("O nome é obrigatório.", "error")
        else:
            db.execute(
                """UPDATE establishments SET name=?, slug=?, segment=?, description=?, address=?, phone=?,
                   extra_info=?, timezone=?, slot_minutes=?, capacity=? WHERE id=?""",
                (name, unique_slug(f.get("slug") or name, est_id), f.get("segment", "").strip(),
                 f.get("description", "").strip(), f.get("address", "").strip(), f.get("phone", "").strip(),
                 f.get("extra_info", "").strip(), f.get("timezone", "America/Sao_Paulo").strip(),
                 to_int(f.get("slot_minutes"), 30, 5, 240), to_int(f.get("capacity"), 1, 1, 50), est_id))
            flash("Dados salvos.", "ok")
            return redirect(url_for("admin.est_info", est_id=est_id))
    return render_template("est_info.html", est=est, section="info")


@bp.post("/e/<int:est_id>/delete")
def est_delete(est_id):
    get_est(est_id)
    db.execute("DELETE FROM establishments WHERE id = ?", (est_id,))
    flash("Estabelecimento removido.", "ok")
    return redirect(url_for("admin.dashboard"))


# ---------- secretária virtual ----------
@bp.route("/e/<int:est_id>/assistant", methods=["GET", "POST"])
def est_assistant(est_id):
    est = get_est(est_id)
    asst = db.query("SELECT * FROM assistants WHERE establishment_id = ? ORDER BY id LIMIT 1", (est_id,), one=True)
    if request.method == "POST":
        f = request.form
        vals = (f.get("name", "").strip() or "Assistente", f.get("personality", "").strip(),
                f.get("tone", "acolhedor"), f.get("formality", "neutro"), f.get("greeting", "").strip(),
                f.get("instructions", "").strip(), 1 if f.get("active") else 0)
        if asst:
            db.execute("""UPDATE assistants SET name=?, personality=?, tone=?, formality=?, greeting=?,
                          instructions=?, active=? WHERE id=?""", (*vals, asst["id"]))
        else:
            db.execute("""INSERT INTO assistants (name, personality, tone, formality, greeting, instructions, active,
                          establishment_id) VALUES (?,?,?,?,?,?,?,?)""", (*vals, est_id))
        flash("Secretária salva.", "ok")
        return redirect(url_for("admin.est_assistant", est_id=est_id))
    return render_template("est_assistant.html", est=est, asst=asst, section="assistant",
                           tones=TONES, formalities=FORMALITIES)


# ---------- serviços ----------
@bp.route("/e/<int:est_id>/services", methods=["GET", "POST"])
def est_services(est_id):
    est = get_est(est_id)
    if request.method == "POST":
        f = request.form
        name = f.get("name", "").strip()
        if name:
            try:
                price = float(f.get("price", "").replace(",", ".")) if f.get("price", "").strip() else None
            except ValueError:
                price = None
            db.execute("""INSERT INTO services (establishment_id, name, description, price, duration_minutes, professional)
                          VALUES (?,?,?,?,?,?)""",
                       (est_id, name, f.get("description", "").strip(), price,
                        to_int(f.get("duration"), 30, 5, 480), f.get("professional", "").strip()))
            flash("Serviço adicionado.", "ok")
        return redirect(url_for("admin.est_services", est_id=est_id))
    rows = db.query("SELECT * FROM services WHERE establishment_id = ? ORDER BY name", (est_id,))
    return render_template("est_services.html", est=est, services=rows, section="services")


@bp.post("/e/<int:est_id>/services/<int:sid>/delete")
def service_delete(est_id, sid):
    get_est(est_id)
    db.execute("DELETE FROM services WHERE id = ? AND establishment_id = ?", (sid, est_id))
    return redirect(url_for("admin.est_services", est_id=est_id))


# ---------- horários ----------
@bp.route("/e/<int:est_id>/hours", methods=["GET", "POST"])
def est_hours(est_id):
    est = get_est(est_id)
    if request.method == "POST":
        hours, errors = {}, []
        for wd in range(7):
            f = request.form
            closed = bool(f.get(f"closed_{wd}"))
            opening, closing = f.get(f"open_{wd}", "").strip(), f.get(f"close_{wd}", "").strip()
            hours[wd] = {"open_time": opening, "close_time": closing, "closed": closed}
            if closed:
                continue
            start, end = scheduling.parse_time(opening), scheduling.parse_time(closing)
            if not start or not end or start.strftime("%H:%M") != opening or end.strftime("%H:%M") != closing:
                errors.append(f"{scheduling.WEEKDAYS[wd].capitalize()}: informe abertura e fechamento válidos (HH:MM).")
            elif start >= end:
                errors.append(f"{scheduling.WEEKDAYS[wd].capitalize()}: o fechamento deve ser depois da abertura.")
        if errors:
            for error in errors:
                flash(error, "error")
            return render_template("est_hours.html", est=est, hours=hours, weekdays=scheduling.WEEKDAYS,
                                   section="hours"), 400
        conn = db.get_db()
        with conn:
            conn.execute("DELETE FROM business_hours WHERE establishment_id = ?", (est_id,))
            conn.executemany(
                "INSERT INTO business_hours (establishment_id, weekday, open_time, close_time, closed) VALUES (?,?,?,?,?)",
                [(est_id, wd, None if h["closed"] else h["open_time"],
                  None if h["closed"] else h["close_time"], int(h["closed"])) for wd, h in hours.items()])
        flash("Horários salvos.", "ok")
        return redirect(url_for("admin.est_hours", est_id=est_id))
    rows = {r["weekday"]: r for r in db.query("SELECT * FROM business_hours WHERE establishment_id = ?", (est_id,))}
    return render_template("est_hours.html", est=est, hours=rows, weekdays=scheduling.WEEKDAYS, section="hours")


# ---------- FAQ ----------
@bp.route("/e/<int:est_id>/faqs", methods=["GET", "POST"])
def est_faqs(est_id):
    est = get_est(est_id)
    if request.method == "POST":
        q, a = request.form.get("question", "").strip(), request.form.get("answer", "").strip()
        if q and a:
            db.execute("INSERT INTO faqs (establishment_id, question, answer) VALUES (?,?,?)", (est_id, q, a))
            flash("Pergunta adicionada.", "ok")
        return redirect(url_for("admin.est_faqs", est_id=est_id))
    rows = db.query("SELECT * FROM faqs WHERE establishment_id = ? ORDER BY id", (est_id,))
    return render_template("est_faqs.html", est=est, faqs=rows, section="faqs")


@bp.post("/e/<int:est_id>/faqs/<int:fid>/delete")
def faq_delete(est_id, fid):
    get_est(est_id)
    db.execute("DELETE FROM faqs WHERE id = ? AND establishment_id = ?", (fid, est_id))
    return redirect(url_for("admin.est_faqs", est_id=est_id))


# ---------- agendamentos ----------
@bp.route("/e/<int:est_id>/appointments", methods=["GET", "POST"])
def est_appointments(est_id):
    est = get_est(est_id)
    if request.method == "POST":
        f = request.form
        res = scheduling.create_appointment(est_id, f.get("service", ""), f.get("name"), f.get("phone"),
                                            f.get("date"), f.get("time"), f.get("notes", ""), source="admin")
        if res.get("ok"):
            flash("Agendamento criado.", "ok")
        else:
            extra = f" Horários livres: {', '.join(res['horarios_disponiveis'])}." if res.get("horarios_disponiveis") else ""
            flash(res["erro"] + extra, "error")
        return redirect(url_for("admin.est_appointments", est_id=est_id))
    status = request.args.get("status", "")
    sql = """SELECT a.*, s.name AS service_name FROM appointments a LEFT JOIN services s ON s.id = a.service_id
             WHERE a.establishment_id = ?"""
    args = [est_id]
    if status in APPT_STATUS:
        sql += " AND a.status = ?"
        args.append(status)
    rows = db.query(sql + " ORDER BY a.start_at DESC LIMIT 200", args)
    services = db.query("SELECT * FROM services WHERE establishment_id = ? AND active = 1 ORDER BY name", (est_id,))
    return render_template("est_appointments.html", est=est, appts=rows, services=services,
                           statuses=APPT_STATUS, current=status, section="appointments")


@bp.post("/e/<int:est_id>/appointments/<int:aid>/status")
def appointment_status(est_id, aid):
    get_est(est_id)
    new = request.form.get("status")
    res = scheduling.change_appointment_status(est_id, aid, new)
    if not res["ok"]:
        flash(res["erro"], "error")
    return redirect(request.referrer or url_for("admin.est_appointments", est_id=est_id))


# ---------- conversas ----------
def _conversation_list(est_id, status):
    sql = """SELECT c.*, (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) AS n_msgs,
             (SELECT content FROM messages m WHERE m.conversation_id = c.id ORDER BY id DESC LIMIT 1) AS last_msg
             FROM conversations c WHERE c.establishment_id = ?"""
    args = [est_id]
    if status in ("active", "human_handoff", "closed"):
        sql += " AND c.status = ?"
        args.append(status)
    return db.query(sql + " ORDER BY c.updated_at DESC LIMIT 200", args)


@bp.get("/e/<int:est_id>/conversations")
def est_conversations(est_id):
    est = get_est(est_id)
    status = request.args.get("status", "")
    return render_template("est_conversations.html", est=est, convs=_conversation_list(est_id, status),
                           current=status, conv=None, msgs=[], section="conversations")


@bp.get("/e/<int:est_id>/conversations/<int:cid>")
def conversation_detail(est_id, cid):
    est = get_est(est_id)
    conv = db.query("SELECT * FROM conversations WHERE id = ? AND establishment_id = ?", (cid, est_id), one=True)
    if not conv:
        abort(404)
    status = request.args.get("status", "")
    return render_template("est_conversations.html", est=est, convs=_conversation_list(est_id, status),
                           current=status, conv=conv, msgs=conv_svc.list_messages(cid), section="conversations")


def _own_conv(est_id, cid):
    get_est(est_id)
    conv = db.query("SELECT * FROM conversations WHERE id = ? AND establishment_id = ?", (cid, est_id), one=True)
    if not conv:
        abort(404)
    return conv


@bp.post("/e/<int:est_id>/conversations/<int:cid>/reply")
def conversation_reply(est_id, cid):
    conv = _own_conv(est_id, cid)
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or request.form.get("text") or "").strip()
    if text:
        conv_svc.add_message(cid, "human", text[:2000])
        # atendente respondeu = assume a conversa (a IA pausa)
        if conv["status"] != "human_handoff":
            db.execute("""UPDATE conversations SET status = 'human_handoff',
                          handoff_reason = CASE WHEN handoff_reason = '' THEN 'Atendente assumiu a conversa' ELSE handoff_reason END,
                          updated_at = datetime('now','localtime') WHERE id = ?""", (cid,))
    if request.is_json:
        return jsonify(ok=True)
    return redirect(url_for("admin.conversation_detail", est_id=est_id, cid=cid))


@bp.get("/e/<int:est_id>/conversations/<int:cid>/messages")
def conversation_poll(est_id, cid):
    conv = _own_conv(est_id, cid)
    after = request.args.get("after", 0, type=int)
    msgs = [dict(id=m["id"], role=m["role"], content=m["content"], created_at=m["created_at"])
            for m in conv_svc.list_messages(cid, after)]
    return jsonify(status=conv["status"], messages=msgs)

@bp.post("/e/<int:est_id>/conversations/<int:cid>/status")
def conversation_status(est_id, cid):
    get_est(est_id)
    new = request.form.get("status")
    if new in ("active", "closed", "human_handoff"):
        db.execute("UPDATE conversations SET status = ?, updated_at = datetime('now','localtime') WHERE id = ? AND establishment_id = ?",
                   (new, cid, est_id))
    if request.form.get("back"):
        return redirect(request.referrer or url_for("admin.dashboard"))
    return redirect(url_for("admin.conversation_detail", est_id=est_id, cid=cid))
