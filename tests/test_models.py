"""Holt-Winters hazırlık ve leakage testleri: elle kurulmuş örneklerle (gerçek veri değildir)."""
import numpy as np
import pandas as pd
import pytest

from src import evaluate, models
from src.data import calendar

PATTERN = {0: 300.0, 1: 320.0, 2: 310.0, 3: 350.0, 4: 280.0, 6: 150.0}


def weekly(start="2010-06-01", end="2011-06-30", noise=0.0):
    d = calendar(start, end)
    base = pd.Series(d.index.day_of_week, index=d.index).map(PATTERN).fillna(0.0)
    wiggle = 1 + noise * np.random.default_rng(0).standard_normal(len(d))
    return d.assign(net_revenue=(base * wiggle).where(~d["is_closed"], 0.0))


def test_fill_drops_saturdays_and_uses_only_earlier_weeks():
    d = weekly()
    d.loc["2011-04-15", "net_revenue"] = 10.0    # 22 Nisan 2011 (Good Friday) öncesi
    d.loc["2011-05-06":, "net_revenue"] = 9e9    # sonrası sonucu etkilememeli
    s = models.fill_closed(d)
    assert (s.index.day_of_week != 5).all() and s.notna().all()
    assert s["2011-04-22"] == 280.0              # 10, 280, 280, 280 medyanı
    assert s["2011-04-21"] == d.net_revenue["2011-04-21"]


def test_cap_touches_only_the_jump_and_leaves_input_alone():
    d = weekly()
    d.loc["2011-03-15", "net_revenue"] = 5000.0
    out, count = models.cap_jumps(d)
    assert count == 1 and out.net_revenue["2011-03-15"] == pytest.approx(2.5 * 320.0)
    assert d.net_revenue["2011-03-15"] == 5000.0
    assert out.drop(pd.Timestamp("2011-03-15")).equals(d.drop(pd.Timestamp("2011-03-15")))


def test_six_variants_only():
    assert len(models.holt_winters_grid()) == 6


@pytest.mark.parametrize("name", models.holt_winters_grid())
def test_recovers_weekly_pattern_zero_when_closed_and_no_leakage(name):
    d = weekly(noise=0.02)
    poisoned = d.copy()
    poisoned.loc["2011-05-01":, "net_revenue"] = 1e9
    runs = [evaluate.walk_forward(x, {name: models.holt_winters_grid()[name]}, starts=["2011-05-01"]) for x in (d, poisoned)]
    pd.testing.assert_series_equal(runs[0]["forecast"], runs[1]["forecast"])
    p = runs[0].set_index("date")
    assert (p.loc[p.is_closed, "forecast"] == 0).all()
    want = pd.Series(p.index.day_of_week, index=p.index).map(PATTERN)[~p.is_closed]
    assert np.allclose(p.loc[~p.is_closed, "forecast"], want, rtol=0.05)


def test_intervals_are_ordered_and_zero_on_closed_days():
    d, m = weekly(noise=0.1), models.HoltWinters(False, "log")
    evaluate.walk_forward(d, {"m": m}, starts=["2011-05-01"])
    b, closed = m.runs[0]["bands"], d.loc["2011-05-01":"2011-06-11", "is_closed"]
    assert (b.low95 <= b.low80).all() and (b.low80 <= b.high80).all() and (b.high80 <= b.high95).all()
    assert (b[closed] == 0).all().all()


@pytest.mark.parametrize("damped", [False, True])
def test_forecast_does_not_depend_on_currency_unit(damped):
    """Ciroyu kuruş ya da bin sterlin yazmak tahmini değiştirmemeli; ham ölçekte optimizasyon bunu bozuyordu."""
    d = weekly(noise=0.3)
    a, b = (evaluate.walk_forward(d.assign(net_revenue=d.net_revenue * k), {"m": models.HoltWinters(damped, "ham")},
                                  starts=["2011-05-01"])["forecast"] / k for k in (1, 1000))
    assert np.allclose(a, b, rtol=1e-3)
