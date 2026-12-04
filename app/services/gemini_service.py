"""Integração com a API do Google Gemini (SDK `google-genai`)."""
import logging
import time
from flask import current_app

log = logging.getLogger(__name__)

DEADLINE = 30            # segundos no máximo para tentar todos os modelos (3 modelos x 10s)
CALL_TIMEOUT_MS = 12000    # teto de cada chamada
MIN_CALL_S = 10          # piso de cada chamada: o Google recusa (400) prazo menor que 10s
COOLDOWN = 60            # segundos sem usar um modelo que falhou

_client = None
_client_key = None
_dead = set()       # modelos com 404 (não existem na conta)
_no_think = set()   # modelos que não aceitam thinking_budget=0
_cool = {}          # modelo -> até quando fica de castigo
_best = None        # último modelo que respondeu


class GeminiUnavailable(Exception):
    """Chave de API ausente ou SDK não instalado."""


def _get_client(api_key, genai, types):
    global _client, _client_key
    if _client is None or _client_key != api_key:
        _client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=CALL_TIMEOUT_MS))
        _client_key = api_key
    return _client


def _call_timeout_ms(start, models_left):
    """Divide o tempo que sobra entre os modelos que ainda faltam tentar.

    Um modelo travado (504 do Google depois de ~11s) não pode gastar o DEADLINE inteiro:
    com 3 modelos e 30s, cada um tem 10s, e o último reserva ainda chega a ser tentado.
    """
    remaining = DEADLINE - (time.perf_counter() - start)
    share = remaining / max(models_left, 1)
    return int(max(MIN_CALL_S, min(CALL_TIMEOUT_MS / 1000, share)) * 1000)


def _make_config(types, system_prompt, tools, fast, timeout_ms=CALL_TIMEOUT_MS):
    kwargs = dict(
        http_options=types.HttpOptions(timeout=timeout_ms),
        system_instruction=system_prompt,
        tools=tools,
        temperature=0.4,
        max_output_tokens=800,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(maximum_remote_calls=4),
    )
    if fast:   # desliga o "raciocínio" do modelo
        kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
    return types.GenerateContentConfig(**kwargs)


def _ordered_models(primary, fallbacks):
    models = [m for m in dict.fromkeys([primary] + fallbacks) if m not in _dead]
    if _best in models:                      # o que funcionou por último vai primeiro
        models.remove(_best)
        models.insert(0, _best)
    now = time.time()
    livres = [m for m in models if _cool.get(m, 0) <= now]
    castigo = [m for m in models if _cool.get(m, 0) > now]
    return livres + castigo                  # os de castigo só entram se não houver outra opção


def generate_reply(system_prompt: str, history: list[tuple[str, str]], tools: list) -> str:
    global _best
    api_key = current_app.config["GEMINI_API_KEY"]
    if not api_key:
        raise GeminiUnavailable("GEMINI_API_KEY não configurada")
    try:
        from google import genai
        from google.genai import types, errors
    except ImportError as exc:  # pragma: no cover
        raise GeminiUnavailable("Pacote google-genai não instalado") from exc

    client = _get_client(api_key, genai, types)
    contents = [types.Content(role=role, parts=[types.Part(text=text)]) for role, text in history]

    primary = current_app.config["GEMINI_MODEL"]
    fallbacks = [m.strip() for m in current_app.config.get("GEMINI_FALLBACK_MODELS", "").split(",") if m.strip()]

    start = time.perf_counter()
    last_exc = None
    models = _ordered_models(primary, fallbacks)
    for i, model in enumerate(models):
        models_left = len(models) - i
        # estourou o prazo: pula os do meio, mas o último ainda tem a vez dele
        if time.perf_counter() - start > DEADLINE and models_left > 1:
            continue
        for fast in ((True, False) if model not in _no_think else (False,)):
            t0 = time.perf_counter()
            timeout_ms = _call_timeout_ms(start, models_left)
            try:
                response = client.models.generate_content(
                    model=model, contents=contents,
                    config=_make_config(types, system_prompt, tools, fast, timeout_ms))
                _best = model
                _cool.pop(model, None)
                log.warning("Gemini OK: modelo=%s tempo=%.1fs", model, time.perf_counter() - t0)
                return (response.text or "").strip()
            except errors.APIError as exc:
                last_exc = exc
                log.warning("Gemini ERRO %s: modelo=%s tempo=%.1fs msg=%s",
                            exc.code, model, time.perf_counter() - t0, str(exc)[:200])
                if exc.code == 404:
                    _dead.add(model)
                    break
                # alguns modelos (ex.: 3.5-flash-lite) recusam thinking_budget=0 com um 400 genérico, sem citar "think"
                # (o 400 de "deadline too short" não tem nada a ver com thinking)
                if exc.code == 400 and fast and "deadline" not in str(exc).lower():
                    _no_think.add(model)
                    continue                 # tenta o mesmo modelo sem thinking_budget
                if exc.code in (429, 500, 503, 504):
                    _cool[model] = time.time() + COOLDOWN   # sobrecarregado: fica 60 segundos de lado e o sistema passa direto para o próximo modelo.
                break
            except Exception as exc:         # timeout, rede etc.
                last_exc = exc
                log.warning("Gemini FALHA: modelo=%s tempo=%.1fs erro=%r", model, time.perf_counter() - t0, exc)
                _cool[model] = time.time() + COOLDOWN
                break

    raise RuntimeError("Nenhum modelo do Gemini respondeu") from last_exc
