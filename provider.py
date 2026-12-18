"""Cliente minimo para qualquer provedor compativel com OpenAI chat/completions.

Funciona com OpenAI, OpenRouter, Groq, Together, LM Studio, Ollama (/v1),
vLLM e qualquer endpoint que fale o mesmo protocolo.
"""

import json
import os
import urllib.error
import urllib.request


class ProviderError(RuntimeError):
    pass


def resolve_provider(source):
    """Resolve a config do provedor a partir do payload do run e/ou do ambiente.

    source: dict (payload do POST /v1/runs) ou None.
    Retorna {"base_url", "api_key", "model", "temperature"} ou None.
    """
    prov = (source or {}).get("provider") or {}
    base = prov.get("base_url") or os.environ.get("AGENT_BASE_URL")
    key = (
        prov.get("api_key")
        or os.environ.get("AGENT_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
    )
    model = prov.get("model") or os.environ.get("AGENT_MODEL")
    if base:
        base = base.rstrip("/")
    if not base and key:
        base = "https://api.openai.com/v1"
    if not model and base and "api.openai.com" in base:
        model = "gpt-4o-mini"
    if not base or not model:
        return None
    temperature = prov.get("temperature")
    if temperature is None:
        try:
            temperature = float(os.environ.get("AGENT_TEMPERATURE", "0.2"))
        except ValueError:
            temperature = 0.2
    return {
        "base_url": base.rstrip("/"),
        "api_key": key,
        "model": model,
        "temperature": temperature,
    }


def chat_completion(messages, cfg, timeout=180):
    """Uma chamada de chat/completions. Levanta ProviderError em falha."""
    url = cfg["base_url"] + "/chat/completions"
    body = json.dumps(
        {
            "model": cfg["model"],
            "messages": messages,
            "temperature": cfg.get("temperature", 0.2),
        }
    ).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if cfg.get("api_key"):
        headers["Authorization"] = "Bearer " + cfg["api_key"]
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:2000]
        raise ProviderError(f"HTTP {exc.code} em {url}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001 - rede/timeout
        raise ProviderError(f"falha chamando {url}: {exc}") from exc
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise ProviderError(f"resposta inesperada do provedor: {str(data)[:1000]}") from exc
