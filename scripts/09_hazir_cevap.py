"""Panele Sor'un 6 hazır cevabını hesaplar: app/data/ready_answers.json. Yapay zeka kullanmaz.

Çalıştırma: .venv/bin/python scripts/09_hazir_cevap.py (08_panel_verisi.py'den sonra)
Cümleler elle yazıldı, sayılar panelin araçlarından gelir. Cümlenin yönü sonuçla uyuşmazsa script durur.
"""
import json
import logging
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "app")]
logging.disable(logging.WARNING)  # Streamlit, sunucu dışında çalıştığını hatırlatıyor
import tools  # noqa: E402
from src import ask  # noqa: E402


def first(text: str) -> str:
    """"£254.104 (£254 bin), ..." -> "£254 bin" """
    m = re.match(r"[+-]?£[\d.,]+ \(([^)]+)\)", text)
    return m.group(1) if m else re.split(r"[,.] |\.$", text)[0]


def change(text: str, up: bool) -> str:
    """Değişim yüzdesi, işaretsiz; yön beklenenden farklıysa durur."""
    sign, value = re.search(r"([+-])(%[\d,]+)$", text).groups()
    assert (sign == "+") == up, f"Cümlenin yönü sonuçla uyuşmuyor: {text}"
    return value


def build() -> list[dict]:
    def item(question, calls, write):
        r = [tools.run(n, a)["sonuc"] for n, a in calls]
        answer = write(*r)
        bad = ask.unsupported(answer, [question, json.dumps(r, ensure_ascii=False)]) + (["yön kelimesiyle işaret"] if ask.tidy(answer) != answer else [])
        assert not bad and len(ask.sentences(answer)) <= ask.MAX_SENTENCES, (question, bad)
        return {"question": question, "calls": [{"name": n, "args": a} for n, a in calls], "answer": answer}

    def ireland(c):
        assert "büyük ölçüde tek müşteriye bağlı" in c["tek_musteri_etkisi"]
        week = tools.run("ciro_ozeti", {"ulke": "İrlanda"})["neden"]["text"]
        share = re.search(r"%[\d,]+", c["tek_musteri_etkisi"]).group()
        return (f"İrlanda'nın cirosu geçen yıla göre {change(c['net_ciro'], False)} azalarak {first(c['net_ciro'])} oldu. {week} "
                f"Son 12 tam haftada ise düşüşün {share} kadarı tek bir müşteriden geldi. Bu, farkın nereden geldiğini gösterir; nedenini bu veriden bilemeyiz.")

    less = lambda r, i: first(r["satirlar"][i]["beklentiye_fark"]).removeprefix("-")  # noqa: E731

    def campaign(r):
        assert r["sonuc"] == "zarar"
        need = re.search(r"%[\d,]+", r["basabas"]).group()
        return (f"Örnek varsayımlarla hayır: kampanya {r['ek_ciro']} ek ciro getirir ama {r['net_kazanc'].removeprefix('-')} zarar eder. En büyük neden, {r['en_buyuk_gider']}. "
                f"Başabaş için müşterilerin {need} kadarının yalnızca kampanya sayesinde dönmesi gerekir. Ek dönüş oranı, marj ve iletişim maliyeti varsayımdır; kendi değerlerinizle deneyin.")
    return [
        item("Son 12 ayda ciro nasıl gitti?", [("ciro_ozeti", {})], lambda r:
             f"Net ciro {first(r['net_ciro'])} oldu, geçen yıla göre {change(r['net_ciro'], True)} arttı. Sipariş sayısı {change(r['siparis'], False)} azaldı, sepet ortalaması {change(r['sepet_ortalamasi'], True)} arttı. "
             "Yani artış daha çok siparişten değil, daha büyük sepetlerden geliyor."),
        item("İrlanda neden geride kaldı?", [("ciro_ozeti", {"ulke": "İrlanda"})], ireland),
        item("Hangi ürünler beklentinin en çok gerisinde?", [("siralama", {"tur": "ürün", "sira": "geride kalan"})], lambda r:
             f"Son 12 ayda beklentinin en çok gerisinde kalan ürün {r['satirlar'][0]['ad']}: {less(r, 0)} geride. Ardından {r['satirlar'][1]['ad']} ({less(r, 1)}) ve "
             f"{r['satirlar'][2]['ad']} ({less(r, 2)}) geliyor. Stok bilgisi veride yok; ürün tükenmiş de olabilir."),
        item("Önümüzdeki 6 haftada ne kadar ciro bekleyelim?", [("tahmin", {})], lambda r:
             f"9 Aralık 2011 - 19 Ocak 2012 için beklenen ciro {first(r['toplam_tahmin'])}. Gerçek sonuç kabaca 10 seferin 8'inde {r['beklenen_aralik'].split('. ')[0]} aralığına düşer. "
             f"Ciro Noel'e doğru azalıyor. Planı tek güne değil, toplama göre yapın."),
        item("En değerli müşteriler cironun ne kadarı?", [("segment", {"segment": "Şampiyonlar"})], lambda r:
             f"Şampiyonlar, müşterilerin {r['musteri_payi']} kadarı ama cironun {r['ciro_payi']} kadarını getiriyor. {r['musteri'].split(',')[0]} müşteri toplam {first(r['net_ciro'])} harcadı. {r['gecen_yilkilere_ne_oldu']}"),
        item("Riskteki müşterilere %10 indirim kazandırır mı?", [("kampanya_hesabi", {"segment": "Riskteki değerliler", "indirim": 10})], campaign),
    ]


def main() -> None:
    out = ROOT / "app" / "data" / "ready_answers.json"
    data = build()
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for x in data:
        print(f"- {x['question']}\n  {x['answer']}")
    print(f"Yazıldı: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
