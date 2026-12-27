"""Ürün/ülke karşılaştırması: elle kurulmuş örneklerle (gerçek veri değildir)."""
import pandas as pd
import pytest

from src import products as pr

START, END = pr.period(pd.Timestamp("2011-12-09"))
OLD = START - pr.YEAR


def tx(*rows):
    """(kod, müşteri, gün, tutar) satırları; eksi tutar iptaldir."""
    d = pd.DataFrame(rows, columns=["stock_code", "customer_id", "day", "amount"])
    return d.assign(customer_id=d.customer_id.astype("Int64"), line_type=["sale" if a > 0 else "cancel" for a in d.amount])


def test_period_is_twelve_full_weeks_and_skips_the_unfinished_one():
    assert (START, END) == (pd.Timestamp("2011-09-12"), pd.Timestamp("2011-12-04"))
    assert START.day_of_week == 0 and END.day_of_week == 6 and (END - START).days == 83
    assert pr.period(pd.Timestamp("2011-12-11"))[1] == pd.Timestamp("2011-12-11")  # pazar günü hafta tamdır


def test_status_and_expectation():
    t, g = pr.compare(tx(("A", 1, OLD, 100.), ("A", 1, START, 60.), ("B", 1, OLD, 100.), ("B", 2, START, 340.), ("C", 1, OLD, 100.), ("D", 3, START, 50.), ("E", 1, OLD, 1.),
                         ("A", 1, START - pd.Timedelta(days=1), 999.)), "stock_code", START, END, 40.)  # dönem dışı satır sayılmaz
    assert g == pytest.approx(450 / 301)
    assert t.status.to_dict() == {"A": pr.ALARM, "B": pr.GROWING, "C": pr.NONE, "D": pr.NEW, "E": pr.SMALL}
    assert t.gap.sum() == pytest.approx(0) and t.expected["A"] == pytest.approx(100 * g)


def test_growth_from_a_small_base_is_listed_separately():
    t = pr.compare(tx(("A", 1, OLD, 100.), ("A", 1, START, 100.), ("B", 1, OLD, 10.), ("B", 1, START, 90.)), "stock_code", START, END, 40.)[0]
    assert t.status["B"] == pr.LOW_BASE  # beklenti sınırın altında, bu yıl üstünde


def test_earlier_change_compares_only_weeks_on_sale_in_both_years():
    start, day = pd.Timestamp("2011-09-12"), pd.Timedelta(days=1)
    launch = pd.Timestamp("2010-03-15")
    weeks = [launch + 7 * k * day for k in range(10)]
    sold = [("A", 1, d, 100.) for d in weeks] + [("A", 1, d + pr.YEAR, 80.) for d in weeks]
    early = [("A", 1, pd.Timestamp("2011-01-10"), 900.)]  # geçen yıl karşılığı yok: ürün henüz satışta değildi
    late = [("B", 1, pd.Timestamp("2010-08-02"), 10.), ("B", 1, pd.Timestamp("2011-08-01"), 99.)]  # ortak süre 6 hafta
    e = pr.earlier_change(tx(*sold, *early, *late), "stock_code", start)
    assert e["A"] == pytest.approx(-.2) and pd.isna(e["B"])


def test_single_customer_share_uses_gross_movement():
    base = [("A", c, OLD, 100.) for c in range(1, 11)]
    one = pr.compare(tx(*base, *[("A", c, START, 100.) for c in range(2, 11)], ("B", 9, START, 100.)), "stock_code", START, END, 1.)[0]
    assert one.top1_share["A"] == pytest.approx(1) and one.single_customer["A"]
    # Bir müşteri gitti, başkaları büyüdü/küçüldü: net fark küçük olsa da pay 1'i aşamaz
    mix = pr.compare(tx(*base, *[("A", c, START, 60.) for c in range(2, 7)], *[("A", c, START, 160.) for c in range(7, 11)], ("B", 9, START, 60.)), "stock_code", START, END, 1.)[0]
    assert 0 < mix.top1_share["A"] < .5 and not mix.single_customer["A"]


def test_unknown_customers_never_count_as_a_single_customer():
    t = pr.compare(tx(("A", None, OLD, 100.), ("A", 1, OLD, 10.), ("B", 2, START, 110.)), "stock_code", START, END, 1.)[0]
    assert t.unknown_share["A"] == pytest.approx(100 / 110) and not t.single_customer["A"]
