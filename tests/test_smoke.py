"""Teste de fumaça com o Gemini simulado (não precisa de chave de API)."""
import os, sys, tempfile
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app import create_app, db
from app.services import scheduling, assistant, gemini_service


def make_app():
    tmp = tempfile.mkdtemp()
    app = create_app({"DATABASE": os.path.join(tmp, "t.db"), "TESTING": True, "WEBHOOK_TOKEN": "tok"})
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
