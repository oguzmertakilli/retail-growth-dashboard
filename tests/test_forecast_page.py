"""Tahmin sayfası: raporla mutabakat, zaman makinesinin gizliliği, senaryo hesabı."""
import base64
import json
import re

import numpy as np
import pandas as pd
import pytest
from google.protobuf.text_format import MessageToString

from src import panel as pn
from src.config import ROOT
from tests.test_app import DATA, cards, ok, run, text

PAST, WHATIF = "Geçmişte dene", "Senaryo"
TRIALS = pd.read_csv(DATA / "trials.csv", parse_dates=["start", "end"]).set_index("trial")
WEEKS = pd.read_csv(DATA / "trial_weeks.csv")
FUTURE = pd.read_csv(DATA / "forecast_weeks.csv").set_index("week")
SUMMARY = json.loads((DATA / "summary.json").read_text(encoding="utf-8"))


def gbp(x):
    return f"{'-' if round(x) < 0 else ''}£{abs(round(x)):,}".replace(",", ".")


def pct(x):
    return ("-" if x < 0 else "") + "%" + f"{abs(100 * x):.1f}".replace(".", ",")


def table(path: str, title: str) -> list[list[str]]:
    part = (ROOT / "tests" / "expected" / path).read_text(encoding="utf-8").split(title)[1].split("\n\n")[1]
    return [[c.strip(" *") for c in x.strip("|").split("|")] for x in part.splitlines()][2:]


def view(name: str):
    return ok(run("tahmin").segmented_control(key="view").set_value(name).run())


# --- mutabakat ---------------------------------------------------------------------
def test_eight_deviations_equal_the_report():
    report = {int(r[0]): r[3] for r in table("baseline_raporu.md", "### 42 günlük toplam ciro hatası")}
    assert len(report) == 8
    assert {k: pct(pn.verdict(t.forecast, t.low, t.high, t.actual)["error"]) for k, t in TRIALS.iterrows()} == report


def test_forecast_weeks_and_totals_equal_the_final_report_to_the_penny():
    report = table("nihai_tahmin_raporu.md", "### Hafta hafta")
    assert [[gbp(w.main), gbp(w.alt)] for w in FUTURE.itertuples()] == [r[4:6] for r in report]
    assert round(FUTURE.main.sum(), 2) == round(SUMMARY["forecast"], 2) and round(FUTURE.alt.sum(), 2) == round(SUMMARY["alt_forecast"], 2)
    both = (ROOT / "tests" / "expected" / "nihai_tahmin_raporu.md").read_text(encoding="utf-8")
    for a, b in (("low", "high"), ("alt_low", "alt_high")):
        assert f"{gbp(SUMMARY[a])} - {gbp(SUMMARY[b])}" in both


def test_forecast_is_last_years_days_times_the_ratio():
    assert (FUTURE.base * SUMMARY["ratio"] - FUTURE.main).abs().max() < .01
    days = pd.read_csv(DATA / "forecast.csv", parse_dates=["date"]).query("role == 'main'")
    assert (days.groupby("week")[["forecast", "last_year"]].sum().to_numpy() - FUTURE[["main", "last_year"]].to_numpy() < .01).all()
    wc = pn.restore(pd.read_parquet(DATA / "week_country.parquet"))  # 364 gün hizası, bağımsız kaynaktan
    monday = days[(days.date >= "2011-12-12") & (days.date <= "2011-12-18")]
    assert monday.last_year.sum() == pytest.approx(pn.between(wc, (pd.Timestamp("2010-12-13"), pd.Timestamp("2010-12-19"))).net.sum(), abs=.01)


def test_trial_range_uses_only_the_other_seven_periods():
    error = TRIALS.forecast / TRIALS.actual - 1
    for k, t in TRIALS.iterrows():
        real = t.forecast / (1 + error.drop(k))
        assert (t.low, t.high) == (pytest.approx(real.min(), abs=.01), pytest.approx(real.max(), abs=.01))
    w = WEEKS[WEEKS.week >= 1].groupby("trial")[["forecast", "actual"]].sum()
    assert (w - TRIALS[["forecast", "actual"]]).abs().max(axis=None) < .01


# --- gelecek ---------------------------------------------------------------------------
def test_week_click_explains_the_forecast():
    at = run("tahmin")
    assert "9-15 Ara: tahmin nasıl oluştu?" in text(at)
    ok(at.button(key="open_week_5").click().run())
    t = text(at)
    assert "6-12 Oca: tahmin nasıl oluştu?" in t and "£173.805" in t and "x 1,078" in t and "£187.279" in t
    ok(at.button(key="open_week_3").click().run())
    assert "23 Aralık tahmini yüksek olabilir" in text(at) and "£10,5 bin ve £10,9 bin" in text(at)


def story(at) -> dict:
    """Açıklama kutusundaki satırlar."""
    box = next(m.value for m in at.markdown if m.value.startswith('<div class="f">') and "Yıllık değişim oranı" in m.value)
    return dict(re.findall(r"<span>(.*?)</span><b>(.*?)</b>", box))


@pytest.mark.parametrize("k", FUTURE.index)
def test_story_adds_up_to_the_forecast_in_every_week(k):
    s = story(ok(run("tahmin").button(key=f"open_week_{k}").click().run()))
    pounds = {a: int(b.replace("£", "").replace(".", "")) for a, b in s.items() if "£" in b}
    used = pounds.get("Hesaba giren", pounds["Geçen yılın eş günleri"])
    parts = [v for a, v in pounds.items() if a not in ("Hesaba giren", "Tahmin")]
    assert abs(sum(parts) - used) <= 1 and abs(used * SUMMARY["ratio"] - pounds["Tahmin"]) <= 1
    assert ("Hesaba giren" in s) == (k in (3, 4))  # yalnızca bu iki haftada kapalı gün düzeltmesi var


def test_holiday_weeks_say_why():
    at = run("tahmin")
    t = text(ok(at.button(key="open_week_3").click().run()))
    assert "24 Aralık 2010) kapalıydı" in t and "yalnızca 17 Aralık 2010 açıktı" in t and "+£39.405" in t
    t = text(ok(at.button(key="open_week_4").click().run()))
    assert "3 Ocak bu yıl kapalı sayılıyor" in t and "-£14.310" in t and "£69.826" in t


def test_last_year_total_is_blank_in_the_weekly_table():
    at = run("tahmin")
    total = lambda: next(m.value for m in at.markdown if "<b>Toplam</b>" in m.value)  # noqa: E731
    assert "<span>Geçen yılın eş günleri</span>" in text(at) and total().endswith("<span>£844.490</span><span></span></div>")
    ok(at.toggle(key="show_alt").set_value(True).run())
    assert "£910.357" in total()


def test_alternative_switch_changes_chart_and_table_together():
    at = run("tahmin")
    assert "Alternatif senaryo" not in charts(at)[0] and "£212.494" not in text(at)
    ok(at.toggle(key="show_alt").set_value(True).run())
    assert "Alternatif senaryo" in charts(at)[0] and "£212.494" in text(at) and "£910.357" in text(at)
    ok(at.segmented_control(key="grain").set_value("Günlük").run())
    spec = charts(at)[0]
    assert "Alternatif senaryo" in spec and "Geçen yıl (364 gün önce)" in spec


# --- zaman makinesi --------------------------------------------------------------------
def numbers(node):
    """Grafik verisindeki bütün sayılar; plotly'nin sıkıştırdığı diziler dahil."""
    if isinstance(node, dict):
        if "bdata" in node:
            yield from np.frombuffer(base64.b64decode(node["bdata"]), dtype=node["dtype"]).astype(float).tolist()
        else:
            for v in node.values():
                yield from numbers(v)
    elif isinstance(node, list):
        for v in node:
            yield from numbers(v)
    elif isinstance(node, (int, float)) and not isinstance(node, bool):
        yield float(node)


def charts(at) -> list[str]:
    return [json.dumps(json.loads(c.proto.spec), ensure_ascii=False) for c in at.get("plotly_chart")]


def leaks(at, k: int) -> list:
    """Dönemin gerçekleşen cirosundan ekrana sızan her şey: toplam, sapma ve haftalar; yazı, kart, ipucu ve grafik verisi."""
    screen = "\n".join([MessageToString(e.proto, as_utf8=True) for e in at._tree if hasattr(getattr(e, "proto", None), "DESCRIPTOR")] + charts(at))
    t = TRIALS.loc[k]
    big = f"£{t.actual / 1e6:.2f}".rstrip("0").replace(".", ",") + " milyon" if t.actual >= 999_500 else f"£{t.actual / 1e3:.0f} bin"
    week = WEEKS[(WEEKS.trial == k) & (WEEKS.week >= 1) & (WEEKS.actual > 0)].actual
    found = [x for x in (gbp(t.actual), big, pct(t.forecast / t.actual - 1), *map(gbp, week)) if x in screen or x in text(at)]
    drawn = np.array([v for c in at.get("plotly_chart") for v in numbers(json.loads(c.proto.spec))])
    return found + [v for v in (t.actual, *week) if len(drawn) and np.nanmin(np.abs(drawn - v)) < .5]


@pytest.mark.parametrize("k", TRIALS.index)
def test_actual_is_nowhere_on_screen_until_revealed(k):
    at = view(PAST)
    ok(at.selectbox(key="trial").set_value(k).run())
    assert cards(at)["Gerçekleşen"] == cards(at)["Sapma"] == "Gizli" and not leaks(at, k)
    ok(at.number_input(key=f"guess_{k}").set_value(900).run())
    assert not leaks(at, k)
    ok(at.button(key="reveal").click().run())
    assert len(leaks(at, k)) >= 3 + 2 * 5  # aynı arama, açılınca buluyor: test gerçekten çalışıyor
    assert gbp(TRIALS.actual[k]) in text(at) and "Daha yakın olan" in text(at)


def test_changing_the_period_hides_the_result_again_and_the_log_grows():
    at = view(PAST)
    for n, k in enumerate((4, 7), 1):  # en kötü iki dönem
        ok(at.selectbox(key="trial").set_value(k).run())
        assert not leaks(at, k)
        ok(at.button(key="reveal").click().run())
        assert f"{n} / 8 dönem açıldı" in text(at) and cards(at)["Gerçekleşen"] != "Gizli"
    assert "-%29,7 dışında" in text(at) and "+%20,9 dışında" in text(at)
    ok(at.selectbox(key="trial").set_value(4).run())  # açılmış döneme dönünce karnede de gizlenir
    assert not leaks(at, 4) and "+%20,9 dışında" in text(at)
    ok(at.button(key="clear_log").click().run())
    assert "+%20,9" not in text(at)


def test_a_guess_made_after_seeing_the_result_does_not_count():
    at = view(PAST)
    at.selectbox(key="trial").set_value(5).run()
    ok(at.number_input(key="guess_5").set_value(950).run())
    ok(at.button(key="reveal").click().run())
    assert "1 dönemin 1 tanesinde siz daha yakındınız" in text(at)
    at.selectbox(key="trial").set_value(6).run()
    ok(at.selectbox(key="trial").set_value(5).run())
    assert not at.number_input and "İlk tahmininiz geçerli: £950.000" in text(at)


def test_verdict():
    v = pn.verdict(110, 90, 120, 100, 95)
    assert v["error"] == pytest.approx(.1) and v["inside"] and v["closer"] == "guess"
    assert pn.verdict(110, 90, 120, 130)["inside"] is False and pn.verdict(110, 90, 120, 130)["closer"] is None
    assert pn.verdict(110, 90, 120, 100, 90)["closer"] == "tie"


# --- senaryo -------------------------------------------------------------------------------
def test_scenario_arithmetic():
    w = pd.Series([100., 200.], index=[1, 2])
    assert pn.scenario(w).tolist() == [100, 200]
    assert pn.scenario(w, .1, .2, (2,)).tolist() == pytest.approx([110, 264])
    assert pn.scenario(FUTURE.main).sum() == pytest.approx(SUMMARY["forecast"], abs=.01)


def test_scenario_view_updates_and_resets():
    at, tag = view(WHATIF), "Varsayım, model tahmini değil"
    assert cards(at) == {"Senaryo toplamı": "£844 bin", "Tahmine göre fark": "£0", "Hedefe kalan": "-"} and tag in text(at)
    at.slider(key="sc_change").set_value(10).run()
    at.slider(key="sc_campaign").set_value(20).run()
    ok(at.number_input(key="sc_target").set_value(1100).run())
    total = 1.1 * (FUTURE.main.sum() + .2 * FUTURE.main[[1, 2]].sum())
    assert gbp(total) in at.metric[0].help and gbp(1_100_000 - total) in at.metric[2].help and tag in text(at)
    ok(at.number_input(key="sc_target").set_value(900).run())
    assert at.metric[2].label == "Hedefin üstünde"
    ok(at.button(key="sc_reset").click().run())
    assert cards(at)["Senaryo toplamı"] == "£844 bin" and cards(at)["Hedefe kalan"] == "-" and tag in text(at)


@pytest.mark.parametrize("name", [PAST, WHATIF])
def test_other_views_follow_the_language_rules(name):
    from tests.test_app import TERMS
    t = re.sub(r"<style>.*?</style>", "", text(view(name)))
    assert not re.search(TERMS, t, re.I) and not re.search(r"\bbugün", t, re.I) and not re.search(r"\bnan\b", t.split('{"')[0])
