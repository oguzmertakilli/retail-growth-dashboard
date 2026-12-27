"""RFM ve cohort testleri. Örnekler elle kurulmuştur; son bölüm varsa gerçek dosyayla mutabakat yapar."""
import numpy as np
import pandas as pd
import pytest

from src import customers as cu
from src.config import PROCESSED_DIR
from src.data import customer_rows


def rows(*items):
    """(müşteri, fatura, gün, tutar, tür) satırlarından müşteri tablosu."""
    d = pd.DataFrame(items, columns=["customer_id", "invoice", "day", "amount", "line_type"])
    return d.assign(day=pd.to_datetime(d["day"]), country="X", is_reversal=False)


def random_rows(seed=0, size=6000):
    g = np.random.default_rng(seed)
    kind = g.choice(["sale", "cancel", "discount"], size, p=[.9, .08, .02])
    amount = np.round(g.lognormal(3, 1.5, size), 2) * np.where(kind == "sale", 1, -1)
    return pd.DataFrame({"customer_id": g.integers(1, 500, size), "invoice": g.integers(1, 2500, size).astype(str), "amount": amount, "line_type": kind,
                         "day": pd.Timestamp("2009-12-10") + pd.to_timedelta(g.integers(0, 730, size), "D"), "country": "X", "is_reversal": False})


def tables(r):
    win = {w: cu.window(r, *b) for w, b in cu.WINDOWS.items()}
    raw = {w: cu.rfm(win[w], cu.WINDOWS[w][1]) for w in win}
    cuts = cu.thresholds(raw[1])
    return win, raw, cuts, {w: cu.add_segments(raw[w], cuts) for w in raw}


def test_windows_are_equal_adjacent_and_end_with_the_data():
    (a1, b1), (a2, b2) = cu.WINDOWS.values()
    assert (b1 - a1).days == (b2 - a2).days == 364 and a2 - b1 == pd.Timedelta(days=1)
    assert b2 == pd.Timestamp("2011-12-09") and len(cu.SEGMENTS) == 7


@pytest.mark.parametrize("seed", range(3))
def test_segment_totals_match_net_revenue_to_the_penny(seed):
    win, _, _, t = tables(random_rows(seed))
    for w in t:
        s = cu.segment_table(win[w], t[w])
        assert round(s.revenue.sum(), 2) == round(win[w].amount.sum(), 2)
        assert s.customers.sum() == win[w].customer_id.nunique() == len(t[w]) and t[w].index.is_unique
        assert t[w].segment.isin(cu.SEGMENTS).all()


def test_rfm_counts_orders_not_lines_and_nets_returns():
    t = cu.rfm(rows((1, "a", "2010-01-01", 10.0, "sale"), (1, "a", "2010-01-01", 5.0, "sale"), (1, "Cb", "2010-02-01", -4.0, "cancel"),
                    (2, "Cc", "2010-02-01", -3.0, "cancel")), pd.Timestamp("2010-01-11"))
    assert t.loc[1].tolist() == [11.0, 1, 10]  # recency son siparişten sayılır, iadeden değil
    assert t.loc[2, "orders"] == 0 and np.isnan(t.loc[2, "recency"])


CUTS = {"recency": np.array([10, 20, 30, 40.]), "orders": np.array([1, 2, 3, 6.]), "revenue": np.array([10, 20, 30, 40.])}


@pytest.mark.parametrize("revenue, orders, recency, expected", [
    (50, 7, 5, cu.CHAMPION), (31, 4, 20, cu.CHAMPION), (50, 7, 25, cu.LOYAL), (15, 4, 5, cu.LOYAL), (50, 2, 5, cu.LOYAL),
    (30, 3, 30, cu.GROWING), (500, 1, 5, cu.ONCE), (50, 1, 31, cu.AT_RISK), (5, 4, 99, cu.AT_RISK), (30, 3, 31, cu.SLEEPING),
    (0.004, 3, 5, cu.NEGATIVE), (-5, 0, np.nan, cu.NEGATIVE),
])
def test_segment_rules(revenue, orders, recency, expected):
    t = pd.DataFrame({"revenue": [float(revenue)], "orders": [orders], "recency": [recency]})
    assert cu.add_segments(t, CUTS).segment.tolist() == [expected]


def test_second_year_uses_first_year_thresholds():
    """İkinci yılda herkes 10 kat harcarsa en yüksek M puanlı pay %20'de kalmamalı."""
    r = random_rows()
    second = r.day >= cu.WINDOWS[2][0]
    _, _, cuts, t = tables(r.assign(amount=r.amount.where(~second, r.amount * 10)))
    _, _, same, _ = tables(r)
    assert all(np.array_equal(cuts[k], same[k]) for k in cuts)
    assert (t[1].M == 5).mean() == pytest.approx(.2, abs=.02) and (t[2].M == 5).mean() > .5


def test_transitions_separate_lost_and_new():
    r = random_rows()
    r = r[~((r.customer_id <= 20) & (r.day >= cu.WINDOWS[2][0]) & (r.line_type == "sale"))]  # yalnızca iadesi kalabilir
    r = r[~((r.customer_id > 480) & (r.day < cu.WINDOWS[2][0]))]
    _, _, _, t = tables(r)
    tr = cu.transitions(t[1], t[2])
    bought = t[1].orders.reindex(tr.index[tr.index <= 20]).fillna(0) > 0
    assert (tr.loc[tr.index <= 20, "lost"] == bought).all() and (tr.loc[tr.index > 480, "from"] == cu.NEW).all()
    assert tr.index.is_unique and tr[["from", "to"]].notna().all().all()


def assert_margins(t):
    tr = cu.transitions(t[1], t[2])
    for side, w, extra in (("from", 1, cu.NEW), ("to", 2, cu.ABSENT)):
        assert tr[side].value_counts().drop(extra, errors="ignore").to_dict() == t[w].segment.value_counts().to_dict()
    return tr


@pytest.mark.parametrize("seed", range(3))
def test_transition_margins_match_segment_counts(seed):
    assert_margins(tables(random_rows(seed))[3])


def test_return_only_customers_are_in_the_table_but_the_loss_rate_uses_buyers():
    r = pd.concat([random_rows(), rows((901, "Cx", "2010-02-01", -5.0, "cancel"),  # 1. yılda yalnızca iade
                                       (902, "a", "2010-03-01", 9.0, "sale"), (902, "Cy", "2011-02-01", -9.0, "cancel"))])  # 2. yılda yalnızca iade
    tr = assert_margins(tables(r)[3])
    assert tr.loc[901, ["from", "to", "lost"]].tolist() == [cu.NEGATIVE, cu.ABSENT, False]
    assert tr.loc[902, ["to", "lost"]].tolist() == [cu.NEGATIVE, True]


def test_concentration_rounds_customer_count_up():
    c = cu.concentration(pd.DataFrame({"revenue": [50.0, 30.0, 10.0, 6.0, 4.0]}))
    assert c.customers.tolist() == [1, 1, 1] and c.revenue_share.tolist() == [.5, .5, .5]


def test_cohort_retention_and_revenue():
    c = cu.cohorts(rows((1, "a", "2010-01-05", 10.0, "sale"), (1, "b", "2010-03-01", 5.0, "sale"), (1, "Cx", "2010-02-01", -2.0, "cancel"),
                        (2, "c", "2010-01-31", 8.0, "sale"), (3, "Cy", "2010-01-02", -1.0, "cancel"), (4, "Cz", "2010-01-02", -7.0, "cancel"), (4, "d", "2010-02-02", 9.0, "sale")))
    jan = c.loc[pd.Period("2010-01")]
    assert jan.retention.tolist() == [1.0, 0.0, 0.5] and jan.revenue.tolist() == [18.0, -2.0, 5.0]  # iade, tekrar alış sayılmaz
    assert c.attrs == {"before_first_order": -7.0, "never_ordered": -1.0}
    assert (pd.Period("2010-02"), 2) not in c.index  # henüz yaşanmamış ay yok


def test_second_order_must_be_on_a_later_day_and_fully_observed():
    r = rows((1, "a", "2010-01-05", 1.0, "sale"), (1, "b", "2010-01-05", 1.0, "sale"), (2, "c", "2010-01-06", 1.0, "sale"), (2, "d", "2010-05-06", 1.0, "sale"),
             (3, "e", "2011-02-01", 1.0, "sale"))
    assert cu.second_order_within(r, "2010-01-01", "2010-01-31") == (.5, 2)
    with pytest.raises(ValueError):
        cu.second_order_within(r, "2010-01-01", "2010-06-30")


def test_winback_lists_only_valuable_and_silent_customers():
    r = random_rows()
    win, _, cuts, t = tables(r)
    b = cu.winback(r, t, cuts, cu.WINDOWS[2][1])
    assert (b.days_since > cuts["recency"][2]).all() and (b.best_year_revenue > cuts["revenue"][3]).all() and b.customer_id.is_unique
    assert ((b.priority == 1) == (b.days_since > cuts["recency"][3])).all()


@pytest.mark.skipif(not (PROCESSED_DIR / "transactions.parquet").exists(), reason="Önce scripts/01_temizlik.py çalışmalı")
def test_real_data_reconciles_to_the_penny():
    tx = pd.read_parquet(PROCESSED_DIR / "transactions.parquet")
    r = customer_rows(tx)
    named = tx[tx.customer_id.notna()]
    win, _, _, t = tables(r)
    for w, b in cu.WINDOWS.items():
        assert round(cu.segment_table(win[w], t[w]).revenue.sum(), 2) == round(named[named.day.between(*b)].amount.sum(), 2)
    assert_margins(t)
    c = cu.cohorts(r)
    assert round(c.revenue.sum() + sum(c.attrs.values()), 2) == round(named.amount.sum(), 2)
