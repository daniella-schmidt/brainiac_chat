"""Regras de agenda: horários disponíveis, criação, remarcação e cancelamento.

Datas/horas são guardadas como texto 'AAAA-MM-DD HH:MM' no fuso do estabelecimento.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .. import db
from ..integrations import calendar_sync
from ..utils import normalize, digits

FMT = "%Y-%m-%d %H:%M"
WEEKDAYS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
            "sexta-feira", "sábado", "domingo"]
BLOCKING = ("agendado", "confirmado")
APPOINTMENT_STATUSES = ("agendado", "confirmado", "concluido", "faltou", "cancelado")


# ---------- utilidades ----------
def now_local(tz: str = "America/Sao_Paulo") -> datetime:
    try:
        zone = ZoneInfo(tz)
    except Exception:
        try:
            zone = ZoneInfo("America/Sao_Paulo")
        except Exception:
            zone = timezone(timedelta(hours=-3))  # Brasília (sem horário de verão)
    return datetime.now(zone).replace(tzinfo=None)


def parse_date(text: str):
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime((text or "").strip(), fmt).date()
        except ValueError:
            continue
    return None


def parse_time(text: str):
    for fmt in ("%H:%M", "%Hh%M", "%Hh", "%H"):
        try:
            return datetime.strptime((text or "").strip(), fmt).time()
        except ValueError:
            continue
    return None


def get_establishment(est_id: int):
    return db.query("SELECT * FROM establishments WHERE id = ?", (est_id,), one=True)


def same_phone(a: str, b: str) -> bool:
    da, dbb = digits(a), digits(b)
    return len(da) >= 8 and len(dbb) >= 8 and da[-8:] == dbb[-8:]


# ---------- serviços ----------
def resolve_service(est, text: str):
    """Retorna (service_row|None, duracao, erro|None)."""
    services = db.query(
        "SELECT * FROM services WHERE establishment_id = ? AND active = 1 ORDER BY name", (est["id"],))
    if not services:
        return None, est["slot_minutes"], None
    names = [s["name"] for s in services]
    t = normalize(text)
    if not t:
        if len(services) == 1:
            return services[0], services[0]["duration_minutes"], None
        return None, 0, {"ok": False, "erro": "Informe qual serviço o cliente deseja.", "servicos": names}
    for s in services:
        if normalize(s["name"]) == t:
            return s, s["duration_minutes"], None
    for s in services:
        n = normalize(s["name"])
        if t in n or n in t:
            return s, s["duration_minutes"], None
    return None, 0, {"ok": False, "erro": "Serviço não encontrado no cadastro.", "servicos": names}


# ---------- disponibilidade ----------
def _hours_for(est_id: int, weekday: int):
    r = db.query("SELECT * FROM business_hours WHERE establishment_id = ? AND weekday = ?",
                 (est_id, weekday), one=True)
    if not r or r["closed"] or not r["open_time"] or not r["close_time"]:
        return None
    return r["open_time"], r["close_time"]


def available_slots(est, day, duration: int, exclude_id: int | None = None) -> list[str]:
    hrs = _hours_for(est["id"], day.weekday())
    if not hrs:
        return []
    opening = datetime.combine(day, parse_time(hrs[0]))
    closing = datetime.combine(day, parse_time(hrs[1]))
    rows = db.query(
        """SELECT start_at, end_at FROM appointments
           WHERE establishment_id = ? AND status IN ('agendado','confirmado')
             AND start_at < ? AND end_at > ? AND id != ?""",
        (est["id"], closing.strftime(FMT), opening.strftime(FMT), exclude_id or 0))
    busy = [(r["start_at"], r["end_at"]) for r in rows]
    now = now_local(est["timezone"])
    step = timedelta(minutes=max(est["slot_minutes"], 5))
    dur = timedelta(minutes=duration)
    slots, t = [], opening
    while t + dur <= closing:
        s, e = t.strftime(FMT), (t + dur).strftime(FMT)
        overlaps = sum(1 for b in busy if b[0] < e and b[1] > s)
        if t > now and overlaps < est["capacity"]:
            slots.append(t.strftime("%H:%M"))
        t += step
    return slots


def get_availability(est_id: int, date_str: str, service_text: str = "") -> dict:
    est = get_establishment(est_id)
    day = parse_date(date_str)
    if not day:
        return {"ok": False, "erro": "Data inválida. Use o formato AAAA-MM-DD."}
    service, duration, err = resolve_service(est, service_text)
    if err:
        return err
    slots = available_slots(est, day, duration)
    return {
        "ok": True,
        "data": day.isoformat(),
        "dia_da_semana": WEEKDAYS[day.weekday()],
        "servico": service["name"] if service else None,
        "duracao_minutos": duration,
        "horarios_disponiveis": slots,
        "observacao": "" if slots else "Não há horários nesta data (fechado, lotado ou data já passada).",
    }


# ---------- agendamentos ----------
def _appt_dict(row, service_name=None) -> dict:
    return {
        "agendamento_id": row["id"],
        "servico": service_name,
        "nome": row["customer_name"],
        "data": row["start_at"][:10],
        "hora": row["start_at"][11:16],
        "status": row["status"],
    }


def _service_name(service_id):
    if not service_id:
        return None
    r = db.query("SELECT name FROM services WHERE id = ?", (service_id,), one=True)
    return r["name"] if r else None


def create_appointment(est_id, service_text, name, phone, date_str, time_str,
                       notes="", source="ia", conversation_id=None) -> dict:
    est = get_establishment(est_id)
    name, phone = (name or "").strip(), (phone or "").strip()
    if not name:
        return {"ok": False, "erro": "Nome do cliente é obrigatório."}
    if len(digits(phone)) < 8:
        return {"ok": False, "erro": "Telefone inválido. Peça o telefone com DDD."}
    day, tm = parse_date(date_str), parse_time(time_str)
    if not day or not tm:
        return {"ok": False, "erro": "Data ou hora inválida. Use AAAA-MM-DD e HH:MM."}
    service, duration, err = resolve_service(est, service_text)
    if err:
        return err
    slots = available_slots(est, day, duration)
    hhmm = tm.strftime("%H:%M")
    if hhmm not in slots:
        return {"ok": False, "erro": "Horário indisponível.", "horarios_disponiveis": slots[:10]}
    start = datetime.combine(day, tm)
    end = start + timedelta(minutes=duration)
    appt_id = db.execute(
        """INSERT INTO appointments (establishment_id, service_id, customer_name, customer_phone,
           start_at, end_at, notes, source, conversation_id) VALUES (?,?,?,?,?,?,?,?,?)""",
        (est_id, service["id"] if service else None, name, phone,
         start.strftime(FMT), end.strftime(FMT), notes or "", source, conversation_id))
    result = {"ok": True, **_appt_dict(
        db.query("SELECT * FROM appointments WHERE id = ?", (appt_id,), one=True),
        service["name"] if service else None)}
    calendar_sync.provider.on_created(result)
    return result


def list_customer_appointments(est_id: int, phone: str) -> dict:
    est = get_establishment(est_id)
    now = now_local(est["timezone"]).strftime(FMT)
    rows = db.query(
        """SELECT * FROM appointments WHERE establishment_id = ? AND start_at >= ?
           AND status IN ('agendado','confirmado') ORDER BY start_at""", (est_id, now))
    found = [_appt_dict(r, _service_name(r["service_id"])) for r in rows
             if same_phone(r["customer_phone"], phone)]
    return {"ok": True, "agendamentos": found}


def _owned_appointment(est_id, appt_id, phone):
    r = db.query("SELECT * FROM appointments WHERE id = ? AND establishment_id = ?",
                 (appt_id, est_id), one=True)
    if not r or not same_phone(r["customer_phone"], phone):
        return None
    return r


def change_appointment_status(est_id: int, appt_id: int, status: str) -> dict:
    """Valida a disponibilidade antes de devolver uma reserva à agenda ativa."""
    if status not in APPOINTMENT_STATUSES:
        return {"ok": False, "erro": "Status inválido."}
    conn = db.get_db()
    # Mantém a verificação e a alteração juntas, sem outro escritor no intervalo.
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        row = db.query("SELECT * FROM appointments WHERE id = ? AND establishment_id = ?",
                       (appt_id, est_id), one=True)
        if not row:
            return {"ok": False, "erro": "Agendamento não encontrado."}
        if status in BLOCKING and row["status"] not in BLOCKING:
            start = datetime.strptime(row["start_at"], FMT)
            end = datetime.strptime(row["end_at"], FMT)
            duration = int((end - start).total_seconds() // 60)
            est = get_establishment(est_id)
            if start.strftime("%H:%M") not in available_slots(est, start.date(), duration, exclude_id=appt_id):
                return {"ok": False, "erro": "Não foi possível reativar o agendamento: horário indisponível. "
                        "Confira a capacidade e os horários de funcionamento."}
        conn.execute("UPDATE appointments SET status = ? WHERE id = ? AND establishment_id = ?",
                     (status, appt_id, est_id))
    out = {"ok": True, "agendamento_id": appt_id, "status": status}
    hook = calendar_sync.provider.on_cancelled if status == "cancelado" else calendar_sync.provider.on_updated
    hook(out)
    return out


def cancel_appointment(est_id: int, appt_id: int, phone: str) -> dict:
    r = _owned_appointment(est_id, appt_id, phone)
    if not r or r["status"] not in BLOCKING:
        return {"ok": False, "erro": "Agendamento não encontrado para este telefone."}
    db.execute("UPDATE appointments SET status = 'cancelado' WHERE id = ?", (appt_id,))
    out = {"ok": True, **_appt_dict(r, _service_name(r["service_id"])), "status": "cancelado"}
    calendar_sync.provider.on_cancelled(out)
    return out


def reschedule_appointment(est_id: int, appt_id: int, phone: str, date_str: str, time_str: str) -> dict:
    est = get_establishment(est_id)
    r = _owned_appointment(est_id, appt_id, phone)
    if not r or r["status"] not in BLOCKING:
        return {"ok": False, "erro": "Agendamento não encontrado para este telefone."}
    day, tm = parse_date(date_str), parse_time(time_str)
    if not day or not tm:
        return {"ok": False, "erro": "Data ou hora inválida. Use AAAA-MM-DD e HH:MM."}
    duration = int((datetime.strptime(r["end_at"], FMT) - datetime.strptime(r["start_at"], FMT)).total_seconds() // 60)
    slots = available_slots(est, day, duration, exclude_id=appt_id)
    if tm.strftime("%H:%M") not in slots:
        return {"ok": False, "erro": "Horário indisponível.", "horarios_disponiveis": slots[:10]}
    start = datetime.combine(day, tm)
    db.execute("UPDATE appointments SET start_at = ?, end_at = ? WHERE id = ?",
               (start.strftime(FMT), (start + timedelta(minutes=duration)).strftime(FMT), appt_id))
    row = db.query("SELECT * FROM appointments WHERE id = ?", (appt_id,), one=True)
    out = {"ok": True, **_appt_dict(row, _service_name(row["service_id"]))}
    calendar_sync.provider.on_updated(out)
    return out
