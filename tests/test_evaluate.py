"""Walk-forward ve baseline testleri: elle kurulmuş örneklerle (gerçek veri değildir)."""
import numpy as np
import pandas as pd
import pytest

from src import baselines, evaluate
from src.config import FOLD_STARTS, HORIZON
from src.data import calendar


def series(start="2009-12-01", end="2011-12-08", seed=0):
    d = calendar(start, end)
    noise = np.random.default_rng(seed).uniform(50, 150, len(d))
    return d.assign(net_revenue=np.where(d["is_closed"], 0.0, noise))


def test_folds_match_the_agreed_plan():
    out = list(evaluate.folds(series()))
    tests = [t for _, _, t in out]
    assert len(out) == 8 and all(len(t) == HORIZON == 42 for t in tests)
    assert (tests[0].index[0], tests[0].index[-1]) == (pd.Timestamp("2010-12-09"), pd.Timestamp("2011-01-19"))
    assert (tests[1].index[0], tests[-1].index[-1]) == (pd.Timestamp("2011-02-18"), pd.Timestamp("2011-12-08"))
    assert all(b.index[0] - a.index[-1] == pd.Timedelta(days=1) for a, b in zip(tests[1:], tests[2:]))  # art arda
    assert not pd.Index(np.concatenate([t.index for t in tests])).has_duplicates


def test_train_expands_and_ends_the_day_before_test():
    out = list(evaluate.folds(series()))
    assert all(tr.index[-1] == te.index[0] - pd.Timedelta(days=1) for _, tr, te in out)
    assert all(tr.index[0] == pd.Timestamp("2009-12-01") for _, tr, _ in out)
    assert np.all(np.diff([len(tr) for _, tr, _ in out]) > 0)


@pytest.mark.parametrize("name", baselines.BASELINES)
@pytest.mark.parametrize("start", FOLD_STARTS)
def test_no_leakage_future_sales_do_not_change_the_forecast(name, start):
    """Test başlangıcından sonraki bütün satışları bozarız; tahmin kuruşu kuruşuna aynı kalmalı."""
    daily, model = series(), {name: baselines.BASELINES[name]}
    poisoned = daily.copy()
    poisoned.loc[start:, "net_revenue"] = 1e9
    a, b = (evaluate.walk_forward(x, model, starts=[start])["forecast"] for x in (daily, poisoned))
    pd.testing.assert_series_equal(a, b)


def test_models_only_receive_the_calendar_of_the_test_period():
    seen = []

    def spy(train, future):
        seen.append((train.index[-1], list(future.columns), future.index[0]))
        return pd.Series(0.0, index=future.index)

    evaluate.walk_forward(series(), {"spy": spy})
    assert all(cols == ["is_closed"] and last < first for last, cols, first in seen)


@pytest.mark.parametrize("model", baselines.BASELINES.values())
def test_closed_days_are_forecast_as_zero(model):
    daily = series()
    p = evaluate.walk_forward(daily, {"m": model})
    assert (p.loc[p["is_closed"], "forecast"] == 0).all() and (p.loc[~p["is_closed"], "forecast"] > 0).all()


def test_last_week_repeats_and_skips_closed_days():
    d = series(end="2011-05-02")  # 2 Mayıs 2011 pazartesi, tatil
    f = baselines.last_week(d, calendar("2011-05-03", "2011-05-16")[["is_closed"]])
    assert f["2011-05-03"] == f["2011-05-10"] == d.net_revenue["2011-04-26"]
    assert f["2011-05-09"] == d.net_revenue["2011-04-18"]  # 25 Nisan ve 2 Mayıs kapalıydı


def test_four_week_median_ignores_a_single_spike():
    d = series(end="2011-03-17").assign(net_revenue=lambda x: np.where(x.is_closed, 0.0, 100.0))
    d.loc["2011-03-15", "net_revenue"] = 9999.0
    future = calendar("2011-03-18", "2011-03-24")[["is_closed"]]
    assert baselines.four_week_median(d, future)["2011-03-22"] == 100.0
    assert baselines.last_week(d, future)["2011-03-22"] == 9999.0


def test_last_year_scales_and_fills_days_closed_last_year():
    d = series(end="2010-12-08").assign(net_revenue=lambda x: np.where(x.is_closed, 0.0, 100.0))
    d.loc["2010-11-30":, "net_revenue"] *= 2.0
    ratio, days = baselines.year_ratio(d)
    assert days == 9 and ratio == pytest.approx(2.0, rel=0.2)
    f = baselines.last_year(d, calendar("2010-12-09", "2011-01-19")[["is_closed"]])
    assert f["2010-12-10"] == pytest.approx(100 * ratio)
    assert f["2010-12-23"] == pytest.approx(100 * ratio)  # 24 Aralık 2009 kapalıydı, 17 Aralık kullanılır


def test_metrics_use_open_days_only():
    g = pd.DataFrame({"actual": [100.0, 300.0, 0.0], "forecast": [150.0, 200.0, 0.0], "is_closed": [False, False, True]})
    m = evaluate.metrics(g)
    assert (m["mae"], m["bias"], m["wape"]) == (75.0, -25.0, pytest.approx(150 / 400))
    assert m["rmse"] == pytest.approx(((2500 + 10000) / 2) ** .5) and m["total_error"] == pytest.approx(-50 / 400)
