"""Ponto de extensão para calendários externos (Google Calendar, Outlook...).

Implemente uma subclasse de CalendarProvider e atribua a `provider` para que
cada agendamento criado/alterado/cancelado seja espelhado no calendário externo.
O banco local é a fonte da verdade: falha no calendário externo nunca impede o agendamento.
"""
import logging

from .. import db

log = logging.getLogger(__name__)


class CalendarProvider:
    def on_created(self, appointment: dict) -> None:
        pass

    def on_updated(self, appointment: dict) -> None:
        pass

    def on_cancelled(self, appointment: dict) -> None:
        pass


class GoogleCalendarProvider(CalendarProvider):
    """Espelha os agendamentos numa agenda do Google (mão única: Brainiac -> Calendar).

    Usa uma conta de serviço: a agenda precisa estar compartilhada com o e-mail dela
    com a permissão "Fazer alterações nos eventos".
    """
    API = "https://www.googleapis.com/calendar/v3/calendars/{cal}/events"
    TIMEOUT = 5  # segundos: o Google lento não pode travar a resposta da secretária

    def __init__(self, credentials_file: str, calendar_id: str, session=None):
        from urllib.parse import quote
        self.url = self.API.format(cal=quote(calendar_id, safe=""))
        if session is None:
            from google.oauth2 import service_account
            from google.auth.transport.requests import AuthorizedSession
            creds = service_account.Credentials.from_service_account_file(
                credentials_file, scopes=["https://www.googleapis.com/auth/calendar.events"])
            session = AuthorizedSession(creds)
        self.session = session

    # ---------- ganchos ----------
    def on_created(self, appointment):
        self._safe(self._upsert, appointment)

    def on_updated(self, appointment):
        self._safe(self._upsert, appointment)

    def on_cancelled(self, appointment):
        self._safe(self._delete, appointment)

    # ---------- internos ----------
    def _safe(self, fn, appointment):
        try:
            fn(appointment["agendamento_id"])
        except Exception:
            log.exception("Google Calendar: falha ao sincronizar o agendamento %s", appointment.get("agendamento_id"))

    def _row(self, appt_id):
        return db.query(
            """SELECT a.*, s.name AS service_name, e.name AS est_name, e.timezone
               FROM appointments a JOIN establishments e ON e.id = a.establishment_id
               LEFT JOIN services s ON s.id = a.service_id WHERE a.id = ?""", (appt_id,), one=True)

    def _event(self, r):
        title = f"{r['service_name'] or 'Atendimento'} · {r['customer_name']}"
        desc = f"Cliente: {r['customer_name']}\nTelefone: {r['customer_phone']}\nStatus: {r['status']}"
        if r["notes"]:
            desc += f"\nObservações: {r['notes']}"

        def when(s):  # 'AAAA-MM-DD HH:MM' no fuso do estabelecimento
            return {"dateTime": s.replace(" ", "T") + ":00", "timeZone": r["timezone"]}
        return {"summary": f"{title} ({r['est_name']})", "description": desc,
                "start": when(r["start_at"]), "end": when(r["end_at"])}

    def _upsert(self, appt_id):
        r = self._row(appt_id)
        if not r:
            return
        if r["status"] == "cancelado":
            return self._delete(appt_id)
        if r["google_event_id"]:
            resp = self.session.request("PATCH", f"{self.url}/{r['google_event_id']}",
                                        json=self._event(r), timeout=self.TIMEOUT)
            if resp.status_code not in (404, 410):  # evento apagado à mão na agenda: cria de novo
                resp.raise_for_status()
                return
        resp = self.session.request("POST", self.url, json=self._event(r), timeout=self.TIMEOUT)
        resp.raise_for_status()
        db.execute("UPDATE appointments SET google_event_id = ? WHERE id = ?", (resp.json()["id"], appt_id))

    def _delete(self, appt_id):
        r = self._row(appt_id)
        if not r or not r["google_event_id"]:
            return
        resp = self.session.request("DELETE", f"{self.url}/{r['google_event_id']}", timeout=self.TIMEOUT)
        if resp.status_code not in (404, 410):  # já não existia: tudo certo
            resp.raise_for_status()
        db.execute("UPDATE appointments SET google_event_id = NULL WHERE id = ?", (appt_id,))


provider: CalendarProvider = CalendarProvider()


def configure(app) -> None:
    """Liga o Google Calendar quando GOOGLE_CALENDAR_ID e o arquivo de credenciais existem."""
    global provider
    provider = CalendarProvider()
    cal, creds = app.config.get("GOOGLE_CALENDAR_ID"), app.config.get("GOOGLE_CREDENTIALS_FILE")
    if app.testing:
        return
    # print e não log: o run.py não configura logging e cada pessoa do grupo precisa ver o estado ao iniciar
    if not cal:
        print("Google Calendar: desligado (GOOGLE_CALENDAR_ID vazio no .env)")
        return
    import os
    if not creds or not os.path.isfile(creds):
        print(f"Google Calendar: DESLIGADO, arquivo de credenciais não encontrado: {creds}")
        return
    provider = GoogleCalendarProvider(creds, cal)
    print(f"Google Calendar: ligado ({cal})")
