"""Carrega um estabelecimento de exemplo: python seed.py"""
from app import create_app, db

app = create_app()

with app.app_context():
    if db.query("SELECT id FROM establishments WHERE slug = 'clinica-vida-plena'", one=True):
        print("Exemplo já existe.")
        raise SystemExit

    est = db.execute(
        """INSERT INTO establishments (slug, name, segment, description, address, phone, extra_info, slot_minutes)
           VALUES ('clinica-vida-plena', 'Clínica Vida Plena', 'Clínica médica e odontológica',
           'Clínica com atendimento humanizado em clínica geral, dermatologia e odontologia.',
           'Rua das Acácias, 120, Centro', '(49) 3555-0000',
           'Aceitamos Pix, cartões de crédito e débito. Convênios: não aceitamos convênios no momento. Estacionamento gratuito nos fundos.', 30)""")
    db.execute("""INSERT INTO assistants (establishment_id, name, personality, tone, formality, greeting, instructions)
                  VALUES (?,?,?,?,?,?,?)""",
               (est, "Helena", "calorosa, paciente e objetiva", "acolhedor", "neutro",
                "Olá! Eu sou a Helena, assistente virtual da Clínica Vida Plena. Posso ajudar com informações, agendamentos e dúvidas. Como posso ajudar?",
                "Nunca dê orientação médica. Para sintomas graves, oriente a procurar urgência e transfira para humano."))
    for name, desc, price, dur, prof in [
        ("Consulta clínica geral", "Avaliação clínica de rotina", 250.0, 30, "Dra. Marina Souza"),
        ("Consulta dermatológica", "Avaliação de pele, cabelos e unhas", 320.0, 30, "Dr. Paulo Reis"),
        ("Limpeza odontológica", "Profilaxia e remoção de tártaro", 180.0, 60, "Dra. Camila Torres"),
    ]:
        db.execute("INSERT INTO services (establishment_id, name, description, price, duration_minutes, professional) VALUES (?,?,?,?,?,?)",
                   (est, name, desc, price, dur, prof))
    for wd in range(7):
        opening, closing, closed = ("08:00", "18:00", 0) if wd < 5 else (("08:00", "12:00", 0) if wd == 5 else (None, None, 1))
        db.execute("INSERT INTO business_hours (establishment_id, weekday, open_time, close_time, closed) VALUES (?,?,?,?,?)",
                   (est, wd, opening, closing, closed))
    for q, a in [
        ("Vocês aceitam convênios?", "No momento atendemos apenas particular. Emitimos recibo para pedido de reembolso."),
        ("Preciso levar algum documento?", "Sim, um documento com foto. Para menores de idade, venha com um responsável."),
        ("Posso remarcar a consulta?", "Pode, com pelo menos 24 horas de antecedência."),
    ]:
        db.execute("INSERT INTO faqs (establishment_id, question, answer) VALUES (?,?,?)", (est, q, a))
    print("Exemplo criado: http://localhost:5000/chat/clinica-vida-plena")
