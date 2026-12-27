"""Panel testleri: sayfalar hatasız açılır, müşteri numarası sızmaz, dil kuralları tutar."""
import json
import re
import sys

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from streamlit.util import calc_hash

from src import panel as pn
from src.config import PROCESSED_DIR, ROOT

APP = ROOT / "app"
DATA = APP / "data"
sys.path.insert(0, str(APP))
PAGES = ["genel", "tahmin", "musteriler", "sor", "yontem"]
COUNTRY_LEVEL = {"country_segments.csv", "country_transitions.csv", "country_natural_return.csv", "country_totals.csv"}
PRODUCT_LEVEL = {"facts.csv", "product_names.csv", "week_product.parquet", "week_country.parquet"}
TERMS = r"WAPE|\bfold|SARIMA|Holt|baseline|\bRFM\b|cohort|walk-forward|residual|\bMAE\b|\bX2\b|prediction interval|horizon"


def run(page: str) -> AppTest:
    at = AppTest.from_file(str(APP / "views" / f"{page}.py"), default_timeout=30).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def text(at: AppTest) -> str:
    """Ekrandaki bütün yazılar, grafiklerin içindekiler dahil."""
    parts = [str(e.value) for kind in ("title", "subheader", "markdown", "caption") for e in getattr(at, kind)]
    parts += [e.proto.spec for e in at.get("plotly_chart")]
    return "\n".join(parts)


@pytest.mark.parametrize("page", PAGES)
def test_page_opens_and_states_source_and_data_end(page):
    t = text(run(page))
    assert "9 Aralık 2011 tarihinde bitiyor" in t and "Chen, D." in t and "CC BY 4.0" in t
    assert not re.search(r"\bbugün", t, re.I) and not re.search(r"\bnan\b|None|NaT", re.sub(r"<style>.*?</style>", "", t.split('{"')[0]))


@pytest.mark.parametrize("page", [p for p in PAGES if p != "yontem"])
def test_technical_terms_only_on_method_page(page):
    assert not re.search(TERMS, re.sub(r"<style>.*?</style>", "", text(run(page))), re.I)


def go(at: AppTest, url_path: str) -> AppTest:
    """Üst menüden sayfa değiştirir; AppTest.switch_page st.navigation sayfalarını tanımadığı için adres özeti elle verilir."""
    at._page_hash = calc_hash(url_path)
    return ok(at.run())


def app(page: str = "") -> AppTest:
    return go(AppTest.from_file(str(APP / "app.py"), default_timeout=30).run(), page)


def cards(at: AppTest) -> dict:
    return {m.label: m.value for m in at.metric}


def where(at: AppTest) -> str | None:
    return at.subheader[0].value if len(at.subheader) else None


def ok(at: AppTest) -> AppTest:
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_first_screen_shows_the_approved_totals():
    at = app()
    assert "Retail Growth Dashboard" in text(at) and "Hazırlayan: Oğuz Akıllı" in text(at)
    assert cards(at) == {"Net ciro": "£9,34 milyon", "Sipariş": "18.889", "Sepet ortalaması": "£505", "İptal oranı": "%2,0"}
    assert at.metric[0].delta == "+%1,5" and "£9.344.926" in at.metric[0].help


def test_page_order_and_each_sidebar_has_only_what_works_there():
    code = (APP / "app.py").read_text(encoding="utf-8")
    assert re.findall(r'[^_]title="(.*?)"', code) == ["Genel Bakış", "Tahmin", "Müşteriler", "Panele sor", "Yöntem"]
    at = ok(AppTest.from_file(str(APP / "app.py"), default_timeout=30).run())
    side = lambda: [w.label for kind in ("selectbox", "radio", "button") for w in getattr(at.sidebar, kind)]  # noqa: E731
    assert "Net ciro" in cards(at) and side() == ["Dönem", "Ülke", "Karşılaştırma", "Filtreleri sıfırla"]
    go(at, "tahmin")
    assert side() == [] and "Tahmin yalnızca toplam ciro için var" in at.sidebar.caption[0].value
    ok(at.segmented_control(key="view").set_value("Geçmişte dene").run())
    assert side() == ["Hangi dönemin başına dönelim?"] and not [x for x in at.main.selectbox]
    assert go(at, "musteriler") and side() == ["Ülke"]
    assert go(at, "panele-sor") and side() == ["Cevabı temizle"]
    assert go(at, "yontem") and side() == ["Görünüm"]


def test_filters_survive_other_pages_and_country_is_shared():
    at = app()
    at.selectbox(key="preset").select("Özel aralık").run()
    at.selectbox(key="country_box").select("Fransa").run()
    at.radio(key="compare").set_value("Önceki dönem").run()
    at.select_slider(key="custom").set_range(pd.Timestamp("2011-03-07"), pd.Timestamp("2011-05-30")).run()
    before = (cards(ok(at)), text(at))
    for other in ("musteriler", "tahmin", "panele-sor", "yontem"):
        go(at, other)
        if other == "musteriler":
            assert at.selectbox(key="country_box").value == "Fransa" and cards(at)["Müşteri"] == "85"
    go(at, "")
    assert not at.warning and (cards(at), text(at)) == before and at.radio(key="compare").value == "Önceki dönem"
    go(at, "musteriler").selectbox(key="country_box").select("Almanya").run()
    assert cards(ok(at))["Müşteri"] == "93" and where(go(at, "")) == "Almanya"


def test_filters_change_every_box():
    at = app()
    first = (cards(at), [b.key for b in at.button], text(at))
    ok(at.selectbox(key="preset").select("Son 12 hafta").run())
    assert cards(at)["Net ciro"] == "£3,36 milyon" and [b.key for b in at.button] != first[1]
    assert "£30,6 bin geride (-%30)" in text(at) and "Regency cakestand 3 tier" in text(at)
    ok(at.selectbox(key="country_box").select("Fransa").run())
    assert cards(at)["Net ciro"] == "£68,3 bin" and where(at) == "Fransa"
    ok(at.radio(key="compare").set_value("Önceki dönem").run())
    assert "önceki döneme göre" in str(at.metric[0].proto) and "20 Haziran 2011 - 11 Eylül 2011" in text(at)
    ok(next(b for b in at.button if b.label == "Filtreleri sıfırla").click().run())
    assert cards(at) == first[0] and where(at) is None


def test_click_into_country_then_product_and_back():
    at = app()
    home = cards(at)
    ok(at.button(key="open_country_İrlanda").click().run())
    assert where(at) == "İrlanda" and at.selectbox(key="country_box").value == "İrlanda" and cards(at)["Net ciro"] == "£254 bin"
    product = next(b for b in at.button if b.key.startswith("open_product_"))
    ok(product.click().run())
    assert where(at).startswith("İrlanda / ")
    ok(at.button(key="back").click().run())
    assert where(at) == "İrlanda"
    ok(at.button(key="back").click().run())
    assert where(at) is None and cards(at) == home


def test_product_detail_shows_when_the_decline_started():
    at = app()
    at.selectbox(key="preset").select("Son 12 hafta").run()
    ok(at.button(key="open_product_22423").click().run())
    t = text(at)
    assert where(at) == "Regency cakestand 3 tier" and "13 Haziran 2011 haftasından beri geçen yılın altında" in t
    assert "-£41,4 bin (-%55,8)" in t and "Yok (%12)" in t and "filtreden etkilenmez" in t


def test_no_filter_combination_breaks_the_page():
    at = app()
    for preset in ("Son 4 hafta", "Bütün veri", "Özel aralık"):
        ok(at.selectbox(key="preset").select(preset).run())
        for land in ("Bahreyn", "Bütün ülkeler"):  # Bahreyn: bu dönemlerin çoğunda satış yok
            ok(at.selectbox(key="country_box").select(land).run())
        assert not re.search(r"\bnan\b|\binf\b", re.sub(r"<style>.*?</style>", "", text(at).split('{"')[0]))
    at.selectbox(key="preset").select("Bütün veri").run()
    assert cards(at)["Net ciro"] == "£18,93 milyon" and not at.metric[0].delta and "karşılaştırma ve beklenti gösterilmiyor" in text(at)


def test_percentages_are_hidden_for_a_small_base():
    at = app()
    at.selectbox(key="preset").select("Son 12 hafta").run()
    ok(at.segmented_control(key="sort_country").set_value("Öne geçen").run())
    japan = next(m.value for m in at.markdown if ">Japonya<" in m.value)
    assert "+£8.820" in japan and "%5" not in re.sub(r"style=.*?>", "", japan)


def test_overview_strip_shows_the_forecast_and_ignores_filters():
    at = app()
    strip = "Sonraki 6 hafta: £844 bin (£699 bin - £1,2 milyon)"
    assert strip in text(at) and "filtrelerden etkilenmez" in text(at)
    ok(at.selectbox(key="preset").select("Son 4 hafta").run())
    assert strip in text(at)


def test_finding_titles_match_the_data():
    s, w = json.loads((DATA / "summary.json").read_text()), pn.weekly(pn.restore(pd.read_parquet(DATA / "week_country.parquet")), *pn.period(pn.YEAR_12M)).net
    assert abs(s["champions_stay"] / s["champions"] - .5) < .02
    assert s["change"] > 0 > s["named_change"] and s["unnamed_change"] > 0
    f = pd.read_csv(DATA / "forecast_weeks.csv").main
    november = w[w.index.month == 11].mean()
    assert f[0] > f[1] > f[2] and f[3:].max() < november
    seg = pd.read_csv(DATA / "segments.csv").query("year == 2").set_index("segment")
    assert seg.revenue_share.idxmax() == "Şampiyonlar"


def test_method_page_shows_the_same_rounding_as_the_reports():
    """Özet dosyalarında erken yuvarlama, ekrandaki yüzdeyi rapordakinden farklı gösterebilir."""
    report, t = (ROOT / "tests" / "expected" / "nihai_tahmin_raporu.md").read_text(encoding="utf-8"), text(run("yontem"))
    rows = [[c.strip(" *") for c in x.strip("|").split("|")] for x in report.split("## 4. Bütün modeller")[1].splitlines() if x.startswith("|")][2:]
    assert len(rows) == 14
    chart = "\n".join(json.dumps(json.loads(e.proto.spec), ensure_ascii=False) for e in run("yontem").get("plotly_chart"))
    for name, *cells in (r[:6] for r in rows):
        assert f"<td>{name}</td>" + "".join(f"<td>{c}</td>" for c in cells) in t, name
        assert f"<b>{name}</b> (" in chart and f"Yılbaşı dönemi hatası: {cells[1]}<br>Genel hata: {cells[0]}<br>" in chart, name


def test_no_method_passes_both_bars():
    m = pd.read_csv(DATA / "models.csv").set_index("model")
    bar = m.loc["c) Geçen yıl x oran"]
    others = m.drop(index=bar.name)
    assert len(m) == 14 and not ((others.wape < bar.wape) & (others.wape_fold1 <= bar.wape_fold1)).any()


def test_method_views_switch_from_either_control():
    at = run("yontem")
    ok(at.sidebar.radio(key="method_side").set_value("Veriyi nasıl temizledik?").run())
    assert "£19.287.250,57" in text(at) and "£18.928.053,56" in text(at) and at.segmented_control(key="method_main").value == "Veriyi nasıl temizledik?"
    ok(at.segmented_control(key="method_main").set_value("Neyi bilmiyoruz?").run())
    assert at.radio(key="method_side").value == "Neyi bilmiyoruz?" and "Maliyet ve kâr marjı" in text(at)
    r = pd.read_csv(DATA / "reconciliation.csv")
    assert r.amount.iloc[:-1].sum() == pytest.approx(r.amount.iloc[-1], abs=.005) and r.amount.iloc[-1] == 18928053.56


REPORT = ROOT / "data" / "reports" / "urun_ulke_raporu.md"


@pytest.mark.skipif(not REPORT.exists(), reason="Rapor yerelde üretilir: scripts/08_urun_ulke.py")
def test_report_keeps_the_full_list():
    report = REPORT.read_text(encoding="utf-8")
    head, body = report.split("## 5. Beklentinin altındaki ürünler: tam liste (")[1].split(")", 1)
    assert int(head) == sum(x.startswith("|") for x in body.splitlines()) - 2


# --- gizlilik ------------------------------------------------------------------
def test_no_customer_level_columns_in_app_data():
    assert {f.suffix for f in DATA.iterdir()} <= {".csv", ".json", ".parquet"}
    for f in [*DATA.glob("*.csv"), *DATA.glob("*.parquet")]:
        d = pd.read_csv(f) if f.suffix == ".csv" else pd.read_parquet(f)
        assert not [c for c in d.columns if re.search(r"customer_?id|invoice|fatura|müşteri_?no", c, re.I)], f.name
        assert len(d) < 400 or {"product", "week"} & set(d.columns) or f.name in PRODUCT_LEVEL | COUNTRY_LEVEL, f"{f.name} müşteri düzeyinde olabilir"
    assert sum(f.stat().st_size for f in DATA.iterdir()) < 5_000_000


@pytest.mark.skipif(not (PROCESSED_DIR / "transactions.parquet").exists(), reason="Gerçek müşteri numaraları yalnızca yerel veride")
def test_no_real_customer_number_in_app_data_or_on_screen():
    ids = set(pd.read_parquet(PROCESSED_DIR / "transactions.parquet", columns=["customer_id"]).customer_id.dropna().astype(int).astype(str))
    whole = re.compile(r"(?<![\d.,#])\d{5}(?![\d.,]*\d)")  # tek başına duran beş haneli sayı
    # Ürün kodları da beş haneli olabilir; bu sütunların yalnızca gerçek ürün kodu içerdiği ayrıca denetlenir.
    codes = set(pd.read_parquet(PROCESSED_DIR / "transactions.parquet", columns=["stock_code"]).stock_code) | set(pn.COUNTRIES.values())
    for name, column in (("facts", "key"), ("product_names", "product")):
        d = pd.read_csv(DATA / f"{name}.csv", dtype=str)
        assert set(d[column]) <= codes
        if name == "facts":
            assert not ids & set(whole.findall(d.drop(columns=column).to_csv(index=False)))
        else:  # bazı ürün adlarında katalog numarası var; adlar aynen satıcının açıklamasından gelmeli
            real = set(pd.read_parquet(PROCESSED_DIR / "transactions.parquet", columns=["description"]).description.dropna().str.strip().str.capitalize().unique())
            assert {n.replace(f" ({c})", "") for n, c in zip(d["name"], d["product"])} <= real | {"Adı bilinmeyen ürün"}
    for f in DATA.glob("*.parquet"):
        d = pd.read_parquet(f)
        assert set(d.columns) <= {"piece", "country", "product", "gross", "cancel", "discount", "orders"} and set(d.get("product", [])) <= codes
    for f in (x for x in DATA.iterdir() if x.suffix != ".parquet" and x.name not in PRODUCT_LEVEL):
        assert not ids & set(whole.findall(f.read_text(encoding="utf-8"))), f.name
    for page in PAGES:
        at = run(page)
        shown = "\n".join(str(e.value) for kind in ("title", "subheader", "markdown", "caption") for e in getattr(at, kind))
        assert not ids & set(whole.findall(shown)), page


def test_app_reads_only_its_own_data_and_trains_nothing():
    for f in [*APP.glob("*.py"), *(APP / "views").glob("*.py")]:
        code = f.read_text(encoding="utf-8")
        assert not re.search(r"statsmodels|sklearn|from src(?! import panel as pn)(?! import ask, gemini)(?!\.ask import)|import src|data/raw|data/processed|read_excel", code), f.name


def test_panel_module_does_not_import_models_or_raw_data():
    code = (ROOT / "src" / "panel.py").read_text(encoding="utf-8")
    assert re.findall(r"^(?:import|from) .*", code, re.M) == ["import difflib", "import re", "import pandas as pd"]


def test_colours_are_defined_only_in_the_config():
    views = "\n".join(f.read_text(encoding="utf-8") for f in (APP / "views").glob("*.py"))
    used = set(re.findall(r"#[0-9a-fA-F]{6}\b", views))
    assert not used
