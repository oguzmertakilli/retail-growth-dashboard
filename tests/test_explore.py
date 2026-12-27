"""Keşif hesapları: küçük, elle kurulmuş örneklerle (gerçek veri değildir)."""
import numpy as np
import pandas as pd
import pytest

from src import explore


def test_full_weeks_drops_partial_edges():
    s = pd.Series(1.0, index=pd.date_range("2011-01-05", "2011-01-25"))  # çarşamba - salı
    assert explore.full_weeks(s).to_dict() == {pd.Timestamp("2011-01-16"): 7.0, pd.Timestamp("2011-01-23"): 7.0}


def test_year_over_year_aligns_52_weeks_and_skips_zero_base():
    weekly = pd.Series([100.0, 0.0] + [1.0] * 50 + [150.0, 5.0], index=pd.date_range("2010-01-03", periods=54, freq="W-SUN"))
    yoy = explore.year_over_year(weekly)
    assert yoy["change"].iloc[0] == pytest.approx(0.5) and np.isnan(yoy["change"].iloc[1])


def test_big_order_share_separates_the_two_causes():
    days = pd.date_range("2011-07-03", periods=5, freq="7D")

    def share(jump_orders):
        rows = [(d, f"{d}-{i}", a, i) for d in days for i, a in enumerate(jump_orders if d == days[2] else [10.0] * 10)]
        prof = explore.day_profile(pd.DataFrame(rows, columns=["day", "invoice", "amount", "customer_id"]))
        return explore.big_order_share(explore.compare_day(prof, days[2]))

    assert share([500.0] + [10.0] * 9) == pytest.approx(1.0)  # tek büyük sipariş
    assert share([10.0] * 40) == pytest.approx(0.0)           # daha çok sipariş


def test_purchase_rhythm_of_a_regular_buyer():
    od = pd.DataFrame({"day": pd.date_range("2011-01-03", periods=6, freq="14D"), "customer_id": 1})
    r = explore.purchase_rhythm(od, 1)
    assert (r["days"], r["median"], r["cv"]) == (6, 14, 0)
