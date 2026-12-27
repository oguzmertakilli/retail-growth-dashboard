"""Temizlik kuralları: küçük, elle kurulmuş örneklerle (gerçek veri değildir)."""
import pandas as pd
import pytest

from src import data
from src.config import EXCEPTIONS, PROCESSED_DIR, RAW_COLUMNS


def frame(*rows):
    """(fatura, kod, adet, zaman, fiyat, müşteri) satırlarından standart tablo kurar."""
    raw = pd.DataFrame(
        [(i, c, "x", q, pd.Timestamp(t), p, cust, "United Kingdom") for i, c, q, t, p, cust in rows],
        columns=RAW_COLUMNS)
    raw["Customer ID"] = raw["Customer ID"].astype(float)
    return data.standardize(raw)


def flagged(*rows):
    df = data.flag_reversals(data.classify(frame(*rows)))
    return df["is_reversal"].tolist()


SALE = (1, 22502, 60, "2011-06-07 10:00", 2.0, 7)


# --- karar 1: çakışma
def test_overlap_counted_once():
    old, shared, new = (0, 1, 1, "2010-11-30", 1.0, 1), (1, 2, 1, "2010-12-01", 2.0, None), (2, 3, 1, "2010-12-10", 3.0, 1)
    df, dropped = data.combine_sheets(frame(old, shared), frame(shared, new))
    assert df["amount"].tolist() == [1.0, 2.0, 3.0] and len(dropped) == 1


def test_overlap_mismatch_stops():
    with pytest.raises(ValueError):
        data.combine_sheets(frame((1, 2, 1, "2010-12-01", 2.0, 1), (9, 9, 1, "2010-12-02", 1.0, 1)),
                            frame((1, 2, 1, "2010-12-01", 2.5, 1), (2, 3, 1, "2010-12-10", 3.0, 1)))


# --- karar 2: fatura içi tekrar kalır
def test_repeated_lines_are_kept():
    assert len(data.classify(frame(SALE, SALE)).query("line_type == 'sale'")) == 2


# --- karar 3, 4, 6, 7: satır türleri
@pytest.mark.parametrize("invoice, code, price, expected", [
    (1, 22502, 2.0, "sale"), ("C1", 22502, 2.0, "cancel"), (1, "POST", 2.0, "shipping"), (1, 23444, 2.0, "shipping"),
    ("C1", "AMAZONFEE", 2.0, "expense"), ("A1", "B", -5.0, "expense"), (1, "m", 2.0, "manual"), ("C1", "D", 2.0, "discount"),
    (1, "S", 2.0, "sample"), (1, "gift_0001_20", 2.0, "gift"), (1, "PADS", 0.001, "sale"), (1, 22502, 0.0, "zero_price"),
    (1, "POST", 0.0, "zero_price"),
])
def test_line_types(invoice, code, price, expected):
    q = -1 if str(invoice).startswith("C") else 1
    assert data.classify(frame((invoice, code, q, "2011-06-07", price, 1)))["line_type"].tolist() == [expected]


def test_unexpected_sign_stops():
    with pytest.raises(ValueError):
        data.classify(frame((1, 22502, -1, "2011-06-07", 2.0, 1)))


# --- karar 5: istisna
def test_exception_moves_cancellation_to_product():
    e = EXCEPTIONS[0]
    df = data.apply_exceptions(frame((e["invoice"], "M", -1, "2011-06-10 15:31", 38970.0, 1)))
    assert df[["stock_code", "quantity", "price"]].iloc[0].tolist() == ["22502", -60, 649.50]


def test_exception_must_find_one_row_and_keep_amount():
    with pytest.raises(ValueError):
        data.apply_exceptions(frame(SALE))
    with pytest.raises(ValueError):
        data.apply_exceptions(frame((EXCEPTIONS[0]["invoice"], "M", -1, "2011-06-10", 100.0, 1)))


# --- karar 8: aynı gün geri alınan sipariş
def test_same_day_reversal_is_flagged():
    assert flagged(SALE, ("C2", 22502, -60, "2011-06-07 10:05", 2.0, 7)) == [True, True]


@pytest.mark.parametrize("cancel", [
    ("C2", 22502, -60, "2011-06-08 10:05", 2.0, 7),    # ertesi gün
    ("C2", 22502, -59, "2011-06-07 10:05", 2.0, 7),    # farklı miktar
    ("C2", 22503, -60, "2011-06-07 10:05", 2.0, 7),    # farklı ürün
    ("C2", 22502, -60, "2011-06-07 10:05", 2.0, 8),    # farklı müşteri
    ("C2", 22502, -60, "2011-06-07 10:05", 1.5, 7),    # farklı fiyat
    ("C2", 22502, -60, "2011-06-07 09:55", 2.0, 7),    # iptal satıştan önce: fatura düzeltmesi
])
def test_near_misses_are_not_flagged(cancel):
    assert flagged(SALE, cancel) == [False, False]


def test_one_cancellation_reverses_one_sale():
    later = (3, 22502, 60, "2011-06-07 10:02", 2.0, 7)
    assert flagged(SALE, later, ("C2", 22502, -60, "2011-06-07 10:05", 2.0, 7)) == [False, True, True]


def test_unknown_customers_never_match():
    assert flagged((*SALE[:5], None), ("C2", 22502, -60, "2011-06-07 10:05", 2.0, None)) == [False, False]


# --- karar 9 ve 10: takvim ve günlük seri
def test_calendar_uses_dates_only_and_reaches_the_future():
    cal = data.calendar("2011-12-01", "2012-01-20")
    assert cal.loc["2011-12-03", "closed_reason"] == "cumartesi"
    assert cal.loc["2012-01-02", "closed_reason"] == "resmi tatil"
    assert not cal.loc["2011-12-23", "is_closed"] and not cal.loc["2012-01-04", "is_closed"]
    with pytest.raises(ValueError):
        data.calendar("2012-01-01", "2012-03-01")


def test_daily_series_books_cancellation_on_its_own_day():
    e = data.flag_reversals(data.classify(frame(
        SALE, (2, 1, 1, "2011-06-07 11:00", 10.0, 7), (2, "POST", 1, "2011-06-07 11:00", 4.0, 7),
        ("C3", 1, -1, "2011-06-09 09:00", 10.0, 7), ("C4", "D", -1, "2011-06-09 09:00", 3.0, 7),
        (5, 9, 60, "2011-06-07 12:00", 1.0, 8), ("C6", 9, -60, "2011-06-07 12:10", 1.0, 8))))
    d = data.daily_series(e)
    assert d["gross_sales"].tolist() == [130.0, 0.0, 0.0]
    assert d["net_revenue"].tolist() == [130.0, 0.0, -13.0]
    assert d.iloc[0][["shipping", "reversed_sales", "orders"]].tolist() == [4.0, 60.0, 2]


# --- üretilen dosyalar (varsa)
@pytest.mark.skipif(not (PROCESSED_DIR / "daily.parquet").exists(), reason="Önce scripts/01_temizlik.py çalışmalı")
def test_processed_files_agree():
    tx, daily = (pd.read_parquet(PROCESSED_DIR / f) for f in ("transactions.parquet", "daily.parquet"))
    assert abs(tx["amount"].sum() - daily["net_revenue"].sum()) < 0.01
    assert abs(tx.loc[tx["is_reversal"], "amount"].sum()) < 0.01
    assert (daily.index == pd.date_range(daily.index[0], daily.index[-1])).all()
    assert daily.index[daily["is_partial_day"]].tolist() == [daily.index[-1]]
    assert not data.customer_rows(tx)["is_reversal"].any()
