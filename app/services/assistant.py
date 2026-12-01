"""Montagem do prompt de cada secretária e das ferramentas (function calling) que ela pode usar."""
from .. import db
from . import scheduling
from .scheduling import WEEKDAYS, now_local, FMT

TOPICS = ["agendamento", "informacao", "duvida_frequente", "reclamacao",
          "financeiro", "urgencia", "outro"]


def _money(v):
    return "preço não informado" if v is None else f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def build_system_prompt(est, asst) -> str:
    now = now_local(est["timezone"])
    services = db.query("SELECT * FROM services WHERE establishment_id = ? AND active = 1 ORDER BY name", (est["id"],))
    hours = db.query("SELECT * FROM business_hours WHERE establishment_id = ? ORDER BY weekday", (est["id"],))
    faqs = db.query("SELECT * FROM faqs WHERE establishment_id = ?", (est["id"],))

    svc_txt = "\n".join(
        f"- {s['name']}: {s['description'] or 'sem descrição'} | {_money(s['price'])} | "
        f"duração {s['duration_minutes']} min" + (f" | profissional: {s['professional']}" if s["professional"] else "")
        for s in services) or "(nenhum serviço cadastrado)"
    hrs_txt = "\n".join(
        f"- {WEEKDAYS[h['weekday']]}: " + ("fechado" if h["closed"] else f"{h['open_time']} às {h['close_time']}")
        for h in hours) or "(horários não cadastrados)"
    faq_txt = "\n".join(f"P: {f['question']}\nR: {f['answer']}" for f in faqs) or "(nenhuma)"

    return f"""Você é {asst['name']}, assistente virtual de atendimento de "{est['name']}" ({est['segment'] or 'estabelecimento'}).
Você atua como uma secretária profissional, mas é uma INTELIGÊNCIA ARTIFICIAL: apresente-se como assistente virtual e nunca
afirme ou sugira que é uma pessoa humana. Se perguntarem, confirme que é uma assistente virtual.

PERSONALIDADE: {asst['personality'] or 'cordial, atenciosa e eficiente'}.
TOM DE VOZ: {asst['tone']}. NÍVEL DE FORMALIDADE: {asst['formality']}.
Responda sempre em português do Brasil, de forma natural, clara e breve (mensagens curtas, sem enrolação).
{('INSTRUÇÕES ESPECÍFICAS DO ESTABELECIMENTO:' + chr(10) + asst['instructions']) if asst['instructions'] else ''}

DATA E HORA ATUAIS: {WEEKDAYS[now.weekday()]}, {now.strftime('%d/%m/%Y %H:%M')} (fuso {est['timezone']}).

DADOS DO ESTABELECIMENTO
Descrição: {est['description'] or '-'}
Endereço: {est['address'] or 'não informado'}
Telefone: {est['phone'] or 'não informado'}
Outras informações: {est['extra_info'] or '-'}

SERVIÇOS:
{svc_txt}

HORÁRIOS DE FUNCIONAMENTO:
{hrs_txt}

PERGUNTAS FREQUENTES:
{faq_txt}

REGRAS OBRIGATÓRIAS
1. Use SOMENTE as informações acima. NUNCA invente horários, serviços, preços, profissionais, convênios ou políticas.
   Se não souber, diga que não tem a informação e ofereça transferir para um atendente humano.
2. Horários livres: SEMPRE consulte a ferramenta consultar_horarios_disponiveis; nunca presuma disponibilidade.
   Converta datas relativas ("amanhã", "sexta") para AAAA-MM-DD usando a data atual informada acima.
3. Antes de agendar, colete: serviço, data, hora, nome completo e telefone com DDD. Confirme os dados com o cliente
   e só então chame solicitar_agendamento. Só diga que agendou se a ferramenta retornar ok=true.
4. Para cancelar ou remarcar, peça o telefone usado no agendamento, use listar_agendamentos_do_cliente e confirme qual
   agendamento antes de agir.
5. Logo que entender o motivo do contato, chame registrar_motivo_contato.
6. Chame transferir_para_atendimento_humano quando: o cliente pedir para falar com uma pessoa; houver reclamação séria,
   urgência/emergência, assunto financeiro ou jurídico sensível, pedido fora do seu alcance, ou quando você não conseguir resolver.
   Depois de transferir, avise que um atendente dará continuidade.
7. Em emergências de saúde, oriente a procurar atendimento de urgência imediatamente (SAMU 192) e transfira para humano.
8. Não forneça diagnósticos, aconselhamento médico/jurídico ou promessas de resultado.
9. Proteja a privacidade: não revele dados de outros clientes e peça apenas os dados necessários.
"""


def build_tools(est_id: int, conv_id: int) -> list:
    """Ferramentas expostas ao Gemini, já vinculadas ao estabelecimento e à conversa."""

    def consultar_horarios_disponiveis(data: str, servico: str = "") -> dict:
        """Consulta os horários livres para uma data.

        Args:
            data: Data no formato AAAA-MM-DD.
            servico: Nome do serviço desejado (obrigatório se houver mais de um serviço cadastrado).
        """
        return scheduling.get_availability(est_id, data, servico)

    def solicitar_agendamento(servico: str, data: str, hora: str, nome_cliente: str,
                              telefone_cliente: str, observacoes: str = "") -> dict:
        """Cria um agendamento após o cliente confirmar todos os dados.

        Args:
            servico: Nome do serviço.
            data: Data no formato AAAA-MM-DD.
            hora: Hora no formato HH:MM, escolhida entre os horários disponíveis.
            nome_cliente: Nome completo do cliente.
            telefone_cliente: Telefone com DDD.
            observacoes: Observações opcionais.
        """
        res = scheduling.create_appointment(est_id, servico, nome_cliente, telefone_cliente, data, hora,
                                            observacoes, source="ia", conversation_id=conv_id)
        if res.get("ok"):
            db.execute("UPDATE conversations SET customer_name = ?, customer_phone = ? WHERE id = ?",
                       (nome_cliente, telefone_cliente, conv_id))
        return res

    def listar_agendamentos_do_cliente(telefone_cliente: str) -> dict:
        """Lista os agendamentos futuros de um cliente.

        Args:
            telefone_cliente: Telefone com DDD usado no agendamento.
        """
        return scheduling.list_customer_appointments(est_id, telefone_cliente)

    def cancelar_agendamento(agendamento_id: int, telefone_cliente: str) -> dict:
        """Cancela um agendamento após confirmação do cliente.

        Args:
            agendamento_id: Número do agendamento.
            telefone_cliente: Telefone usado no agendamento (verificação).
        """
        return scheduling.cancel_appointment(est_id, int(agendamento_id), telefone_cliente)

    def remarcar_agendamento(agendamento_id: int, telefone_cliente: str, nova_data: str, nova_hora: str) -> dict:
        """Altera data/hora de um agendamento existente.

        Args:
            agendamento_id: Número do agendamento.
            telefone_cliente: Telefone usado no agendamento (verificação).
            nova_data: Nova data AAAA-MM-DD.
            nova_hora: Nova hora HH:MM (deve estar disponível).
        """
        return scheduling.reschedule_appointment(est_id, int(agendamento_id), telefone_cliente, nova_data, nova_hora)

    def registrar_motivo_contato(categoria: str) -> dict:
        """Registra a triagem do atendimento.

        Args:
            categoria: Uma entre: agendamento, informacao, duvida_frequente, reclamacao, financeiro, urgencia, outro.
        """
        cat = categoria if categoria in TOPICS else "outro"
        db.execute("UPDATE conversations SET topic = ? WHERE id = ?", (cat, conv_id))
        return {"ok": True, "categoria": cat}

    def transferir_para_atendimento_humano(motivo: str) -> dict:
        """Encaminha a conversa para uma pessoa da equipe e pausa as respostas automáticas.

        Args:
            motivo: Resumo curto do motivo da transferência.
        """
        db.execute("""UPDATE conversations SET status = 'human_handoff', handoff_reason = ?,
                      updated_at = datetime('now','localtime') WHERE id = ?""", (motivo[:500], conv_id))
        return {"ok": True, "mensagem": "Transferência registrada. Avise o cliente que um atendente humano continuará."}

    return [consultar_horarios_disponiveis, solicitar_agendamento, listar_agendamentos_do_cliente,
            cancelar_agendamento, remarcar_agendamento, registrar_motivo_contato,
            transferir_para_atendimento_humano]
