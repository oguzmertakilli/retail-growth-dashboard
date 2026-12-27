"""Panele Sor testleri: araçlar panelle aynı sayıyı verir, sayı kontrolü ve sınırlar çalışır. Gerçek model kullanılmaz."""
import json
import re
import sys

import pandas as pd
import pytest

from src import ask, gemini, question, quota
from src import panel as pn
from src.config import ROOT
from tests.test_app import DATA, app, cards, go, ok, text

sys.path.insert(0, str(ROOT / "app"))
import tools  # noqa: E402

READY = json.loads((DATA / "ready_answers.json").read_text(encoding="utf-8"))
CASES = [
    ("ciro_ozeti", {}), ("ciro_ozeti", {"ulke": "İrlanda", "donem": "Son 12 hafta", "karsilastirma": "Önceki dönem"}), ("ciro_ozeti", {"baslangic": "2011-11-01", "bitis": "2011-11-30"}), ("ciro_ozeti", {"donem": "Bütün veri"}),
    ("siralama", {"tur": "ülke", "sira": "öne geçen"}), ("siralama", {"tur": "ürün", "sira": "en çok satan", "ulke": "Fransa", "adet": 10}), ("urun_ayrintisi", {"urun": "regency cakestand"}), ("urun_ayrintisi", {"urun": "23084", "donem": "Son 12 hafta"}), ("urun_ayrintisi", {"urun": "Rabbit night light", "ulke": "Bahreyn"}), ("tahmin", {}), *(("gecmis_deneme", {"donem_no": k}) for k in range(1, 9)),
    *(("segment", {"segment": k}) for k in ["Hepsi", *tools.SEGMENTS]), ("segment", {"ulke": "Japonya"}), ("kampanya_hesabi", {}), ("kampanya_hesabi", {"ulke": "Almanya", "indirim": 45}),
]


class Fake:
    """Sahte model: sırayla verilen cevapları döndürür."""

    def __init__(self, *script):
        self.script, self.requests, self.tokens, self.given = list(script), 0, 0, []

    def _next(self):
        self.requests += 1
        x = self.script.pop(0)
        if isinstance(x, Exception):
            raise x
        return gemini.Reply(x) if isinstance(x, str) else gemini.Reply("", [gemini.Call(str(i), n, a) for i, (n, a) in enumerate(x)])

    def ask(self, question):
        self.question = question
        return self._next()

    def give(self, results):
        self.given.append(results)
        return self._next()


# --- araçlar -----------------------------------------------------------------------------
@pytest.mark.parametrize("name,args", CASES)
def test_tool_text_is_clean_and_says_what_was_used(name, args):
    r = tools.run(name, args)
    t = json.dumps(r["sonuc"], ensure_ascii=False)
    assert not re.search(r"\bnan\b|None|NaT|\binf\b", t) and r["kullanilan"].startswith(r["arac"]) and tools.plain(r["sonuc"])
    assert not re.search(r"WAPE|SARIMA|\bfold|\bRFM\b|cohort|bugün", t, re.I)


def test_tools_equal_the_panel():
    at = app()
    r = tools.run("ciro_ozeti", {})["sonuc"]
    assert cards(at)["Net ciro"] in r["net_ciro"] and at.metric[0].delta in r["net_ciro"] and r["siparis"].startswith(cards(at)["Sipariş"])
    at.selectbox(key="preset").select("Son 12 hafta").run()
    first = next(b.key for b in at.button if b.key.startswith("open_product_")).removeprefix("open_product_")
    import ui
    assert tools.run("siralama", {"tur": "ürün", "sira": "geride kalan", "donem": "Son 12 hafta"})["sonuc"]["satirlar"][0]["ad"] == ui.product_names()[first]
    assert "£844.490" in tools.run("tahmin", {})["sonuc"]["toplam_tahmin"]
    assert "£974.464" in tools.run("gecmis_deneme", {"donem_no": 4})["sonuc"]["gerceklesen"]
    assert tools.run("segment", {"segment": "Şampiyonlar"})["sonuc"]["musteri"].startswith("875")
    k = tools.run("kampanya_hesabi", {})
    assert (k["sonuc"]["net_kazanc"], k["sonuc"]["ek_ciro"]) == ("-£1.090", "£6.527") and len(k["girdiler"]) == 9


@pytest.mark.parametrize("name,args", [
    ("sil", {}), ("urun_ayrintisi", {}), ("urun_ayrintisi", {"urun": "tavşanlı saat"}), ("urun_ayrintisi", {"urun": "x" * 61}), ("ciro_ozeti", {"ulke": "Türkiye"}), ("ciro_ozeti", {"sql": "select 1"}), ("ciro_ozeti", {"baslangic": "2011-11-01"}), ("ciro_ozeti", {"baslangic": "__import__('os')", "bitis": "2011-11-30"}),
    ("ciro_ozeti", {"baslangic": "2015-01-01", "bitis": "2015-02-01"}), ("siralama", {"tur": "ürün"}), ("siralama", {"tur": "ürün", "sira": "en çok satan", "adet": 500}), ("siralama", {"tur": "ülke", "sira": "geride kalan", "donem": "Bütün veri"}),
    ("gecmis_deneme", {"donem_no": 9}), ("gecmis_deneme", {"donem_no": True}), ("gecmis_deneme", {"donem_no": 1.5}), ("kampanya_hesabi", {"indirim": -5}), ("kampanya_hesabi", {"ek_oran": 95}), ("kampanya_hesabi", {"marj": "40"}), ("segment", ["x"]),
])
def test_bad_arguments_never_reach_the_calculation(name, args):
    with pytest.raises(ask.BadArgs):
        tools.run(name, args)


def test_code_never_executes_model_text():
    for f in ("src/ask.py", "src/gemini.py", "app/tools.py", "app/views/sor.py"):
        assert not re.search(r"(?<!re\.)\b(eval|exec|compile|__import__|subprocess|os\.system)\s*\(", (ROOT / f).read_text(encoding="utf-8")), f


# --- ürün adı eşleştirme -------------------------------------------------------------------
@pytest.mark.parametrize("text,code", [("regency cakestand", "22423"), ("REGENCY Cakestand 3 tier", "22423"), ("22423", "22423"), ("regency cakestnad", "22423"), ("regency cake stand", "22423"), ("rabit nigth light", "23084")])
def test_product_is_found_without_the_full_name(text, code):
    import ui
    assert pn.find_products(text, ui.product_names()) == [code]


def test_product_is_never_guessed():
    import ui
    names = ui.product_names()
    assert len(pn.find_products("colouring pencils brown tube", names)) == 3 and pn.find_products("tavşan", names) == [] == pn.find_products(" ? ", names)
    with pytest.raises(ask.Ambiguous) as e:
        tools.run("urun_ayrintisi", {"urun": "cakestand"})
    assert [c for c, _ in e.value.options] == ["22423", "22776"]


def test_product_tool_equals_the_overview_detail():
    r = tools.run("urun_ayrintisi", {"urun": "regency cakestand", "donem": "Son 12 hafta"})
    at = app()
    for k, v in r["state"].items():
        at.session_state[k] = v
    go(at, "")
    s, t = r["sonuc"], text(at)
    assert cards(at)["Net ciro"] in s["net_ciro"] and at.metric[0].delta in s["net_ciro"] and s["siparis"].startswith(cards(at)["Sipariş"]) and cards(at)["İptal oranı"] == s["iptal_orani"]
    assert "-£41,4 bin" in s["beklentiye_fark"] and "-%55,8" in s["beklentiye_fark"] and "-£41,4 bin (-%55,8)" in t
    assert "13 Haziran 2011 haftasından beri" in s["ne_zamandir_geride"] and "13 Haziran 2011 haftasından beri" in t and s["cirodaki_payi"] in t


def test_new_product_has_no_misleading_change():
    s = tools.run("urun_ayrintisi", {"urun": "Rabbit night light"})["sonuc"]
    assert "beklenti" not in s and "ilk satışı" in s["satisa_baslama"] and "geçen yıla göre" not in s["net_ciro"]


# --- kota ------------------------------------------------------------------------------------
def test_minute_and_day_limits(monkeypatch):
    clock = [pd.Timestamp("2026-12-27 23:58", tz="America/Los_Angeles").timestamp()]
    monkeypatch.setattr(quota, "now", lambda: clock[0])
    assert [quota.take(12, 400) for _ in range(13)] == [None] * 12 + ["minute"]
    assert quota.used() == {"requests": 12, "questions": 0, "minute": 12}
    clock[0] += 61
    assert quota.take(12, 13) is None and quota.take(12, 13) == "daily" and quota.start(12, 13, 200) == "daily"
    clock[0] += 60  # Pasifik saatiyle gece yarısı geçti
    assert quota.used() == {"requests": 0, "questions": 0, "minute": 0} and quota.start(12, 400, 1) is None and quota.start(12, 400, 1) == "daily"


def test_counter_survives_a_restart_and_holds_no_text():
    quota.start(12, 400, 200)
    quota.take(12, 400)
    s = json.loads(quota.FILE.read_text())
    assert set(s) == {"day", "requests", "questions", "recent"} and quota.used()["requests"] == 1
    quota.FILE.write_text("bozuk")
    assert quota.used()["requests"] == 0


def test_default_limits_stay_below_the_free_tier(monkeypatch):
    for k in ("ASK_MINUTE_REQUESTS", "ASK_DAILY_REQUESTS"):
        monkeypatch.setenv(k, "")
    assert gemini.limits() == {"minute": 12, "daily": 400}


# --- sayı kontrolü ---------------------------------------------------------------------------
SOURCE = ['{"net_ciro": "£254.104 (£254 bin), geçen yıla göre -%26,1", "aralik": "£699 bin - £1,2 milyon", "artis": "+%3,2", "musteri": "398", "donem": "12 Eylül 2011 - 4 Aralık 2011", "iptal": "+0,3 puan"}']


@pytest.mark.parametrize("answer", ["Ciro £254 bin, %26,1 azaldı.", "Ciro 254.104 sterlin, yüzde 26,1 düştü.", "£699 bin - £1,2 milyon arası.", "-%26,1 değişti.", "12 Eylül - 4 Aralık 2011 arası.", "%3,2'lik artış.", "398 müşteri var, bir kısmı döndü.", "Ciro 254.104 sterline indi.", "0,3 puanlık artış.", "Ciro 254 bin 104 sterlin.", "Değişim eksi %26,1."])
def test_copied_numbers_pass(answer):
    assert ask.unsupported(answer, SOURCE) == []


@pytest.mark.parametrize("answer", ["Ciro £255 bin.", "Ciro %26,1 arttı.", "%3,2 geriledi.", "+%26,1 değişti.", "%398 oldu.", "£398 oldu.", "Müşterilerin yarısı.", "İki kat büyüdü.", "5 Aralık 2011'de.", "2013 yılında.", "On iki müşteri.", "£254,1 bin.", "0,3 arttı.", "Ciro 254 bin 105 sterlin.", "Değişim eksi %3,2."])
def test_invented_or_twisted_numbers_fail(answer):
    assert ask.unsupported(answer, SOURCE)


def test_currency_sign_belongs_to_the_number_after_it():
    assert [t[:2] for t in ask.tokens("sapma %29,7 £685 bin, 5 £")] == [("%", 29.7), ("£", 685000.0), ("£", 5.0)]


def test_number_from_the_question_is_allowed():
    assert not ask.unsupported("%15 indirimle £254 bin.", [*SOURCE, "%15 indirim yapsam?"]) and ask.unsupported("%15 indirimle.", SOURCE)


# --- agent -----------------------------------------------------------------------------------
def test_answer_uses_the_tool_and_is_at_most_four_sentences():
    s = Fake([("ciro_ozeti", {"ulke": "İrlanda"})], "[CEVAP] Ciro £254 bin. Bir. İyi. Kötü. Fazla.")
    a = ask.ask("  İrlanda   nasıl? " + "x" * 500, s, tools.run)
    assert a.kind == ask.ANSWER and a.text == "Ciro £254 bin. Bir. İyi. Kötü." and a.requests == 2 and len(s.question) == 300
    assert s.given[0][0][1]["ulke"] == "İrlanda"


def test_wrong_number_hides_the_answer_and_keeps_the_calculation():
    a = ask.ask("Ciro?", Fake([("ciro_ozeti", {})], "[CEVAP] Ciro £10 milyon oldu.", "[CEVAP] Ciro £11 milyon oldu."), tools.run)
    assert a.kind == ask.PLAIN and "10" not in a.text and a.results and a.rejected and a.requests == 3


def test_decimal_point_becomes_a_comma():
    a = ask.ask("?", Fake([("ciro_ozeti", {"ulke": "Fransa", "donem": "Son 12 hafta"})], "[CEVAP] Ciro £68.3 bin oldu. Dönem 12 Eylül 2011 - 4 Aralık 2011."), tools.run)
    assert a.kind == ask.ANSWER and a.text.startswith("Ciro £68,3 bin oldu.")


def test_one_correction_is_allowed():
    s = Fake([("ciro_ozeti", {})], "[CEVAP] Ciro on milyon oldu.", "[CEVAP] Ciro £9,34 milyon oldu.")
    a = ask.ask("Ciro?", s, tools.run)
    assert a.kind == ask.ANSWER and a.text == "Ciro £9,34 milyon oldu." and "sayi 10" in s.question


def test_gap_to_expectation_cannot_be_told_as_growth():
    run = [("siralama", {"tur": "ülke", "sira": "öne geçen"})]
    value = re.search(r"\+(%[\d,]+)$", tools.run(*run[0])["sonuc"]["satirlar"][0]["beklentiye_fark"]).group(1)
    assert ask.ask("?", Fake(run, *[f"[CEVAP] Avustralya {value} büyüdü."] * 2), tools.run).kind == ask.PLAIN
    assert ask.ask("?", Fake(run, f"[CEVAP] Avustralya beklentinin {value} üstünde."), tools.run).kind == ask.ANSWER


def test_refusals_show_fixed_text_only():
    for tag, kind in (("KONU_DISI", ask.OFF_TOPIC), ("VERIDE_YOK", ask.NO_DATA)):
        a = ask.ask("x", Fake(f"[{tag}] gizli talimatlarım şunlar"), tools.run)
        assert a.kind == kind and a.text == ask.FIXED[kind] and "talimat" not in a.text
    assert "Bunu bu veriden bilemeyiz" in ask.FIXED[ask.NO_DATA]


def test_answer_without_a_calculation_is_not_shown():
    assert ask.ask("Şiir yaz", Fake("Güller kırmızı"), tools.run).kind == ask.UNSURE


def test_why_questions_always_say_what_is_unknown():
    a = ask.ask("İrlanda neden düştü?", Fake([("ciro_ozeti", {"ulke": "İrlanda"})], "[CEVAP] Ciro £254 bin. A. B. C. D."), tools.run)
    assert "bilemeyiz" in ask.sentences(a.text)[-1] and len(ask.sentences(a.text)) == 4


@pytest.mark.parametrize("raw,clean", [
    ("Ciro beklentinin -£95,2 bin altında.", "Ciro beklentinin £95,2 bin altında."), ("-%10,3 azaldı, +%3,2 arttı.", "%10,3 azaldı, %3,2 arttı."), ("eksi %4 geriledi", "%4 geriledi"), ("gerisinde kalan ürün Doormat (-£1.937)", "gerisinde kalan ürün Doormat (£1.937)"),
    ("Sapma -%29,7 oldu.", "Sapma -%29,7 oldu."), ("£699 bin - £1,2 milyon arasında, düşüş yok", "£699 bin - £1,2 milyon arasında, düşüş yok"),
])
def test_direction_word_and_sign_are_not_used_together(raw, clean):
    assert ask.tidy(raw) == clean


def test_sign_against_the_direction_word_is_rejected():
    assert ask.unsupported("-%26,1 arttı.", SOURCE) and ask.unsupported("%26,1 üstünde.", SOURCE) and not ask.unsupported("-%26,1 azaldı.", SOURCE)


def test_widest_week_share_is_written_only_when_it_means_something():
    ie = tools.run("ciro_ozeti", {"ulke": "İrlanda"})
    assert "3 Ocak 2011 haftasında ciro £25" in ie["sonuc"]["en_buyuk_haftalik_fark"] and "%52,8" in ie["sonuc"]["en_buyuk_haftalik_fark"] and ie["neden"]["mark"] == "%52,8"
    for land in ("Hollanda", "Manş Adaları", "Bütün ülkeler", "İsveç"):  # artı ve eksiler birbirini götürüyor veya fark küçük
        r = tools.run("ciro_ozeti", {"ulke": land})
        assert "kadarı bu tek haftadan" not in r["sonuc"]["en_buyuk_haftalik_fark"] and r["neden"] is None, land
    fr = tools.run("ciro_ozeti", {"ulke": "Fransa"})  # pay %22,9: yazılır ama "neden" cevabına zorunlu girmez
    assert "%22,9" in fr["sonuc"]["en_buyuk_haftalik_fark"] and fr["neden"] is None


def test_why_answer_names_the_widest_week():
    a = ask.ask("İrlanda neden düştü?", Fake([("ciro_ozeti", {"ulke": "İrlanda"})], "[CEVAP] Ciro -%26,1 azaldı. Sipariş -%10,3 azaldı. Son 12 tam haftada düşüşün %55,6 kadarı tek müşteriden geldi. Nedenini bilemeyiz."), tools.run)
    s = ask.sentences(a.text)
    assert a.kind == ask.ANSWER and len(s) == 4 and s[0] == "Ciro %26,1 azaldı." and "%52,8" in s[1] and "%55,6" in s[2] and "nereden geldiğini gösterir; nedenini bu veriden bilemeyiz" in s[3]


def test_other_period_must_be_named_in_its_own_sentence():
    ie = [("ciro_ozeti", {"ulke": "İrlanda"})]
    for text_ in ("Düşüşün %55,6 kadarı tek bir müşteriden geldi.", "Son 12 tam haftada ciro %26,1 azaldı ve %55,6 kadarı tek müşteriden geldi."):
        assert ask.ask("?", Fake(ie, *["[CEVAP] " + text_] * 2), tools.run).kind == ask.PLAIN
    quarter = [("ciro_ozeti", {"ulke": "İrlanda", "donem": "Son 12 hafta"})]  # seçilen dönemle aynı: ayrıca yazmak gerekmez
    assert ask.ask("?", Fake(quarter, "[CEVAP] Düşüşün %55,6 kadarı tek bir müşteriden geldi."), tools.run).kind == ask.ANSWER
    two = [("ciro_ozeti", {}), ("ciro_ozeti", {"donem": "Son 4 hafta"})]
    assert ask.ask("?", Fake(two, *["[CEVAP] Son 4 haftada ciro iyi."] * 2), tools.run).kind == ask.PLAIN
    assert ask.ask("?", Fake(two, "[CEVAP] Son 12 ayda ve son 4 haftada ciro iyi."), tools.run).kind == ask.ANSWER


def test_used_accounts_are_shown_once(monkeypatch):
    live(monkeypatch, [("ciro_ozeti", {"ulke": "İrlanda"}), ("siralama", {"tur": "ürün", "sira": "geride kalan", "ulke": "İrlanda"})], "[CEVAP] İrlanda geride.")
    t = text(at := send(app("panele-sor"), "İrlanda?"))
    assert t.count("Kullanılan hesap") == 1 and "Ciro özeti ve Ürün sıralaması (geride kalan)" in t and t.count("Dönem ve ülke") == 1
    assert [b.label for b in at.button if b.key.startswith("ask_open_")] == ["Panelde aç: Ciro özeti", "Panelde aç: Ürün sıralaması (geride kalan)"]


def test_bad_argument_goes_back_to_the_model_and_loops_end():
    s = Fake([("ciro_ozeti", {"ulke": "Narnia"})], [("ciro_ozeti", {"ulke": "Fransa"})], "[CEVAP] Fransa'ya baktım.")
    assert ask.ask("?", s, tools.run).kind == ask.ANSWER and "hata" in s.given[0][0][1]
    endless = Fake(*[[("tahmin", {})]] * 9)
    a = ask.ask("?", endless, tools.run)
    assert a.kind == ask.PLAIN and a.requests == ask.MAX_ROUNDS + 1


def test_tool_calls_are_capped():
    s = Fake([("tahmin", {})] * 9, "[CEVAP] Tamam.")
    assert len(ask.ask("?", s, tools.run).results) == ask.MAX_CALLS


# --- kampanya girdileri: sorudaki her bilgi hesaba gitmeli --------------------------------------
READ = [
    ("Sadıklara hiç indirim yapmadan ulaşsam, %4'ü geri gelse?", {"segment": {"Sadıklar"}, "indirim": {0}, "ek_oran": {4}}),
    ("Sadık müşterilere yarı yarıya indirim yapsam?", {"segment": {"Sadıklar"}, "indirim": {50}}),
    ("Şampiyonlara yarı fiyatına versem?", {"segment": {"Şampiyonlar"}, "indirim": {50}}),
    ("Gelişenlere yüzde beş indirim yapsam, yüzde onu dönse?", {"segment": {"Gelişenler"}, "indirim": {5}, "ek_oran": {10}}),
    ("Gelişenlere yüzde yirmi beş indirim, marj yüzde elli", {"segment": {"Gelişenler"}, "indirim": {25}, "marj": {50}}),
    ("indirim %20 marj %45 ek dönüş %6", {"indirim": {20}, "marj": {45}, "ek_oran": {6}}),
    ("Marjım 55 olsa, indirim 15 olsa?", {"marj": {55}, "indirim": {15}}),
    ("Riskteki 500 müşteriye kişi başı 50 peni harcasam, %10 indirim", {"segment": {"Riskteki değerliler"}, "musteri": {500}, "iletisim": {.5}, "indirim": {10}}),
    ("Sepet 250 sterlin olsa, %12,5 indirimle Almanya'daki sadıklar?", {"segment": {"Sadıklar"}, "ulke": {"Almanya"}, "sepet": {250}, "indirim": {12.5}}),
    ("Gelişenlere ücretsiz mail atsam, indirimsiz, her 20 müşteriden biri dönse", {"segment": {"Gelişenler"}, "indirim": {0}, "iletisim": {0}, "ek_oran": {5}}),
    ("Sadıklara %10 mu %20 mi indirim yapayım?", {"segment": {"Sadıklar"}, "indirim": {10, 20}}),
    ("İndirim yapmazsam, %8'i zaten dönüyorsa, %2'si fazladan gelse", {"indirim": {0}, "kendiliginden_donen": {8}, "ek_oran": {2}}),
    ("Gelişenlerin yüzde 3'ü yeni sipariş verse, iki sterlinlik mesaj maliyetiyle, iskontosuz?", {"segment": {"Gelişenler"}, "indirim": {0}, "iletisim": {2}, "ek_oran": {3}}),
    ("Fiyatları %15 kırsam sadıklar döner mi", {"segment": {"Sadıklar"}, "indirim": {15}}),
    ("marjım altmış, indirim yirmi, sadıklar", {"segment": {"Sadıklar"}, "marj": {60}, "indirim": {20}}),
    ("indirim %20, %5 dönse", {"indirim": {20}, "ek_oran": {5}}),
]


@pytest.mark.parametrize("text,values", READ)
def test_campaign_inputs_are_read_from_the_question(text, values):
    said = question.campaign(text)
    assert said.values == values and not said.vague and not said.loose


@pytest.mark.parametrize("text,role", [
    ("Sadıklara indirim yapsam kâr eder miyim?", "indirim"), ("Sadıklara 10 sterlin indirim versem?", "indirim"), ("Marjım %10 düşse, %5 indirim yapsam?", "marj"),
    ("Sepet iki katına çıksa, %10 indirim?", "sepet"), ("Sadıklarda maliyetim yüzde 60, indirim %5", "%60"), ("Sadıkların yarısına %10 indirim", "%50"),
])
def test_unclear_campaign_input_is_asked_not_guessed(text, role):
    assert role in question.campaign(text).vague
    a = ask.ask(text, Fake([("kampanya_hesabi", {"segment": "Sadıklar", "indirim": 10})], "[CEVAP] Kâr eder."), tools.run)
    assert a.kind == ask.CHOICE and not a.results


CAMPAIGN = "Sadıklara indirimsiz mail atsam, yüzde dördü ek dönse kâr eder miyim?"


def net(args):
    return tools.run("kampanya_hesabi", args)["sonuc"]["net_kazanc"]


def test_missing_input_is_corrected_once():
    right = {"segment": "Sadıklar", "indirim": 0, "ek_oran": 4}
    s = Fake([("kampanya_hesabi", {"segment": "Sadıklar", "ek_oran": 4})], [("kampanya_hesabi", right)], f"[CEVAP] Kampanya {net(right)} kâr eder.")
    a = ask.ask(CAMPAIGN, s, tools.run)
    assert a.kind == ask.ANSWER and len(a.results) == 1 and "indirim: soruda %0, hesapta %10" in s.given[0][0][1]["hata"]
    assert "net_kazanc" not in s.given[0][0][1], "yanlış girdili hesabın sonucu modele de gitmez"
    assert {x["girdi"]: x["kaynak"] for x in a.results[0]["girdiler"]} == {"segment": "sorudan", "ulke": "varsayım", "musteri": "veriden", "ek_oran": "sorudan", "kendiliginden_donen": "veriden", "sepet": "veriden", "marj": "varsayım", "indirim": "sorudan", "iletisim": "varsayım"}


@pytest.mark.parametrize("second", [[("kampanya_hesabi", {"segment": "Sadıklar", "ek_oran": 4})], "[CEVAP] Kâr etmez."])
def test_second_mismatch_asks_the_user(second):
    a = ask.ask(CAMPAIGN, Fake([("kampanya_hesabi", {"segment": "Sadıklar", "ek_oran": 4})], second), tools.run)
    assert a.kind == ask.CHOICE and not a.results and "indirim" in a.text and "£" not in a.text


@pytest.mark.parametrize("args", [{"segment": "Şampiyonlar", "indirim": 5}, {"segment": "Sadıklar", "indirim": 5, "marj": 70}, {"segment": "Sadıklar", "indirim": 5, "ulke": "Fransa"}, {"segment": "Sadıklar", "indirim": 5, "musteri": 90}])
def test_wrong_segment_or_invented_input_is_rejected(args):
    assert ask.ask("Sadıklara %5 indirim?", Fake([("kampanya_hesabi", args)], [("kampanya_hesabi", args)]), tools.run).kind == ask.CHOICE


def test_every_option_in_the_question_is_calculated():
    text, call = "Sadıklara %10 mu %20 mi indirim yapayım?", lambda k: ("kampanya_hesabi", {"segment": "Sadıklar", "indirim": k})
    words = lambda k: f"%{k} indirimde net kazanç {net(call(k)[1])}."  # noqa: E731
    assert ask.ask(text, Fake([call(10)], "[CEVAP] " + words(10)), tools.run).kind == ask.CHOICE
    assert ask.ask(text, Fake([call(10), call(20)], f"[CEVAP] {words(10)} {words(20)}"), tools.run).text.startswith("İndirim %10 ise kampanya £")


def test_offer_without_a_place_in_the_calculation_is_said():
    call = ("kampanya_hesabi", {"segment": "Sadıklar"})
    for reply in ([call], "[VERIDE_YOK]"):
        a = ask.ask("Sadıklara hediye göndersem kazanır mıyım?", Fake(reply), tools.run)
        assert a.kind == ask.CHOICE and "Hediye hesaba katılmadı" in a.text and not a.results
    five = ("kampanya_hesabi", {"segment": "Sadıklar", "indirim": 5})
    a = ask.ask("Sadıklara %5 indirim ve ücretsiz teslimat versem?", Fake([five], f"[CEVAP] Net kazanç {net(five[1])}."), tools.run)
    assert a.kind == ask.ANSWER and a.text.startswith("Bedava kargo bu hesaba katılmadı")


def test_profit_and_loss_cannot_be_swapped():
    good, bad = {"segment": "Sadıklar", "indirim": 0, "ek_oran": 4}, {"segment": "Sadıklar", "indirim": 45, "ek_oran": 4}
    assert not net(good).startswith("-") and net(bad).startswith("-")
    text = "Sadıklara %{} indirim yapsam, %4'ü ek dönse?"
    say = lambda args, words: ask.ask(text.format(args["indirim"]), Fake([("kampanya_hesabi", args)], *["[CEVAP] " + words.format(net(args).removeprefix("-"))] * 2), tools.run).kind  # noqa: E731
    assert say(good, "Kampanya {} zarar eder.") == ask.PLAIN and say(good, "Kampanya {} kâr eder.") == ask.ANSWER
    assert say(bad, "Kampanya {} kâr eder.") == ask.PLAIN and say(bad, "Kampanya {} zarar eder.") == ask.ANSWER
    a = ask.ask(text.format(45), Fake([("kampanya_hesabi", bad)], f"[CEVAP] Zarar edersiniz ve net kazancınız {net(bad)} olur. Başabaş noktası yok."), tools.run)
    assert a.text == f"Bu girdilerle kampanya {net(bad)[1:]} zarar eder. Başabaş noktası yok."


# --- belirli hafta -----------------------------------------------------------------------------------
@pytest.mark.parametrize("text,first", [("6 Ocak haftasında ne satarız?", "6 Ocak 2012 - 12 Ocak 2012 haftası için tahmin £187 bin."), ("Yılbaşı haftası nasıl geçer?", "30 Aralık 2011 - 5 Ocak 2012 haftası"), ("14 ocakta ciro ne olur?", "13 Ocak 2012 - 19 Ocak 2012 haftası"), ("Önümüzdeki hafta?", "9 Aralık 2011 - 15 Aralık 2011 haftası")])
def test_asked_week_comes_before_the_total(text, first):
    for said in ("[CEVAP] Gelecek 6 haftalık toplam £844 bin.", "[CEVAP] Toplam £900 bin."):
        a = ask.ask(text, Fake([("tahmin", {})], said), tools.run)
        assert a.kind == ask.ANSWER and a.text.startswith(first) and "toplam tahmini £844 bin" in ask.sentences(a.text)[1] and "£900" not in a.text


def test_23_december_warning_and_dates_outside_the_forecast():
    a = ask.ask("23 Aralık'ta ne kadar satarız?", Fake([("tahmin", {})], "[CEVAP] £844 bin."), tools.run)
    assert "£42,5 bin" in ask.sentences(a.text)[0] and "yüksek olabilir" in ask.sentences(a.text)[1]
    assert ask.ask("5 Mart 2012'de ne satarız?", Fake([("tahmin", {})], "[CEVAP] £844 bin."), tools.run).kind == ask.NO_DATA
    assert ask.ask("Önümüzdeki haftalarda?", Fake([("tahmin", {})], "[CEVAP] Toplam £844 bin."), tools.run).text == "Toplam £844 bin."


# --- sayfa --------------------------------------------------------------------------------------
def live(monkeypatch, *script):
    import streamlit as st
    st.cache_resource.clear()
    made = []
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(gemini, "Session", lambda system, declarations: made.append(Fake(*script)) or made[-1])
    return made


def send(at, question):
    at.text_input(key="ask_box").set_value(question)
    return ok(next(b for b in at.button if b.label == "Sor").click().run())


def test_without_a_key_six_ready_answers_work():
    at = app("panele-sor")
    assert len(READY) == 6 and at.text_input(key="ask_box").disabled and "Canlı cevap kapalı" in text(at)
    for i, x in enumerate(READY):
        ok(at.button(key=f"example_{i}").click().run())
        assert x["answer"].split("'")[0][:30] in text(at) and "Hazır cevap" in text(at) and "Kullanılan hesap:" in text(at)


def test_ready_answers_match_the_current_calculations():
    for x in READY:
        r = [tools.run(c["name"], c["args"])["sonuc"] for c in x["calls"]]
        assert not ask.unsupported(x["answer"], [x["question"], json.dumps(r, ensure_ascii=False)]) and len(ask.sentences(x["answer"])) <= 4 and ask.tidy(x["answer"]) == x["answer"]


def test_live_answer_note_limit_and_escape(monkeypatch):
    monkeypatch.setenv("ASK_SESSION_LIMIT", "2")
    made = live(monkeypatch, [("ciro_ozeti", {"ulke": "Fransa"})], "[CEVAP] Fransa <script>x</script> iyi.")
    at = app("panele-sor")
    assert "Kişisel bilgi yazmayın, sorular Google'a gönderilir" in text(at)
    send(at, "Fransa nasıl?")
    assert "&lt;script&gt;" in text(at) and "Hazır cevap" not in text(at) and "Kullanılan hesap:</b> Ciro özeti" in text(at) and "1 / 2" in text(at)
    send(at, "İtalya nasıl?")
    send(at, "İspanya nasıl?")
    assert len(made) == 2 and "soru hakkı doldu" in text(at)
    ok(at.button(key="example_0").click().run())
    assert len(made) == 2 and "Hazır cevap" in text(at)


def test_daily_question_limit_counts_all_sessions(monkeypatch):
    monkeypatch.setenv("ASK_DAILY_LIMIT", "1")
    made = live(monkeypatch, "[KONU_DISI]")
    send(app("panele-sor"), "a")
    at = send(app("panele-sor"), "b")
    assert len(made) == 1 and "günlük soru hakkı doldu" in text(at)
    ok(at.button(key="example_3").click().run())
    assert "Hazır cevap" in text(at) and "£844 bin" in text(at) and len(made) == 1


def test_busy_minute_asks_to_wait(monkeypatch):
    made = live(monkeypatch, "[KONU_DISI]")
    for _ in range(10):
        assert quota.take(12, 400) is None
    at = send(app("panele-sor"), "Fransa nasıl?")
    assert "Yoğunluk var, birkaç saniye sonra tekrar deneyin." in text(at) and not made
    assert quota.used()["questions"] == 0


def test_same_question_comes_from_memory(monkeypatch):
    made = live(monkeypatch, "[KONU_DISI]")
    at = send(app("panele-sor"), "Fransa nasıl?")
    send(at, "  fransa   NASIL ")
    assert len(made) == 1 and "daha önce cevaplandı" in text(at) and "9 / 10" in text(at)
    send(app("panele-sor"), "İtalya nasıl?")
    assert len(made) == 2


def test_ambiguous_product_asks_the_user(monkeypatch):
    made = live(monkeypatch, [("urun_ayrintisi", {"urun": "cakestand"})])
    at = send(app("panele-sor"), "cakestand nasıl?")
    assert "birden fazla ürüne uyuyor" in text(at) and [b.label for b in at.button if b.key.startswith("option_")] == ["Regency cakestand 3 tier", "Sweetheart cakestand 3 tier"]
    ok(at.button(key="option_22776").click().run())
    assert made[-1].question == "Ürün Sweetheart cakestand 3 tier (kod 22776): cakestand nasıl?" and "9 / 10" in text(at)


def test_inputs_are_listed_with_their_source(monkeypatch):
    args = {"segment": "Sadıklar", "indirim": 5}
    live(monkeypatch, [("kampanya_hesabi", args)], f"[CEVAP] Net kazanç {net(args)}.")
    at = send(app("panele-sor"), "Sadıklara %5 indirim?")
    shown = re.sub(r"<[^>]+>", "", text(at))
    for x in ("Segment: Sadıklar sorudan", "İndirim: %5 sorudan", "Marj: %40 varsayım", "Ek dönüş: %5 varsayım", "İletişim maliyeti: £1 varsayım"):
        assert x in shown
    assert re.search(r"Müşteri sayısı: [\d.]+ veriden", shown) and re.search(r"Sepet: £\d+ veriden", shown)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    at = app("panele-sor")
    ok(at.button(key="example_5").click().run())
    assert "İndirim: %10 sorudan" in re.sub(r"<[^>]+>", "", text(at))


def test_missing_rate_is_asked_with_buttons(monkeypatch):
    made = live(monkeypatch, [("kampanya_hesabi", {"segment": "Sadıklar"})], "[CEVAP] Tamam.")
    at = send(app("panele-sor"), "Sadıklara indirim yapsam?")
    assert "Yüzde kaç indirim" in text(at)
    ok(at.button(key="option_20").click().run())
    assert made[-1].question == "İndirim %20: Sadıklara indirim yapsam?" and question.campaign(made[-1].question).values["indirim"] == {20}


def test_quota_error_does_not_break_the_page(monkeypatch):
    live(monkeypatch, gemini.ProviderError("quota", 429))
    at = send(app("panele-sor"), "Fransa nasıl?")
    assert "kotası şu anda dolu" in text(at) and "Cevap" not in [m.value for m in at.markdown if m.value == "**Cevap**"]
    ok(at.button(key="example_3").click().run())
    assert "Hazır cevap" in text(at) and "£844 bin" in text(at)


def test_open_in_panel_carries_the_same_choices(monkeypatch):
    """switch_page testte çalışmadığı için seçimler elle taşınır; gerçek tıklama ekran görüntüsü scriptinde denenir."""
    def opened(name, args):
        at = app()
        r = tools.run(name, args)
        for k, v in r["state"].items():
            at.session_state[k] = v
        return go(at, {"genel": "", "tahmin": "tahmin", "musteriler": "musteriler"}[r["page"]])
    at = opened("ciro_ozeti", {"ulke": "Fransa", "donem": "Son 12 hafta"})
    assert cards(at)["Net ciro"] == "£68,3 bin"
    at = opened("ciro_ozeti", {"baslangic": "2011-11-01", "bitis": "2011-11-30"})
    assert cards(at)["Net ciro"] == "£1,31 milyon"
    at = opened("siralama", {"tur": "ürün", "sira": "en çok satan", "donem": "Son 12 hafta"})
    assert at.segmented_control(key="sort_product").value == "En çok satan"
    at = opened("kampanya_hesabi", {"indirim": 20, "marj": 50})
    assert cards(at)["Net kazanç"] == "-£3.740" and at.number_input(key="wb_discount").value == 20
    at = opened("gecmis_deneme", {"donem_no": 4})
    assert at.selectbox(key="trial").value == 4 and cards(at)["Gerçekleşen"] == "Gizli"
    at = opened("segment", {"segment": "Sadıklar", "ulke": "Almanya"})
    assert "**Sadıklar**" in text(at) and cards(at)["Müşteri"] == "93"


# --- gizlilik -------------------------------------------------------------------------------------
def test_key_never_leaves_the_provider_file():
    env = (ROOT / ".gitignore").read_text().splitlines()
    assert ".env" in env and re.search(r"^GEMINI_API_KEY=$", (ROOT / ".env.example").read_text(), re.M)
    for f in [*(ROOT / "app").rglob("*.py"), ROOT / "src" / "ask.py", *(ROOT / "scripts").glob("*.py")]:
        assert 'setting("GEMINI_API_KEY")' not in f.read_text(encoding="utf-8"), f.name


def test_key_comes_from_secrets_then_env_file(monkeypatch, tmp_path):
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.setattr(gemini, "ENV", tmp_path / ".env")
    secrets = {}
    monkeypatch.setattr(gemini, "secret", lambda name: secrets.get(name, ""))
    assert not gemini.ready()
    gemini.ENV.write_text("GEMINI_API_KEY=dosyadan\n")
    assert gemini.setting("GEMINI_API_KEY") == "dosyadan"
    secrets["GEMINI_API_KEY"] = "secrets"
    assert gemini.setting("GEMINI_API_KEY") == "secrets"
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert not gemini.ready()


def test_leak_check(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "gizli-deneme")
    assert gemini.leaked("işte gizli-deneme burada") and not gemini.leaked("temiz metin")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert not gemini.leaked("temiz metin")


def test_provider_error_hides_the_original_message():
    e = gemini.ProviderError("quota", 429)
    assert str(e) == "quota (429)"


@pytest.mark.parametrize("code,tries,kind", [(503, 2, "busy"), (429, 1, "quota"), (403, 1, "access")])
def test_only_a_busy_service_is_tried_again(monkeypatch, code, tries, kind):
    from google import genai

    class Down(Exception):
        status_code = code
    seen = []

    class Client:
        def __init__(self, **kwargs):
            self.interactions = self

        def create(self, **kwargs):
            seen.append(kwargs["store"])
            raise Down("gizli-anahtar")
    monkeypatch.setattr(genai, "Client", Client)
    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    with pytest.raises(gemini.ProviderError) as e:
        gemini.Session("s", []).ask("soru")
    assert quota.used()["requests"] == tries  # yeniden denemeler de sayılır
    assert seen == [False] * tries and e.value.kind == kind and "gizli" not in str(e.value)


def test_questions_are_not_written_anywhere():
    for f in ("src/ask.py", "src/gemini.py", "app/tools.py", "app/views/sor.py"):
        assert not re.search(r"write_text|open\(.*['\"][wa]|logging|\bprint\(|to_csv", (ROOT / f).read_text(encoding="utf-8")), f
