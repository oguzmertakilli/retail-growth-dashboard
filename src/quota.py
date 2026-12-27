"""Yapay zeka kotası: dakikada ve günde kaç istek, günde kaç soru. Bütün oturumlar ve deneme scriptleri aynı sayacı kullanır.

Sayaç küçük bir dosyada durur ki panel yeniden başlayınca sıfırlanmasın. Dosyada yalnızca sayı ve istek saatleri vardır, soru yoktur.
Gün, Google'ın kotası gibi Pasifik saatiyle gece yarısı değişir.
"""
import fcntl
import json
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

FILE = Path(__file__).resolve().parents[1] / "data" / "processed" / "ai_kota.json"
WINDOW = 60  # saniye
NEED = 3     # bir soruya başlamak için boş olması gereken istek: araç seçimi, cevap ve olası bir ek


def now() -> float:
    return time.time()


def day(t: float) -> str:
    return datetime.fromtimestamp(t, ZoneInfo("America/Los_Angeles")).date().isoformat()


@contextmanager
def _state():
    """Dosyayı kilitleyip okur, çıkarken yazar: aynı anda iki soru sorulsa da sayı kaybolmaz."""
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with FILE.open("a+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        try:
            s = json.loads(f.read())
        except ValueError:
            s = {}
        t = now()
        if s.get("day") != day(t):
            s = {"day": day(t), "requests": 0, "questions": 0, "recent": s.get("recent", [])}
        s["recent"] = [x for x in s["recent"] if 0 <= t - x < WINDOW]
        yield s
        f.seek(0)
        f.truncate()
        f.write(json.dumps(s))


def used() -> dict:
    with _state() as s:
        return {"requests": s["requests"], "questions": s["questions"], "minute": len(s["recent"])}


def start(minute: int, daily: int, questions: int) -> str | None:
    """Yeni soru başlayabilir mi? Başlarsa soruyu sayar ve None döner; yoksa "minute" veya "daily"."""
    with _state() as s:
        if s["questions"] >= questions or s["requests"] + NEED > daily:
            return "daily"
        if len(s["recent"]) + NEED > minute:
            return "minute"
        s["questions"] += 1
        return None


def take(minute: int, daily: int) -> str | None:
    """Google'a giden her istekten hemen önce çağrılır (yeniden denemeler dahil). None: gönderilebilir ve sayıldı."""
    with _state() as s:
        if s["requests"] >= daily:
            return "daily"
        if len(s["recent"]) >= minute:
            return "minute"
        s["requests"] += 1
        s["recent"].append(now())
        return None
