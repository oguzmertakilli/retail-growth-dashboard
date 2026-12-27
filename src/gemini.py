"""Gemini bağlantısı. Sağlayıcıya özel her şey bu dosyadadır; değiştirmek için aynı Session arayüzünü yazmak yeter.

Session.ask(metin) ve Session.give(sonuçlar) birer Reply döndürür: ya çağrılacak araçlar ya da metin.
Interactions API store=False ile kullanılır: konuşma Google'da oturum olarak saklanmaz, geçmişi biz taşırız.
Hata metinleri dışarı verilmez, yalnızca türü verilir; anahtar hiçbir çıktıya girmez.
"""
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from src import quota

ENV = Path(__file__).resolve().parents[1] / ".env"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
TIMEOUT = 30  # saniye


class ProviderError(Exception):
    """kind: minute ve daily (kendi sınırımız), quota (Google'ın kotası), access (anahtar veya model erişimi), busy (geçici), other."""

    def __init__(self, kind: str, code: int | None = None):
        super().__init__(f"{kind} ({code})")
        self.kind, self.code = kind, code


@dataclass
class Call:
    id: str
    name: str
    args: dict


@dataclass
class Reply:
    text: str = ""
    calls: list[Call] = field(default_factory=list)


def secret(name: str) -> str:
    """Streamlit secrets (Community Cloud'daki ayar kutusu veya .streamlit/secrets.toml). Tanımlı değilse boş."""
    import streamlit as st
    return str(st.secrets.get(name, "")).strip() if st.secrets.load_if_toml_exists() else ""


def setting(name: str, default: str = "") -> str:
    """Önce Streamlit secrets, sonra .env dosyası. Ortam değişkeni ikisinin de önündedir; boş tanımlıysa panel anahtarsız denenir."""
    if name in os.environ:
        return os.environ[name].strip() or default
    if value := secret(name):
        return value
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.strip().removeprefix("export ").partition("=")
            if sep and key.strip() == name:
                return value.strip().strip("'\"") or default
    return default


def number(name: str, default: int) -> int:
    text = setting(name)
    return int(text) if text.isdigit() else default


def limits() -> dict:
    """Google'ın ücretsiz sınırı (27 Aralık 2026, AI Studio): dakikada 15, günde 500 istek. Altında kalırız."""
    return {"minute": number("ASK_MINUTE_REQUESTS", 12), "daily": number("ASK_DAILY_REQUESTS", 400)}


def leaked(text: str) -> bool:
    """Metinde anahtar geçiyor mu? Anahtarın kendisi bu dosyanın dışına çıkmaz."""
    key = setting("GEMINI_API_KEY")
    return bool(key) and key in text


def ready() -> bool:
    return bool(setting("GEMINI_API_KEY"))


def model() -> str:
    return setting("GEMINI_MODEL", DEFAULT_MODEL)


class Session:
    """Tek bir sorunun konuşması. requests: yapılan istek sayısı."""

    def __init__(self, system: str, tools: list[dict]):
        from google import genai
        from google.genai import types
        self.client = genai.Client(api_key=setting("GEMINI_API_KEY"), http_options=types.HttpOptions(timeout=TIMEOUT * 1000, retry_options=types.HttpRetryOptions(attempts=1)))  # kendiliğinden tekrar deneme kotayı yer
        self.system, self.tools = system, [{"type": "function", **t} for t in tools]
        self.history, self.requests, self.tokens = [], 0, 0

    def ask(self, text: str) -> Reply:
        self.history.append({"type": "user_input", "content": [{"type": "text", "text": text}]})
        return self._send()

    def give(self, results: list[tuple[Call, dict]]) -> Reply:
        self.history += [{"type": "function_result", "call_id": c.id, "name": c.name, "result": json.dumps(r, ensure_ascii=False)} for c, r in results]
        return self._send()

    def _send(self, again: bool = True) -> Reply:
        if refused := quota.take(**limits()):
            raise ProviderError(refused)
        self.requests += 1
        try:
            out = self.client.interactions.create(model=model(), system_instruction=self.system, tools=self.tools, input=self.history, store=False,
                                                  generation_config={"thinking_level": "low", "max_output_tokens": 2000})
        except Exception as e:  # SDK iki ayrı hata ailesi kullanıyor; ikisinde de önemli olan HTTP kodu
            code = getattr(e, "status_code", None) or getattr(e, "code", None)
            kind = {429: "quota", 400: "access", 401: "access", 403: "access", 404: "access"}.get(code, "busy" if code and code >= 500 else "other")
            if kind == "busy" and again:  # geçici yoğunluk: bir kez daha dene; kota hatasında asla
                time.sleep(2)
                return self._send(again=False)
            raise ProviderError(kind, code) from None
        self.tokens += (out.usage.total_tokens or 0) if out.usage else 0
        steps = out.steps or []
        self.history += [s.model_dump(exclude_none=True) for s in steps]  # düşünce imzaları dahil, değiştirilmeden geri gider
        return Reply(out.output_text or "", [Call(s.id, s.name, dict(s.arguments or {})) for s in steps if s.type == "function_call"])
