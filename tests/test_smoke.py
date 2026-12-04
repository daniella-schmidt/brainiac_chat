"""Teste de fumaça com o Gemini simulado (não precisa de chave de API)."""
import os, sys, tempfile
from datetime import timedelta
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app import create_app, db
from app.services import scheduling, assistant, gemini_service
from app.integrations import calendar_sync


def make_app():
    tmp = tempfile.mkdtemp()
    app = create_app({"DATABASE": os.path.join(tmp, "t.db"), "TESTING": True, "WEBHOOK_TOKEN": "tok",
                      "GOOGLE_CALENDAR_ID": ""})   # nunca chamar o Google de verdade nos testes
    with app.app_context():
        est = db.execute("INSERT INTO establishments (slug, name) VALUES ('demo','Demo')")
        db.execute("INSERT INTO assistants (establishment_id, name) VALUES (?, 'Ana')", (est,))
        db.execute("INSERT INTO services (establishment_id, name, duration_minutes) VALUES (?, 'Corte', 30)", (est,))
        for wd in range(7):
            db.execute("INSERT INTO business_hours (establishment_id, weekday, open_time, close_time, closed) VALUES (?,?,?,?,0)",
                       (est, wd, "09:00", "12:00"))
    return app


def test_scheduling_rules():
    app = make_app()
    with app.app_context():
        est = scheduling.get_establishment(1)
        day = (scheduling.now_local() + timedelta(days=2)).date().isoformat()
        slots = scheduling.get_availability(1, day, "corte")["horarios_disponiveis"]
        assert slots[0] == "09:00"
        ok = scheduling.create_appointment(1, "Corte", "Maria", "(49) 99999-1111", day, "09:00")
        assert ok["ok"]
        assert "09:00" not in scheduling.get_availability(1, day, "Corte")["horarios_disponiveis"]
        assert not scheduling.create_appointment(1, "Corte", "João", "49988887777", day, "09:00")["ok"]
        assert not scheduling.cancel_appointment(1, ok["agendamento_id"], "49900000000")["ok"]   # telefone errado
        assert scheduling.reschedule_appointment(1, ok["agendamento_id"], "49999991111", day, "10:00")["ok"]
        assert scheduling.cancel_appointment(1, ok["agendamento_id"], "49999991111")["ok"]
        assert "10:00" in scheduling.get_availability(1, day, "Corte")["horarios_disponiveis"]


def test_chat_flow_and_handoff(monkeypatch):
    app = make_app()
    calls = []

    def fake(system, history, tools):
        calls.append(history[-1][1])
        assert "assistente virtual" in system and "NUNCA invente" in system
        if "humano" in history[-1][1]:
            next(t for t in tools if t.__name__ == "transferir_para_atendimento_humano")("pedido do cliente")
            return "Vou chamar um atendente."
        return "Olá, como posso ajudar?"
    monkeypatch.setattr(gemini_service, "generate_reply", fake)
    client = app.test_client()
    token = "a" * 24
    r = client.post("/api/chat/demo/start", json={"session": token}).get_json()
    assert r["messages"][0]["role"] == "assistant"
    r = client.post("/api/chat/demo/message", json={"session": token, "message": "oi"}).get_json()
    assert r["reply"] == "Olá, como posso ajudar?" and r["status"] == "active"
    r = client.post("/api/chat/demo/message", json={"session": token, "message": "quero falar com humano"}).get_json()
    assert r["status"] == "human_handoff"
    r = client.post("/api/chat/demo/message", json={"session": token, "message": "alô?"}).get_json()
    assert r["reply"] is None                       # IA pausada
    assert len(calls) == 2
    assert client.post("/api/chat/demo/message", json={"session": "x", "message": "oi"}).status_code == 400


def test_admin_requires_login_and_pages_render():
    app = make_app()
    c = app.test_client()
    assert c.get("/admin/").status_code == 302
    c.post("/admin/login", data={"password": app.config["ADMIN_PASSWORD"]})
    for path in ["/admin/", "/admin/e/1/", "/admin/e/1/info", "/admin/e/1/assistant", "/admin/e/1/services",
                 "/admin/e/1/hours", "/admin/e/1/faqs", "/admin/e/1/appointments", "/admin/e/1/conversations",
                 "/admin/establishments/new", "/", "/chat/demo"]:
        assert c.get(path).status_code == 200, path


def test_back_buttons_point_to_parent_screen():
    app = make_app()
    c = app.test_client()
    c.post("/admin/login", data={"password": app.config["ADMIN_PASSWORD"]})
    with app.app_context():
        db.execute("INSERT INTO conversations (establishment_id, channel, session_token) VALUES (1, 'web', 'tok')")
    for path, parent in [("/admin/e/1/services", '"/admin/e/1/"'), ("/admin/e/1/", '"/admin/"'),
                         ("/admin/e/1/conversations/1", '"/admin/e/1/conversations"'),
                         ("/admin/establishments/new", '"/admin/"'), ("/chat/demo", '"/"')]:
        html = c.get(path).get_data(as_text=True)
        # pega a tag <a> que contém o primeiro "Voltar" da página e confere o href
        assert f'href={parent}' in html.split("Voltar")[0].rsplit("<a", 1)[-1], path


def test_webhook_auth():
    app = make_app()
    c = app.test_client()
    assert c.post("/webhooks/channel", json={}).status_code == 401
    assert c.post("/webhooks/channel", json={"slug": "demo"}, headers={"X-Webhook-Token": "tok"}).status_code == 400


class FakeGoogle:
    """Faz o papel da API do Google Calendar: guarda os eventos em memória e anota as chamadas."""
    def __init__(self, fail=False):
        self.events, self.calls, self.fail, self.n = {}, [], fail, 0

    def request(self, method, url, json=None, timeout=None):
        assert timeout, "toda chamada ao Google precisa de timeout"
        self.calls.append(method)
        if self.fail:
            raise ConnectionError("Google fora do ar")
        event_id = url.rsplit("/events", 1)[1].lstrip("/")
        status, body = 200, {}
        if method == "POST":
            self.n += 1
            event_id = f"ev{self.n}"
            self.events[event_id] = json
            body = {"id": event_id}
        elif event_id not in self.events:
            status = 404
        elif method == "PATCH":
            self.events[event_id] = json
        elif method == "DELETE":
            del self.events[event_id]

        class Resp:
            status_code = status
            def json(self): return body
            def raise_for_status(self):
                if status >= 400: raise RuntimeError(status)
        return Resp()


def _with_fake_google(monkeypatch, fake):
    monkeypatch.setattr(calendar_sync, "provider",
                        calendar_sync.GoogleCalendarProvider("x.json", "agenda@group.calendar.google.com", session=fake))


def _event_id(aid):
    return db.query("SELECT google_event_id FROM appointments WHERE id = ?", (aid,), one=True)["google_event_id"]


def test_google_calendar_follows_appointments(monkeypatch):
    app, fake = make_app(), FakeGoogle()
    _with_fake_google(monkeypatch, fake)
    with app.app_context():
        day = (scheduling.now_local() + timedelta(days=2)).date().isoformat()
        aid = scheduling.create_appointment(1, "Corte", "Maria", "49999991111", day, "09:00")["agendamento_id"]
        ev = fake.events[_event_id(aid)]
        assert ev["summary"].startswith("Corte · Maria")
        assert ev["start"] == {"dateTime": f"{day}T09:00:00", "timeZone": "America/Sao_Paulo"}
        assert ev["end"]["dateTime"] == f"{day}T09:30:00"

        scheduling.reschedule_appointment(1, aid, "49999991111", day, "10:00")
        assert fake.events[_event_id(aid)]["start"]["dateTime"] == f"{day}T10:00:00"

        scheduling.cancel_appointment(1, aid, "49999991111")
        assert fake.events == {} and _event_id(aid) is None


def test_admin_status_change_syncs_google(monkeypatch):
    app, fake = make_app(), FakeGoogle()
    _with_fake_google(monkeypatch, fake)
    c = app.test_client()
    c.post("/admin/login", data={"password": app.config["ADMIN_PASSWORD"]})
    with app.app_context():
        day = (scheduling.now_local() + timedelta(days=2)).date().isoformat()
        aid = scheduling.create_appointment(1, "Corte", "Maria", "49999991111", day, "09:00")["agendamento_id"]
    c.post(f"/admin/e/1/appointments/{aid}/status", data={"status": "cancelado"})
    assert fake.events == {}                         # cancelar pelo painel tira da agenda
    c.post(f"/admin/e/1/appointments/{aid}/status", data={"status": "agendado"})
    assert len(fake.events) == 1                     # reativar põe de volta


def test_google_failure_does_not_block_scheduling(monkeypatch):
    app, fake = make_app(), FakeGoogle(fail=True)
    _with_fake_google(monkeypatch, fake)
    with app.app_context():
        day = (scheduling.now_local() + timedelta(days=2)).date().isoformat()
        r = scheduling.create_appointment(1, "Corte", "Maria", "49999991111", day, "09:00")
        assert r["ok"] and fake.calls == ["POST"]
        assert scheduling.cancel_appointment(1, r["agendamento_id"], "49999991111")["ok"]


def test_old_database_gets_google_event_id_column():
    import sqlite3
    path = os.path.join(tempfile.mkdtemp(), "old.db")
    old = sqlite3.connect(path)   # banco criado antes da integração, sem a coluna nova
    old.execute("""CREATE TABLE appointments (id INTEGER PRIMARY KEY, establishment_id INTEGER, service_id INTEGER,
                   customer_name TEXT, customer_phone TEXT, start_at TEXT, end_at TEXT, status TEXT, notes TEXT,
                   source TEXT, conversation_id INTEGER, created_at TEXT)""")
    old.commit(); old.close()
    app = create_app({"DATABASE": path, "TESTING": True, "GOOGLE_CALENDAR_ID": ""})
    with app.app_context():
        cols = {r["name"] for r in db.query("PRAGMA table_info(appointments)")}
    assert "google_event_id" in cols


def test_gemini_retries_without_thinking_on_generic_400(monkeypatch):
    """gemini-3.5-flash-lite recusa thinking_budget=0 com um 400 genérico ("invalid argument"), sem citar
    "think" na mensagem. A reserva precisa tentar de novo sem thinking em vez de desistir do modelo."""
    from google.genai import errors

    class Models:
        def generate_content(self, model, contents, config):
            if config.thinking_config is not None:
                raise errors.ClientError(400, {"error": {"code": 400, "status": "INVALID_ARGUMENT",
                                                         "message": "Request contains an invalid argument."}})
            class R: text = "oi"
            return R()

    class Client: models = Models()

    monkeypatch.setattr(gemini_service, "_get_client", lambda *a: Client())
    monkeypatch.setattr(gemini_service, "_no_think", set())
    app = make_app()
    app.config.update(GEMINI_API_KEY="x", GEMINI_MODEL="lite", GEMINI_FALLBACK_MODELS="")
    with app.app_context():
        assert gemini_service.generate_reply("sistema", [("user", "oi")], []) == "oi"


def test_gemini_reaches_last_fallback_when_others_hang(monkeypatch):
    """Bug de 2026-12-04: o principal e a 1a reserva davam 504 depois de ~11s cada. Os 20s do DEADLINE
    acabavam antes da 2a reserva (a única saudável) ser tentada, e a mensagem falhava. Cada modelo
    precisa ter seu próprio limite de tempo para o último ainda ter vez."""
    from google.genai import errors

    class Clock:            # relógio falso: nada de esperar de verdade no teste
        t = 1000.0
        def perf_counter(self): return self.t
        def time(self): return self.t
    clock = Clock()
    called = []

    class Models:
        def generate_content(self, model, contents, config):
            called.append(model)
            limite = (config.http_options.timeout / 1000) if config.http_options else 999
            if limite < 10:             # regra real do Google: prazo menor que 10s volta 400
                raise errors.ClientError(400, {"error": {"code": 400, "status": "INVALID_ARGUMENT",
                    "message": "Manually set deadline 7s is too short. Minimum allowed deadline is 10s."}})
            if model == "saudavel":
                clock.t += 1
                class R: text = "ok"
                return R()
            if limite < 11:             # o cliente corta antes: erro de timeout (rede)
                clock.t += limite
                raise TimeoutError("timeout do cliente")
            clock.t += 11               # o Google desiste e devolve 504
            raise errors.ServerError(504, {"error": {"code": 504, "status": "DEADLINE_EXCEEDED",
                                                     "message": "Deadline expired before operation could complete."}})

    class Client: models = Models()

    monkeypatch.setattr(gemini_service, "_get_client", lambda *a: Client())
    monkeypatch.setattr(gemini_service, "time", clock)
    monkeypatch.setattr(gemini_service, "_cool", {})
    monkeypatch.setattr(gemini_service, "_dead", set())
    monkeypatch.setattr(gemini_service, "_no_think", set())
    monkeypatch.setattr(gemini_service, "_best", None)
    app = make_app()
    app.config.update(GEMINI_API_KEY="x", GEMINI_MODEL="lento1", GEMINI_FALLBACK_MODELS="lento2,saudavel")
    inicio = clock.t
    with app.app_context():
        assert gemini_service.generate_reply("sistema", [("user", "oi")], []) == "ok"
    assert called == ["lento1", "lento2", "saudavel"]
    assert clock.t - inicio <= gemini_service.DEADLINE


def test_rich_shows_bold_without_injecting_html():
    from app.ui import rich
    assert rich("a **Limpeza** às **08:00**") == "a <strong>Limpeza</strong> às <strong>08:00</strong>"
    assert rich("* um\n* dois") == "• um\n• dois"
    assert rich("**<script>x</script>**") == "<strong>&lt;script&gt;x&lt;/script&gt;</strong>"


@pytest.mark.parametrize("old_status", ["cancelado", "concluido", "faltou"])
@pytest.mark.parametrize("new_status", ["agendado", "confirmado"])
def test_admin_reactivation_respects_capacity(monkeypatch, old_status, new_status):
    app, fake = make_app(), FakeGoogle()
    _with_fake_google(monkeypatch, fake)
    c = app.test_client()
    c.post("/admin/login", data={"password": app.config["ADMIN_PASSWORD"]})
    with app.app_context():
        day = (scheduling.now_local() + timedelta(days=2)).date().isoformat()
        aid = scheduling.create_appointment(1, "Corte", "Maria", "49999991111", day, "09:00")["agendamento_id"]
        scheduling.change_appointment_status(1, aid, old_status)
        scheduling.create_appointment(1, "Corte", "João", "49999992222", day, "09:00")
    calls_before = list(fake.calls)
    res = c.post(f"/admin/e/1/appointments/{aid}/status", data={"status": new_status}, follow_redirects=True)
    assert "Não foi possível reativar" in res.get_data(as_text=True)
    assert fake.calls == calls_before  # uma alteração rejeitada não sincroniza o calendário
    with app.app_context():
        assert db.query("SELECT status FROM appointments WHERE id = ?", (aid,), one=True)["status"] == old_status
        db.execute("UPDATE establishments SET capacity = 2 WHERE id = 1")
    c.post(f"/admin/e/1/appointments/{aid}/status", data={"status": new_status})
    with app.app_context():
        assert db.query("SELECT status FROM appointments WHERE id = ?", (aid,), one=True)["status"] == new_status
    assert len(fake.calls) > len(calls_before)


def test_reactivation_checks_full_original_duration():
    app = make_app()
    with app.app_context():
        day = (scheduling.now_local() + timedelta(days=2)).date().isoformat()
        db.execute("UPDATE services SET duration_minutes = 60 WHERE id = 1")
        aid = scheduling.create_appointment(1, "Corte", "Maria", "49999991111", day, "09:00")["agendamento_id"]
        scheduling.cancel_appointment(1, aid, "49999991111")
        db.execute("UPDATE services SET duration_minutes = 30 WHERE id = 1")
        other = scheduling.create_appointment(1, "Corte", "João", "49999992222", day, "09:30")["agendamento_id"]
        assert not scheduling.change_appointment_status(1, aid, "agendado")["ok"]
        scheduling.reschedule_appointment(1, other, "49999992222", day, "10:00")
        assert scheduling.change_appointment_status(1, aid, "agendado")["ok"]
        # Mudar de agendado para confirmado não deve contar a própria reserva como conflito.
        assert scheduling.change_appointment_status(1, aid, "confirmado")["ok"]


def test_status_change_rejects_foreign_appointment_and_invalid_status(monkeypatch):
    app, fake = make_app(), FakeGoogle()
    _with_fake_google(monkeypatch, fake)
    with app.app_context():
        day = (scheduling.now_local() + timedelta(days=2)).date().isoformat()
        aid = scheduling.create_appointment(1, "Corte", "Maria", "49999991111", day, "09:00")["agendamento_id"]
        calls_before = list(fake.calls)
        assert not scheduling.change_appointment_status(2, aid, "cancelado")["ok"]
        assert not scheduling.change_appointment_status(1, aid, "invalido")["ok"]
        assert db.query("SELECT status FROM appointments WHERE id = ?", (aid,), one=True)["status"] == "agendado"
        assert fake.calls == calls_before


def _hours_form():
    return {key: value for wd in range(7) for key, value in
            [(f"open_{wd}", "09:00"), (f"close_{wd}", "12:00")]}


@pytest.mark.parametrize("opening,closing", [
    ("11:00", "09:00"), ("09:00", "09:00"), ("", "12:00"),
    ("09:00", ""), ("25:00", "12:00"), ("09:00", "texto"),
])
def test_invalid_business_hours_preserve_all_saved_days(opening, closing):
    app = make_app()
    c = app.test_client()
    c.post("/admin/login", data={"password": app.config["ADMIN_PASSWORD"]})
    with app.app_context():
        before = [dict(r) for r in db.query("SELECT * FROM business_hours ORDER BY weekday")]
    form = _hours_form()
    form.update(open_0="08:00", open_6=opening, close_6=closing)
    res = c.post("/admin/e/1/hours", data=form)
    assert res.status_code == 400
    assert "Domingo:" in res.get_data(as_text=True)
    assert 'name="open_0" value="08:00"' in res.get_data(as_text=True)  # mantém o preenchimento para corrigir
    with app.app_context():
        assert [dict(r) for r in db.query("SELECT * FROM business_hours ORDER BY weekday")] == before


def test_business_hours_save_closed_days_without_times():
    from html.parser import HTMLParser

    class Inputs(HTMLParser):
        def __init__(self):
            super().__init__()
            self.fields = {}
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == "input" and "name" in attrs:
                self.fields[attrs["name"]] = attrs

    app = make_app()
    c = app.test_client()
    c.post("/admin/login", data={"password": app.config["ADMIN_PASSWORD"]})
    form = _hours_form()
    form.update(open_0="08:00", close_0="17:00", closed_6="on")
    # Campos disabled não são enviados pelo navegador; valores extras também são ignorados no servidor.
    del form["open_6"]
    form["close_6"] = "inválido"
    assert c.post("/admin/e/1/hours", data=form).status_code == 302
    with app.app_context():
        rows = db.query("SELECT * FROM business_hours ORDER BY weekday")
        assert len(rows) == 7
        assert (rows[0]["open_time"], rows[0]["close_time"], rows[0]["closed"]) == ("08:00", "17:00", 0)
        assert (rows[6]["open_time"], rows[6]["close_time"], rows[6]["closed"]) == (None, None, 1)
    parser = Inputs()
    parser.feed(c.get("/admin/e/1/hours").get_data(as_text=True))
    for name in ("open_6", "close_6"):
        assert "disabled" in parser.fields[name]
        assert "required" not in parser.fields[name]
    assert "checked" in parser.fields["closed_6"]
    assert "required" in parser.fields["open_0"]
    form = _hours_form()
    assert c.post("/admin/e/1/hours", data=form).status_code == 302
    with app.app_context():
        assert db.query("SELECT closed FROM business_hours WHERE weekday = 6", one=True)["closed"] == 0


def test_conversation_list_preview_hides_markdown_asterisks():
    app = make_app()
    c = app.test_client()
    c.post("/admin/login", data={"password": app.config["ADMIN_PASSWORD"]})
    with app.app_context():
        conv = db.execute("INSERT INTO conversations (establishment_id, channel, session_token) VALUES (1, 'web', 'tok')")
        db.execute("INSERT INTO messages (conversation_id, role, content) VALUES (?, 'assistant', 'Sua **Limpeza** foi agendada')", (conv,))
    html = c.get("/admin/e/1/conversations").get_data(as_text=True)
    assert "Sua Limpeza foi agendada" in html and "**" not in html
