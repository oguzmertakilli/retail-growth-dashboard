"""SARIMA ve SARIMAX testleri: elle kurulmuş örneklerle (gerçek veri değildir)."""
import numpy as np
import pandas as pd
import pytest
from statsmodels.stats.diagnostic import acorr_ljungbox

from src import evaluate, models
from src.config import FOLD_STARTS
from src.data import calendar
from tests.test_models import weekly

START = "2011-05-01"
CANDIDATES = models.sarima_candidates((0, 1, 1))


@pytest.fixture(scope="module")
def daily():
    return weekly(start="2010-03-01", noise=0.1)


def test_only_agreed_candidates():
    assert list(CANDIDATES) == ["SARIMA (0,1,1)(0,1,1,6)", "SARIMA (1,0,1)(0,1,1,6)", "SARIMA (1,1,1)(0,1,1,6)", "X1: Fourier", "X2: sezon işaretleri"]


@pytest.mark.parametrize("name", CANDIDATES)
def test_no_leakage_and_closed_days_are_zero(daily, name):
    """Test dönemindeki satışları bozmak ne tahmini ne aralığı değiştirmeli; SARIMAX dahil."""
    poisoned = daily.copy()
    poisoned.loc[START:, "net_revenue"] = 1e9
    out = []
    for d in (daily, poisoned):
        m = models.sarima_candidates((0, 1, 1))[name]
        out.append((evaluate.walk_forward(d, {name: m}, starts=[START]), m.runs[0]["bands"]))
    pd.testing.assert_series_equal(out[0][0]["forecast"], out[1][0]["forecast"])
    pd.testing.assert_frame_equal(out[0][1], out[1][1])
    p = out[0][0]
    assert (p.loc[p["is_closed"], "forecast"] == 0).all() and p.loc[~p["is_closed"], "forecast"].notna().all()


@pytest.mark.parametrize("exog", [models.fourier, models.season_flags])
@pytest.mark.parametrize("start", FOLD_STARTS)
def test_exogenous_values_depend_only_on_the_date(exog, start):
    """Bir günün değeri, serinin nerede başladığından veya bittiğinden bağımsız olmalı."""
    days = pd.date_range("2009-12-01", "2012-01-31")
    future = pd.date_range(start, periods=42)
    pd.testing.assert_frame_equal(exog(days).loc[future], exog(future), check_freq=False)


def test_season_flags_match_the_agreed_dates():
    x = models.season_flags(pd.date_range("2011-01-01", "2011-12-31"))
    want = {"Eylül-ekim": ("09-01", "10-31"), "1 Kasım-10 Aralık": ("11-01", "12-10"), "11-23 Aralık": ("12-11", "12-23"), "4-31 Ocak": ("01-04", "01-31")}
    for name, (a, b) in want.items():
        on = x.index[x[name] == 1]
        assert (on[0], on[-1]) == (pd.Timestamp(f"2011-{a}"), pd.Timestamp(f"2011-{b}")) and len(on) == (on[-1] - on[0]).days + 1
    assert x.sum(axis=1).max() == 1


def test_closed_days_stay_missing_not_filled(daily):
    info = models.Sarimax((0, 1, 1)).fit(daily.loc[:"2011-04-30"])[2]
    r, closed = info["resid"], calendar("2010-03-01", "2011-04-30")["is_closed"]
    assert (r.index.day_of_week != 5).all()
    assert r[closed.reindex(r.index)].isna().all() and r[~closed.reindex(r.index)].notna().all()


def test_ljung_box_matches_statsmodels_without_gaps():
    x = pd.Series(np.random.default_rng(1).standard_normal(300))
    assert models.ljung_box(x, 12, 2) == pytest.approx(acorr_ljungbox(x, lags=[12], model_df=2)["lb_pvalue"].iloc[0])


def test_base_order_choice_sees_only_the_given_training_data(daily):
    train = daily.loc[:"2011-04-30"]
    order, t = models.choose_order(train)
    assert order in models.SARIMA_ORDERS and len(t) == 3
