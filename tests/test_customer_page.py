"""Müşteriler sayfası: raporla mutabakat, kampanya formülü, tahminden önce gizlilik."""
import re

import pandas as pd
import pytest
from google.protobuf.text_format import MessageToString

from src import customers as cu, panel as pn
from src.config import ROOT
from tests.test_app import DATA, TERMS, app, cards, go, ok, run, text
from tests.test_customers import rows

BACK, REPEAT = "Geri kazanırsam ne olur?", "Geri geliyorlar mı?"
REPORT = (ROOT / "tests" / "expected" / "musteri_raporu.md").read_text(encoding="utf-8")
TAG = "Ek oran, marj, indirim ve iletişim maliyeti: senin varsayımın"


def table(title: str) -> dict[str, list[str]]:
    part = next(x for x in REPORT.split(title)[1].split("\n\n") if x.startswith("|"))
    return {r[0]: r[1:] for r in ([c.strip(" *") for c in x.strip("|").split("|")] for x in part.splitlines()[2:])}


def view(name: str):
    return ok(run("musteriler").segmented_control(key="customer_view").set_value(name).run())


def facts(at) -> list[tuple]:
    return re.findall(r"<span>(.*?)</span><b>(.*?)</b>", next(m.value for m in at.markdown if m.value.startswith('<div class="f">')))


# --- kampanya formülü: bütün beklenen değerler elle hesaplandı ----------------------------------
def test_campaign_that_wins():
    # 1000 kişi, %10 ek, %5 kendiliğinden, £200 sepet, %50 marj, %10 indirim, £1
    # kâr 100 x 200 x 0,40 = 8000; indirim 50 x 200 x 0,10 = 1000; iletişim 1000; başabaş (0,05 x 20 + 1) / 80 = %2,5
    r = pn.campaign(1000, .10, .05, 200, .50, .10, 1)
    assert (r["extra_revenue"], r["gain"], r["given"], r["contact"], r["net"]) == tuple(pytest.approx(v) for v in (20000, 8000, 1000, 1000, 6000))
    assert r["break_even"] == pytest.approx(.025)


def test_campaign_that_loses_because_of_natural_returns():
    # 100 kişi, %5 ek, %40 kendiliğinden, £100, %30 marj, %10 indirim, £0,50: 100 - 400 - 50 = -350; başabaş (4 + 0,5) / 20 = %22,5
    r = pn.campaign(100, .05, .40, 100, .30, .10, .5)
    assert r["net"] == pytest.approx(-350) and r["break_even"] == pytest.approx(.225)
    assert pn.campaign(100, .05, 0, 100, .30, .10, .5)["net"] == pytest.approx(50)  # kendiliğinden dönenler unutulsaydı kâr görünürdü


@pytest.mark.parametrize("margin, net", [(.20, -200 - 100), (.10, -100 - 200 - 100)])
def test_no_break_even_when_discount_reaches_the_margin(margin, net):
    # 100 kişi, %10 ek, %10 kendiliğinden, £100, %20 indirim, £1: 10 x 100 x (marj - 0,20) - 10 x 100 x 0,20 - 100
    r = pn.campaign(100, .10, .10, 100, margin, .20, 1)
    assert r["break_even"] is None and r["net"] == pytest.approx(net)


def test_net_is_zero_at_the_break_even_rate():
    need = pn.campaign(398, .05, .203, 328, .4, .1, 1)["break_even"]
    assert pn.campaign(398, need, .203, 328, .4, .1, 1)["net"] == pytest.approx(0, abs=1e-6)


# --- kendiliğinden dönenler ---------------------------------------------------------------
def test_natural_return_counts_only_the_next_sixty_days():
    r = rows(("A", "1", "2010-12-09", 10, "sale"), ("A", "2", "2010-12-10", 10, "sale"), ("A", "3", "2011-01-05", 10, "sale"),  # iki siparişi var, bir kez sayılır
             ("B", "4", "2010-12-09", 10, "sale"), ("C", "5", "2011-02-07", 10, "sale"), ("D", "6", "2011-02-08", 10, "sale"),  # 60. gün içeride, 61. gün dışarıda
             ("E", "7", "2011-01-10", -10, "cancel"), ("F", "8", "2011-01-10", 10, "sale"), ("Z", "9", "2011-12-09", 30, "sale"))  # iade sayılmaz; F geçen yıl yoktu
    first = pd.DataFrame({"segment": cu.AT_RISK}, index=list("ABCDE"))
    second = pd.DataFrame({"segment": cu.GROWING}, index=list("ACDFZ"))
    out = cu.natural_return(r, first, second, pd.Timestamp("2010-12-09")).loc
    assert (out[cu.AT_RISK, "customers"], out[cu.AT_RISK, "returned"], out[cu.AT_RISK, "rate"]) == (5, 2, .4)
    assert out[cu.GROWING, "mean_basket"] == pytest.approx((10 + 10 + 10 + 10 + 10 + 30) / 6)
    with pytest.raises(ValueError):
        cu.natural_return(r, first, second, pd.Timestamp("2011-12-01"))


# --- raporla mutabakat ------------------------------------------------------------------------
def test_segment_numbers_equal_the_report():
    now, change, moves, nat = table("### 2. yıl ("), table("### 2. yılda değişim"), table("## 4. Geçişler"), table("### Kampanya olmadan")
    names = re.search(r"## 4\. Geçişler.*?\n\n\|(.*?)\n", REPORT, re.S).group(1).split("|")
    names = [x.strip() for x in names][1:9]
    at = run("musteriler")
    assert cards(at)["Müşteri"] == now["Toplam"][0] and cards(at)["Şampiyon ciro payı"] == now[cu.CHAMPION][3] and cards(at)["Riskteki değerliler"] == now[cu.AT_RISK][0]
    for i, k in enumerate(cu.SEGMENTS):
        ok(at.button(key=f"open_segment_{i}").click().run())
        f = dict(facts(at))
        assert (f["Müşteri"].split(" ")[0], f["Net ciro"].split(" ")[0], f["Ortanca sepet"]) == (now[k][0], now[k][2], now[k][4]), k
        assert f["Müşteri"].split("(")[1].strip("+)") == change[k][1], k
        assert f["Net ciro"].split("(")[1].strip("+)") == (change[k][3] if change[k][3] != "-" else "hesaplanmaz"), k
        assert f["Geçen yıl"].startswith(change[k][0].split(" → ")[0] + " müşteri"), k
        t = text(at)
        for to, count in zip(names, moves[k]):
            shown = {"2. yılda yok": "Hiç hareketi yok", k: k + " (aynı)"}.get(to, to)
            assert (f"<b>{shown}</b></span><span>{count}</span>" in t) == (count != "0"), (k, to)
        assert f"Geçen yılki {moves[k][8]} müşterinin {moves[k][i]} tanesi aynı segmentte. Kaybedilen: {moves[k][9]}." in t
    csv = pd.read_csv(DATA / "natural_return.csv", dtype=str).set_index("segment")
    assert {k: [x.customers.replace("1271", "1.271"), x.returned] for k, x in csv.iterrows()} == {k: v[:2] for k, v in nat.items()}


def test_repeat_sentence_matches_the_report():
    assert "%70,0 kadarı 365 gün içinde yeniden sipariş verdi" in REPORT and "| Ocak - Kasım 2010 | %20,1 |" in REPORT
    assert "Yeni gelen 10 müşteriden 2 tanesi ertesi ay, 7 tanesi bir yıl içinde" in text(view(REPEAT))


# --- hesaplayıcı --------------------------------------------------------------------------------
def test_result_is_hidden_until_asked_and_the_tag_stays():
    at = view(BACK)
    everything = lambda: "\n".join(MessageToString(e.proto, as_utf8=True) for e in at._tree if hasattr(getattr(e, "proto", None), "DESCRIPTOR")) + text(at)  # noqa: E731
    assert set(cards(at).values()) == {"Gizli"} and TAG in text(at) and not at.get("plotly_chart")
    assert "£1.090" not in everything() and "£6.527" not in everything() and "zarar ettirir." not in everything()
    ok(at.segmented_control(key="wb_guess").set_value("Kazandırır").run())
    assert set(cards(at).values()) == {"Gizli"}
    ok(at.button(key="show_result").click().run())
    # 398 x 0,05 x 328 = 6527,2; kâr 1958,16; indirim 398 x 0,203 x 32,8 = 2650,04; iletişim 398; başabaş (6,6584 + 1) / 98,4 = %7,8
    assert cards(at) == {"Ek ciro": "£6.527", "Net kazanç": "-£1.090", "Başabaş için ek oran": "%7,8"}
    assert "Bu kampanya zarar ettirir" in text(at) and "tahmin tutmadı" in text(at) and TAG in text(at)
    ok(at.number_input(key="wb_extra").set_value(10.0).run())  # 3916,32 - 2650,04 - 398
    assert cards(at)["Net kazanç"] == "£868" and "Bu kampanya kazandırır" in text(at) and "zarar ettirir.</b>" not in text(at) and TAG in text(at)
    ok(at.selectbox(key="wb_segment").select("Şampiyonlar").run())
    assert set(cards(at).values()) == {"Gizli"} and at.number_input(key="wb_natural").value == 56.4 and at.number_input(key="wb_customers").value == 875


def test_unreachable_and_missing_break_even_are_said_openly():
    at = view(BACK)
    at.button(key="show_result").click().run()
    ok(at.number_input(key="wb_discount").set_value(40.0).run())
    assert cards(at)["Başabaş için ek oran"] == "Yok" and "Başabaş noktası yok" in text(at) and "zarar ettirir" in text(at)
    ok(at.number_input(key="wb_discount").set_value(39.0).run())  # (0,203 x 0,39 x 328 + 1) / 3,28 = %822
    assert "Bu koşullarda başabaşa ulaşılamaz" in text(at)
    ok(at.number_input(key="wb_natural").set_value(98.0).run())
    assert at.number_input(key="wb_extra").value == 2.0  # ikisinin toplamı %100'ü aşamaz
    ok(at.button(key="reset_campaign").click().run())
    assert at.number_input(key="wb_natural").value == 20.3 and at.number_input(key="wb_extra").value == 5.0


def test_inputs_survive_changing_view_and_page():
    at = app("musteriler")
    ok(at.segmented_control(key="customer_view").set_value(BACK).run())
    ok(at.number_input(key="wb_margin").set_value(55.0).run())
    ok(at.segmented_control(key="customer_view").set_value(REPEAT).run())
    ok(at.segmented_control(key="customer_view").set_value(BACK).run())
    assert at.number_input(key="wb_margin").value == 55.0
    go(go(at, "tahmin"), "musteriler")
    ok(at.segmented_control(key="customer_view").set_value(BACK).run())
    assert at.number_input(key="wb_margin").value == 55.0


@pytest.mark.parametrize("name", [BACK, REPEAT])
def test_views_follow_the_language_rules(name):
    at = view(name)
    if name == BACK:
        ok(at.button(key="show_result").click().run())
    t = re.sub(r"<style>.*?</style>", "", text(at))
    assert not re.search(TERMS, t, re.I) and not re.search(r"\bbugün", t, re.I) and not re.search(r"\bnan\b|None", t.split('{"')[0])
    assert not re.search(r"(?<![\d.,£#])1[2-8]\d{3}(?![\d.,]*\d)", t.split('{"')[0])  # müşteri numarası biçimi


# --- ülke ---------------------------------------------------------------------------------------
def lands(name: str) -> pd.DataFrame:
    return pd.read_csv(DATA / f"country_{name}.csv")


def test_countries_add_up_to_all_countries():
    whole = pd.read_csv(DATA / "segments.csv").set_index(["year", "segment"])[["customers", "revenue"]]
    assert (lands("segments").groupby(["year", "segment"])[["customers", "revenue"]].sum() - whole).abs().max().max() < .01
    total = lands("totals").groupby("year")[["customers", "revenue"]].sum()
    assert total.customers.tolist() == [4243, 4284] and total.revenue.round(2).tolist() == [8092939.25, 7938446.59]
    moves = pd.read_csv(DATA / "transitions.csv").set_index(["from", "to"])[["customers", "lost"]].sort_index()
    assert lands("transitions").groupby(["from", "to"])[["customers", "lost"]].sum().equals(moves[moves.customers > 0])
    nat = pd.read_csv(DATA / "natural_return.csv").set_index("segment")[["customers", "returned"]].sort_index()
    assert lands("natural_return").groupby("segment")[["customers", "returned"]].sum().equals(nat)


def test_customer_with_two_countries_counts_once_where_they_bought_most():
    r = rows(("A", "1", "2011-01-01", 100, "sale"), ("A", "2", "2011-02-01", 60, "sale"), ("A", "3", "2011-03-01", 60, "sale"), ("B", "4", "2011-01-01", -5, "cancel"))
    r["country"] = ["X", "Y", "Y", "Z"]
    assert cu.home_country(r).to_dict() == {"A": "Y", "B": "Z"}


def test_country_changes_segments_and_campaign_defaults():
    at = run("musteriler")
    everyone = cards(at)
    ok(at.selectbox(key="country_box").select("Almanya").run())
    g = lands("segments").query("country == 'Almanya' and year == 2").set_index("segment")
    assert cards(at)["Müşteri"] == "93" == str(g.customers.sum()) and cards(at)["Riskteki değerliler"] == str(g.customers[cu.AT_RISK]) and "Az müşteri" not in text(at)
    ok(at.segmented_control(key="customer_view").set_value(BACK).run())
    nat = lands("natural_return").query("country == 'Almanya'").set_index("segment").loc[cu.AT_RISK]
    assert at.number_input(key="wb_customers").value == g.customers[cu.AT_RISK] and at.number_input(key="wb_natural").value == round(100 * nat.rate, 1)
    assert at.number_input(key="wb_basket").value == round(g.median_basket[cu.AT_RISK]) and "tek başına güvenmeyin" in text(at)
    ok(at.selectbox(key="country_box").select("Bütün ülkeler").run())
    assert at.number_input(key="wb_customers").value == 398 and at.number_input(key="wb_natural").value == 20.3
    ok(at.segmented_control(key="customer_view").set_value(REPEAT).run())
    assert "Bu harita bütün ülkeler içindir" not in text(at)
    ok(at.selectbox(key="country_box").select("Almanya").run())
    assert "Bu harita bütün ülkeler içindir; Almanya" in text(at)
    ok(at.selectbox(key="country_box").select("Bütün ülkeler").run())
    ok(at.segmented_control(key="customer_view").set_value("Kim önemli?").run())
    assert cards(at) == everyone


def test_every_country_opens_and_small_ones_warn():
    at, count = run("musteriler"), lands("totals").query("year == 2").set_index("country").customers
    for land in at.selectbox(key="country_box").options[1:]:
        for name in ("Kim önemli?", BACK):
            ok(at.segmented_control(key="customer_view").set_value(name).run())
            ok(at.selectbox(key="country_box").select(land).run())
            if name == BACK and at.button and any(b.key == "show_result" for b in at.button):
                ok(at.button(key="show_result").click().run())
            t = re.sub(r"<style>.*?</style>", "", text(at)).split('{"')[0]
            assert not re.search(r"\bnan\b|None|\binf\b", t), land
            assert ("Az müşteri, oranlar yanıltıcı olabilir" in t) == (0 < count.get(land, 0) < 30), land
            assert ("müşteri numarası bilinen sipariş yok" in t) == (land not in count), land


# --- ana neden ------------------------------------------------------------------------------------
@pytest.mark.parametrize("given, key", [
    ((398, .05, .203, 328, .4, .1, 1), "given"), ((1000, .01, 0, 100, .4, .1, 5), "contact"), ((100, .5, .01, 100, .1, .3, .1), "margin"), ((100, .1, 0, 100, .4, .1, 0), "none")])
def test_main_reason_is_the_largest_cost(given, key):
    assert pn.main_reason(pn.campaign(*given)) == key


def test_reason_sentence_follows_the_inputs():
    at = view(BACK)
    ok(at.button(key="show_result").click().run())
    assert "Zararın en büyük nedeni, zaten dönecek 81 müşteriye verilen indirim (£2.650)." in text(at)
    ok(at.number_input(key="wb_contact").set_value(20.0).run())
    assert "Zararın en büyük nedeni, 398 kişiye ulaşmanın maliyeti (£7.960)." in text(at)
    ok(at.number_input(key="wb_contact").set_value(0.0).run())
    ok(at.number_input(key="wb_extra").set_value(20.0).run())
    assert "Kazancın ana nedeni, kampanyanın geri getirdiği 80 ek müşterinin kârı (£7.833); bunu en çok azaltan, zaten dönecek 81" in text(at)
    ok(at.number_input(key="wb_natural").set_value(0.0).run())
    ok(at.number_input(key="wb_discount").set_value(50.0).run())
    assert "Zararın en büyük nedeni, indirimin marjı aşması" in text(at)
