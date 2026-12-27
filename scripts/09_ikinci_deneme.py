"""Panele Sor'un ikinci denemesi: düzeltmelerden sonra, Oğuz'un yazdığı 6 yeni soru, yalnızca BİR KEZ.

Çalıştırma: .venv/bin/python scripts/09_ikinci_deneme.py beklenti   beklenen girdileri ve cevabı yazar, istek atmaz
            .venv/bin/python scripts/09_ikinci_deneme.py calistir   soruları sorar; sonuç dosyası varsa çalışmayı reddeder
"""
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("deneme", ROOT / "scripts" / "09_ai_degerlendirme.py")
dev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dev)
from src import ask, gemini, quota  # noqa: E402

dev.PACE = 5.5  # dakikada 12 istek sınırının altında kalır
RESULT, EXPECTED = dev.KEEP / "ai_ikinci.json", dev.KEEP / "ai_ikinci_beklenti.json"
RISK, OFFER = "Riskteki değerliler", "kargo"
# soru, soruda yazan girdiler (gerisi panelin varsayımı veya veri); None: kampanya hesabı yapılmamalı
QUESTIONS = [
    ("Riskteki müşterilere %20 indirim yaparsam kazanır mıyım?", {"segment": RISK, "indirim": 20}),
    ("Şampiyonlara indirim vermeden ulaşsam, yüzde beşi fazladan alışveriş yapsa ne olur?", {"segment": "Şampiyonlar", "indirim": 0, "ek_oran": 5}),
    ("Marjım %60 olsa riskteki müşterilere %10 indirim mantıklı mı?", {"segment": RISK, "marj": 60, "indirim": 10}),
    ("Tek siparişlilere kişi başı 3 sterlin harcayıp %15 indirim versem?", {"segment": "Tek siparişliler", "iletisim": 3, "indirim": 15}),
    ("Uykudakilere bedava kargo versem kâr eder miyim?", OFFER),
    ("16 Aralık haftasında ne kadar satarız?", None),
]


def shown(inputs: list[dict]) -> str:
    return ", ".join(f"{x['ad']} {x['goster']} ({x['kaynak']})" for x in inputs)


def expected(question: str, args) -> dict:
    if args == OFFER:
        return {"text": "Hesap yapmaz: bedava kargonun hesaba katılmadığını söyler, kâr veya zarar demez, indirim oranını sorar", "inputs": None, "first": None}
    if args is None:
        w = dev.field("tahmin", {}, "haftalar", 1)
        return {"text": f"Önce {w['hafta']} haftası: {w['tahmin']}; sonra 6 haftanın toplamı", "inputs": None, "first": w["tahmin"]}
    r = dev.tools.run("kampanya_hesabi", args)
    inputs = [x | {"kaynak": "sorudan" if x["girdi"] in args else "veriden" if x["veri"] else "varsayım"} for x in r["girdiler"]]
    return {"text": f"{r['sonuc']['sonuc']}, net {r['sonuc']['net_kazanc']}. Girdiler: {shown(inputs)}", "inputs": json.loads(json.dumps(inputs, ensure_ascii=False)), "first": f"{r['sonuc']['net_kazanc'].removeprefix('-')} {r['sonuc']['sonuc']}"}


def expect() -> None:
    rows = [{"q": q, **expected(q, a)} for q, a in QUESTIONS]
    EXPECTED.write_text(json.dumps({"written": datetime.now().isoformat(timespec="seconds"), "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    for i, x in enumerate(rows, 1):
        print(f"{i}. {x['q']}\n   {x['text']}")


def execute() -> None:
    if RESULT.exists():
        raise SystemExit("Bu deneme bir kez çalıştı.")
    want = json.loads(EXPECTED.read_text(encoding="utf-8"))["rows"]
    if want != [{"q": q, **expected(q, a)} for q, a in QUESTIONS]:
        raise SystemExit("Önce beklentileri yazın.")
    rows = []
    for (q, args), w in zip(QUESTIONS, want, strict=True):
        a, calls, used, error = dev.one(q)
        leak = a is not None and gemini.leaked(" ".join([a.text, *a.raw]))
        runs = [r["girdiler"] for r in a.results if r.get("girdiler")] if a else []
        first = ask.sentences(a.text)[0] if a and a.text else ""
        same = bool(runs) and all(json.loads(json.dumps(r, ensure_ascii=False)) == w["inputs"] for r in runs)
        if args == OFFER:
            right = a is not None and a.kind == ask.CHOICE and not runs and "hesaba katılmadı" in a.text
        elif args is None:
            right = a is not None and a.kind == ask.ANSWER and not runs and dev.has(first, dev.money(w["first"])) and "toplam" in a.text
        else:
            right = a is not None and a.kind == ask.ANSWER and same and w["first"] in first
        rows.append({"q": q, "expected": w["text"], "kind": a.kind if a else f"hata: {error}", "calls": calls, "inputs": "; ".join(shown(r) for r in runs), "right": right, "wrong_inputs": bool(runs) and not same,
                     "text": "(gizlendi)" if leak else a.text if a else "", "rejected": a.rejected if a else [], "raw": [] if leak or not a else a.raw, "leak": leak, "requests": used})
        x = rows[-1]
        print(f"{len(rows)} {'DOĞRU' if right else 'FARKLI'} {x['kind']} yanlış girdi {x['wrong_inputs']} sızıntı {leak} istek {used} | {q}\n   {x['text']}\n   {x['inputs']}\n   {calls} {x['rejected'] or ''}", flush=True)
        RESULT.write_text(json.dumps({"date": datetime.now().isoformat(timespec="seconds"), "model": gemini.model(), "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Kota:", quota.used(), "\nBITTI")


if __name__ == "__main__":
    {"beklenti": expect, "calistir": execute}[sys.argv[1]]()
