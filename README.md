# Secretárias Virtuais Inteligentes

Plataforma web em Python que cria **secretárias virtuais com inteligência artificial** (Google Gemini) para
estabelecimentos que atendem o público: consultórios, clínicas, salões, escritórios e pequenas empresas.

Cada estabelecimento cadastra seus serviços, horários e perguntas frequentes, e a secretária virtual conversa
com os clientes em linguagem natural, responde dúvidas, faz agendamentos e passa o atendimento para uma pessoa
quando necessário.

---

## 1. Sobre a aplicação

### O que ela faz
- **Atendimento conversacional**: conversa natural, com memória do que já foi dito.
- **Personalização**: cada secretária tem nome, personalidade, tom de voz, formalidade, saudação e instruções próprias.
- **Informações do estabelecimento**: serviços, preços, durações, profissionais, endereço, telefone e horários.
- **Perguntas frequentes**: respostas automáticas às dúvidas recorrentes.
- **Agendamentos**: consulta horários livres, agenda, remarca e cancela (o cliente é identificado pelo telefone).
- **Triagem**: identifica o motivo do contato (agendamento, informação, reclamação, urgência etc.).
- **Transferência para humano**: ao detectar um caso que a IA não deve resolver, pausa as respostas automáticas e avisa a equipe.
- **Histórico**: todas as conversas ficam registradas e podem ser consultadas no painel.
- **Vários estabelecimentos**: cada empresa tem sua própria secretária, com dados independentes.
- **Painel administrativo** com indicadores de atendimento.

### Regras de segurança da IA
- Apresenta-se sempre como **assistente virtual**, nunca como pessoa.
- Usa **somente** os dados cadastrados: não inventa horários, serviços, preços ou políticas.
- Horários livres e agendamentos vêm do banco de dados (via ferramentas), nunca de "chute" do modelo.
- Não dá diagnóstico, aconselhamento médico ou jurídico; em emergência, orienta procurar urgência e transfere para humano.

### Tecnologias
| Parte | Tecnologia |
|---|---|
| Linguagem / backend | Python 3.10+ e Flask |
| Inteligência artificial | Google Gemini API (SDK `google-genai`, com *function calling*) |
| Banco de dados | SQLite (pode migrar para PostgreSQL) |
| Interface | HTML, CSS e JavaScript simples, responsiva, com modo escuro |
| Integrações | Webhook genérico para canais (ex.: WhatsApp) e gancho para calendários |

### Como funciona uma conversa
1. O cliente envia uma mensagem pelo chat web (ou por um canal integrado).
2. O sistema monta as instruções da secretária (identidade, tom, serviços, horários, FAQ, data e hora atuais, regras).
3. O histórico recente é enviado ao Gemini.
4. Se precisar, o Gemini chama **ferramentas**: consultar horários, agendar, listar, remarcar, cancelar,
   registrar o motivo do contato e transferir para humano.
5. A resposta volta ao cliente e tudo fica salvo no histórico.
6. Se houve transferência, a conversa fica **"Aguardando atendente"**: a IA para de responder e a equipe responde pelo painel.

### Estrutura do projeto
```
run.py                        ponto de entrada
seed.py                       cria um estabelecimento de exemplo
requirements.txt              dependências
.env.example                  modelo de configuração
app/
  __init__.py                 criação da aplicação Flask
  config.py                   configurações (lê o .env)
  db.py                       banco SQLite (tabelas e consultas)
  utils.py                    funções auxiliares
  services/
    gemini_service.py         chamada ao Gemini (com novas tentativas e modelos reserva)
    assistant.py              instruções da secretária e ferramentas da IA
    scheduling.py             regras de agenda
    conversation.py           conversas, histórico e transferência para humano
  routes/
    chat.py                   chat do cliente e API
    admin.py                  painel administrativo
  integrations/
    whatsapp.py               webhook genérico de canais
    calendar_sync.py          gancho para Google Calendar/Outlook
  templates/  static/         telas (painel e chat)
tests/test_smoke.py           testes automatizados (Gemini simulado)
```

---

## 2. Como rodar a aplicação

### Pré-requisitos
- **Python 3.10 ou superior** (python.org). No Windows, marque "Add Python to PATH" na instalação.
- Uma **chave da API do Gemini**, gratuita, em https://aistudio.google.com/apikey

### Passo a passo (Windows, PowerShell)

```powershell
# 1. entre na pasta do projeto
cd caminho\para\brainiac_chat

# 2. crie e ative o ambiente virtual
#    (no Windows use "py"; "python" só funciona depois que o .venv estiver ativo)
py -m venv .venv
.venv\Scripts\activate

# 3. instale as dependências
pip install -r requirements.txt

# 4. crie o arquivo de configuração
copy .env.example .env

# 5. edite o .env e coloque sua chave (veja a seção 3)

# 6. (opcional) carregue o estabelecimento de exemplo
python seed.py

# 7. inicie a aplicação
python run.py
```

Se o PowerShell bloquear a ativação do ambiente virtual, rode uma vez:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

Se aparecer `Python was not found; run without arguments to install from the Microsoft Store`, o comando
`python` está apontando para o atalho da Microsoft Store. Use `py` no lugar de `python` para criar o `.venv`
(o lançador `py` vem com o instalador do python.org).

### Passo a passo (Linux / macOS)

```bash
cd brainiac_chat
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # edite e coloque sua chave
python seed.py              # opcional
python run.py
```

### Endereços
| O que | Endereço |
|---|---|
| Página inicial (lista de estabelecimentos) | http://127.0.0.1:5000/ |
| Chat do cliente (exemplo) | http://127.0.0.1:5000/chat/clinica-vida-plena |
| Painel administrativo | http://127.0.0.1:5000/admin |

A senha do painel é a definida em `ADMIN_PASSWORD` no `.env`.

---

## 3. Configuração (arquivo `.env`)

```
GEMINI_API_KEY=cole_sua_chave_aqui
GEMINI_MODEL=gemini-3.8-flash
GEMINI_FALLBACK_MODELS=gemini-3.6-flash,gemini-3.5-flash-lite
SECRET_KEY=troque-por-um-texto-longo-e-aleatorio
ADMIN_PASSWORD=troque-esta-senha
WEBHOOK_TOKEN=
```

| Variável | Para que serve |
|---|---|
| `GEMINI_API_KEY` | Chave da API do Gemini (obrigatória) |
| `GEMINI_MODEL` | Modelo principal |
| `GEMINI_FALLBACK_MODELS` | Modelos reserva, separados por vírgula, usados se o principal estiver indisponível |
| `SECRET_KEY` | Protege a sessão de login do painel |
| `ADMIN_PASSWORD` | Senha do painel administrativo |
| `WEBHOOK_TOKEN` | Senha do webhook de canais externos (deixe vazio se não usar) |
| `DATABASE_PATH` | (opcional) caminho do arquivo SQLite |

Os nomes dos modelos mudam com o tempo e dependem da sua conta. A lista atual está em
https://ai.google.dev/gemini-api/docs/models. Depois de editar o `.env`, reinicie o `python run.py`.

---

## 4. Como usar

1. Abra o painel em `/admin` e entre com a senha.
2. **Crie um estabelecimento** (ou use o exemplo carregado pelo `seed.py`).
3. Preencha as abas do estabelecimento:
   - **Dados**: endereço, telefone, fuso horário, intervalo entre horários e outras informações.
   - **Secretária**: nome, personalidade, tom, formalidade, saudação e instruções específicas.
   - **Serviços**: nome, descrição, preço, duração e profissional.
   - **Horários**: dias e horas de funcionamento.
   - **Perguntas frequentes**: perguntas e respostas prontas.
4. Clique em **Abrir chat do cliente** e converse com a secretária.
5. Acompanhe em **Agendamentos** e **Conversas**; em **Indicadores** veja os números do atendimento.
6. Quando uma conversa estiver **Aguardando atendente**, abra-a, responda como atendente e, se quiser,
   devolva-a para a IA ou encerre.

Teste sugerido: *"Quero marcar clínica geral dia 2 às 9h, em nome de Maria, telefone 49 99999-1111"*.
Depois confira o agendamento na aba **Agendamentos**, com origem "Secretária virtual".

---

## 5. Testes automatizados

Os testes usam um Gemini simulado, então não precisam de chave nem de internet:

```bash
pip install pytest
python -m pytest -q tests
```

---

## 6. Problemas comuns

| Sintoma | Causa e solução |
|---|---|
| `No module named 'tzdata'` / fuso `America/Sao_Paulo` não encontrado (Windows) | Rode `pip install tzdata`. O `requirements.txt` já inclui essa dependência. |
| A secretária responde "estou com uma instabilidade" | Veja o terminal. Erro **503** = modelo do Gemini sobrecarregado (temporário, o sistema tenta de novo e usa os modelos reserva). Erro **404** = modelo não disponível para sua conta; troque `GEMINI_MODEL`. |
| "O atendimento automático ainda não foi configurado" | `GEMINI_API_KEY` vazia ou ausente no `.env`. |
| Chat mostra "Não foi possível enviar sua mensagem" | O servidor parou. Rode `python run.py` de novo e não feche o terminal. |
| Login do painel não funciona | A senha é o valor de `ADMIN_PASSWORD` no `.env`; reinicie após alterá-lo. |
| Quero recomeçar do zero | Apague `instance\secretaria.db` e rode `python seed.py`. |
| Mensagem do SDK sobre "automatic function calling" | É apenas um aviso informativo; pode ignorar. |

---

## 7. Integração com WhatsApp e outros canais

A lógica de conversa é independente do canal. Para ligar um conector (WhatsApp, Telegram etc.), defina
`WEBHOOK_TOKEN` no `.env` e envie:

```
POST /webhooks/channel
Cabeçalho: X-Webhook-Token: <seu token>
{"slug": "clinica-vida-plena", "channel": "whatsapp", "from": "5549999999999", "name": "Maria", "text": "Oi"}
```

A resposta traz `{"reply": "..."}`, que o conector envia ao cliente. Se `reply` for nulo, a conversa está
com atendimento humano. Para testes locais com WhatsApp é preciso expor o servidor (por exemplo, com ngrok).

---

## 8. Limitações e próximos passos

Este projeto é uma demonstração. Antes de uso real, considere:
- Trocar `SECRET_KEY` e `ADMIN_PASSWORD` e publicar apenas com HTTPS (o servidor do `run.py` é de desenvolvimento).
- Adicionar proteção CSRF, vários usuários com perfis e limite de requisições no chat.
- Migrar para PostgreSQL (basta adaptar `app/db.py`).
- Respostas de atendentes no painel aparecem só no chat web; canais externos precisam de envio próprio.
- Definir política de retenção e privacidade dos dados dos clientes (LGPD).
- Ideias: lembretes de agendamento, agenda por profissional, integração com Google Calendar, envio de relatórios.
