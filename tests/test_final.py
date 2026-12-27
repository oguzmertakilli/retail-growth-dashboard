"""Nihai tahmin ve aralık testleri: elle kurulmuş örneklerle (gerçek veri değildir)."""
import numpy as np
import pandas as pd
import pytest

from src import baselines, evaluate
from src.data import calendar
from tests.test_evaluate import series


def preds(ratios: dict[int, list[float]]) -> pd.DataFrame:
    return pd.concat([pd.DataFrame({"fold": f, "forecast": 100.0, "actual": 100 * np.array(r), "is_closed": False}) for f, r in ratios.items()])


def test_total_range_inverts_the_error_definition():
    low, high = evaluate.total_range(1000.0, pd.Series([0.25, -0.2, 0.0]))
    assert (low, high) == (pytest.approx(800), pytest.approx(1250))  # %25 fazla tahmin -> gerçek daha düşük


def test_ratio_band_ignores_closed_days_and_rejects_nonpositive_forecasts():
    p = preds({1: list(np.linspace(0.5, 1.5, 11))})
    closed = pd.DataFrame({"fold": [1], "forecast": [0.0], "actual": [0.0], "is_closed": [True]})
    assert evaluate.ratio_band(pd.concat([p, closed])) == (pytest.approx(0.6), pytest.approx(1.4))
    with pytest.raises(ValueError):
        evaluate.ratio_band(p.assign(forecast=0.0))


def test_leave_one_fold_out_does_not_use_the_tested_fold():
    calm = [0.9, 1.0, 1.1]
    out = evaluate.leave_one_fold_out(preds({1: calm, 2: calm, 3: [5.0, 6.0, 7.0]}))
    assert out.inside[3] == 0 and out.above[3] == 3 and out.high[3] < 1.11
    assert (out.inside + out.below + out.above == out.days).all()


def test_final_period_is_complete_and_has_no_empty_open_day():
    d = series()
    future = calendar("2011-12-09", "2012-01-19")
    f = baselines.last_year(d, future)
    assert len(f) == 42 and (~future.is_closed).sum() == 27
    assert (f[future.is_closed] == 0).all() and (f[~future.is_closed] > 0).all()
    assert f["2011-12-23"] == pytest.approx(d.net_revenue["2010-12-17"] * baselines.year_ratio(d)[0])  # 24 ve 31 Aralık 2010 kapalı


def test_day_closed_last_year_uses_the_average_of_both_neighbours():
    d = series(end="2011-03-31")
    f = baselines.last_year(d, calendar("2011-04-01", "2011-04-04"))
    pair = d.net_revenue[["2010-03-26", "2010-04-09"]].mean()  # 2 Nisan 2010 tatildi
    assert f["2011-04-01"] == pytest.approx(pair * baselines.year_ratio(d)[0])
