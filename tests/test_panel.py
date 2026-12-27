"""Filtreli panel hesapları: raporlarla mutabakat, dönem kuralları ve sipariş sayımı."""
import pandas as pd
import pytest

from src import panel as pn, products as pr
from src.config import PROCESSED_DIR, ROOT

DATA = ROOT / "app" / "data"
D = pd.Timestamp
local = pytest.mark.skipif(not (PROCESSED_DIR / "transactions.parquet").exists(), reason="Temiz veri yalnızca yerelde")


@pytest.fixture(scope="module")
def wc():
    return pn.restore(pd.read_parquet(DATA / "week_country.parquet"))


@pytest.fixture(scope="module")
def wp():
    return pn.restore(pd.read_parquet(DATA / "week_product.parquet"))


@pytest.fixture(scope="module")
def tx():
    return pd.read_parquet(PROCESSED_DIR / "transactions.parquet")


# --- mutabakat ------------------------------------------------------------------
def pounds(text: str) -> float:
    return float(text.replace(".", "").replace(",", ".").replace("£", ""))


def test_unfiltered_total_equals_the_reconciliation_report_to_the_penny(wc):
    report = (ROOT / "tests" / "expected" / "veri_kararlari.md").read_text(encoding="utf-8")

    def row(name):
        return pounds(next(x for x in report.splitlines() if x.startswith(f"| {name}")).strip("|").split("|")[-1].strip())
    assert round(wc.net.sum(), 2) == row("**Temiz net ciro** (")
    assert round(wc.gross.sum(), 2) == row("**Brüt satış**")
    assert round(wc.cancel.sum(), 2) == row("İptaller, aynı gün")
    assert round(wc.discount.sum(), 2) == row("İndirimler (")


@local
def test_every_preset_matches_the_daily_series_to_the_penny(wc):
    daily = pd.read_parquet(PROCESSED_DIR / "daily.parquet")
    for preset in pn.PRESETS[:-1]:
        now = pn.period(preset)
        for span in filter(None, (now, *(pn.comparison(*now, m) for m in (pn.LAST_YEAR, pn.PREVIOUS)))):
            d, m = daily.loc[span[0]:span[1]], pn.between(wc, span)
            assert round(m.net.sum(), 2) == round(d.net_revenue.sum(), 2) and round(m.gross.sum(), 2) == round(d.gross_sales.sum(), 2)
            assert round(m.cancel.sum(), 2) == round(d.cancellations.sum(), 2) and m.orders.sum() == d.orders.sum()


def test_twelve_month_total_is_the_approved_number(wc):
    now = pn.period(pn.YEAR_12M)
    assert now == (D("2010-12-10"), D("2011-12-09")) and pn.comparison(*now, pn.LAST_YEAR) == (D("2009-12-10"), D("2010-12-09"))
    assert round(pn.between(wc, now).net.sum()) == 9_344_926 and round(pn.between(wc, pn.comparison(*now, pn.PREVIOUS)).net.sum()) == 9_203_243


def test_products_plus_discounts_equal_the_country_table(wc, wp):
    a = wp.groupby(["piece", "country"], observed=True).net.sum()
    b = wc.set_index(["piece", "country"]).pipe(lambda t: t.net - t.discount)
    assert (a.reindex(b.index).fillna(0) - b).abs().max() < 1e-6


@local
def test_expectation_equals_the_product_and_country_report(wc, wp):
    now = pn.period(pn.QUARTER)
    old = pn.comparison(*now, pn.LAST_YEAR)
    g = pn.growth(wc, now, old)
    land = pn.ranking(wc, "country", now, old, g)
    ref = pd.read_parquet(PROCESSED_DIR / "countries.parquet").set_index("name")
    assert (land.gap.reindex(ref.index) - ref.gap).abs().max() < 1e-6
    item, ref = pn.ranking(wp, "product", now, old, g), pd.read_parquet(PROCESSED_DIR / "products.parquet").set_index("code")
    assert (item.gap.reindex(ref.index).fillna(0) - ref.gap).abs().max() < 1e-6
    assert pn.watch(land, item) == [("country", "İrlanda"), ("product", "22423"), ("product", "84347")]


# --- sipariş sayısı ----------------------------------------------------------------
@local
def test_orders_are_distinct_invoices_under_any_filter(wc, wp, tx):
    sale = tx[(tx.line_type == "sale") & ~tx.is_reversal]
    assert (sale.groupby("invoice").agg(d=("day", "nunique"), c=("country", "nunique")) == 1).all(axis=None)
    a, b = pn.period(pn.QUARTER)
    now = sale[sale.day.between(a, b)]
    assert pn.between(wc, (a, b)).orders.sum() == now.invoice.nunique()
    part, real = pn.between(wp, (a, b)), now[now.stock_code == "22423"]
    assert part[part["product"] == "22423"].orders.sum() == real.invoice.nunique()
    assert part[(part["product"] == "22423") & (part.country == "Fransa")].orders.sum() == real[real.country == "France"].invoice.nunique()


# --- dönemler --------------------------------------------------------------------
def test_pieces_cover_every_day_once():
    p = pn.pieces()
    assert p.start[0] == pn.FIRST and p.end.iloc[-1] == pn.LAST
    assert (p.start.iloc[1:].to_numpy() - p.end.iloc[:-1].to_numpy() == pn.DAY).all() and ((p.end - p.start).dt.days <= 6).all()


def test_comparison_periods():
    a, b = pn.period(pn.MONTH)
    assert (a, b) == (D("2011-11-07"), D("2011-12-04"))
    assert pn.comparison(a, b, pn.LAST_YEAR) == (D("2010-11-08"), D("2010-12-05"))
    assert pn.comparison(a, b, pn.PREVIOUS) == (D("2011-10-10"), D("2011-11-06"))
    assert pn.comparison(*pn.period(pn.ALL), pn.LAST_YEAR) is None
    assert pn.comparison(*pn.period(pn.CUSTOM, ("2010-03-01", "2010-03-08")), pn.LAST_YEAR) is None


def test_every_custom_range_is_on_piece_boundaries(wc):
    mondays = pd.date_range(pn.FULL[0], pn.FULL[1], freq="7D")
    for i in range(0, len(mondays), 7):
        for j in range(i, len(mondays), 11):
            span = pn.period(pn.CUSTOM, (mondays[i], mondays[j]))
            pn.between(wc, span)
            for mode in (pn.LAST_YEAR, pn.PREVIOUS):
                pn.between(wc, pn.comparison(*span, mode))
    with pytest.raises(ValueError):
        pn.between(wc, (D("2011-06-07"), D("2011-06-12")))


def test_weekly_line_has_only_full_weeks_and_fills_missing_ones_with_zero(wp):
    now = pn.period(pn.YEAR_12M)
    w = pn.weekly(wp[wp["product"] == "22423"], *now)
    assert w.index[0] == D("2010-12-13") and w.index[-1] == D("2011-11-28") and w.net[D("2010-12-27")] == 0
    assert pn.weekly(wp, D("2009-11-30"), D("2009-12-13")).net.isna().tolist() == [True, False]


def test_behind_since():
    weeks = pd.date_range("2011-01-03", periods=10, freq="7D")
    now, old = pd.Series([10.] * 6 + [1.] * 4, weeks), pd.Series([5.] * 10, weeks)
    assert pn.behind_since(now, old) == weeks[8] and pn.behind_since(old, now * 0) is None  # 10+1+1+1 < 20


def test_missing_measures_stay_empty():
    empty = pd.DataFrame({"net": [0.], "gross": [0.], "cancel": [0.], "orders": [0]})
    assert pn.measures(empty)["basket"] is None and pn.measures(empty)["cancel_rate"] is None


def test_single_customer_facts_respect_the_limits():
    f = pd.read_csv(DATA / "facts.csv")
    lands = f[f.kind == "country"].set_index("key")
    assert lands.loc[["Japonya", "Finlandiya"], "status"].eq(pr.LOW_BASE).all()
    assert (lands.expected[lands.status.isin([pr.ALARM, pr.GROWING])] >= pn.MIN_BASE["country"]).all()
