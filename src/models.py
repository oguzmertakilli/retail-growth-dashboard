"""İstatistiksel modeller. Baseline'larla aynı imza: model(train, future) -> tahmin serisi."""
import warnings

import numpy as np
import pandas as pd
from scipy.stats import chi2
from statsmodels.tools.sm_exceptions import ConvergenceWarning
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX
from statsmodels.tsa.stattools import acf

from src.explore import jump_ratio

SEASON = 6          # cumartesi hariç haftalık açık gün sayısı
CAP = 2.5           # Aşama 1'deki sıçrama eşiği: aynı haftanın gününün 9 haftalık medyanının katı
LEVELS = (80, 95)   # prediction interval düzeyleri (%)
SATURDAY = 5


def cap_jumps(train: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Açık günlerde medyanın 2,5 katını aşan değerleri o sınıra çeker. Yalnızca eğitim verisini kullanır."""
    opened = train.loc[~train["is_closed"], "net_revenue"]
    ratio = jump_ratio(opened)
    high = ratio > CAP
    out = train.copy()
    out.loc[opened.index[high], "net_revenue"] = opened[high] / ratio[high] * CAP
    return out, int(high.sum())


def fill_closed(train: pd.DataFrame) -> pd.Series:
    """Cumartesileri çıkarır; diğer kapalı günleri önceki 4 haftadaki açık aynı günlerin medyanıyla doldurur."""
    known = train["net_revenue"].mask(train["is_closed"])
    s = known[train.index.day_of_week != SATURDAY].copy()
    for day in s.index[s.isna()]:
        s[day] = known.reindex([day - pd.Timedelta(weeks=k) for k in range(1, 5)]).median()
    if s.isna().any():
        raise ValueError(f"Doldurulamayan günler: {list(s.index[s.isna()].date)}")
    return s


class HoltWinters:
    """Haftalık döngülü (s=6, toplamalı) Holt-Winters. transform: 'ham', 'cap' veya 'log'."""

    def __init__(self, damped: bool, transform: str, paths: int = 2000, seed: int = 0, rescale: bool = True):
        self.damped, self.transform, self.paths, self.seed, self.rescale = damped, transform, paths, seed, rescale
        self.runs = []  # her fold için teşhis bilgisi

    def __call__(self, train: pd.DataFrame, future: pd.DataFrame) -> pd.Series:
        capped = 0
        if self.transform == "cap":
            train, capped = cap_jumps(train)
        y = fill_closed(train)
        log = self.transform == "log"
        # Ham sterlin ölçeğinde optimizasyon "yakınsadı" deyip en iyi noktaya ulaşmıyor. Seriyi kendi
        # ortalamasına bölmek modeli değiştirmez, yalnızca hesabı düzeltir. Logda gerek yok.
        scale = 1.0 if log or not self.rescale else y.mean()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            fit = ExponentialSmoothing(
                (np.log(y) if log else y / scale).to_numpy(), trend="add" if self.damped else None, damped_trend=self.damped,
                seasonal="add", seasonal_periods=SEASON, initialization_method="estimated").fit()
        steps = future.index[future.index.day_of_week != SATURDAY]
        back = np.exp if log else (lambda v: v * scale)
        sims = back(np.asarray(fit.simulate(len(steps), anchor="end", repetitions=self.paths, error="add",
                                            random_errors="bootstrap", rng=np.random.default_rng(self.seed))).reshape(len(steps), -1))
        opened = ~future.loc[steps, "is_closed"].to_numpy()

        def on_calendar(values) -> pd.Series:
            return pd.Series(np.where(opened, values, 0.0), index=steps).reindex(future.index, fill_value=0.0)

        bands = {f"{side}{lv}": on_calendar(np.percentile(sims, q, axis=1)) for lv in LEVELS
                 for side, q in (("low", (100 - lv) / 2), ("high", 100 - (100 - lv) / 2))}
        total = sims[opened].sum(axis=0)
        self.runs.append({
            "alpha": fit.params["smoothing_level"], "beta": fit.params["smoothing_trend"] if self.damped else np.nan,
            "gamma": fit.params["smoothing_seasonal"], "phi": fit.params["damping_trend"] if self.damped else np.nan,
            "sse": fit.sse * scale ** 2, "converged": bool(fit.mle_retvals.success), "message": str(fit.mle_retvals.message),
            "warnings": [str(w.message) for w in caught if issubclass(w.category, ConvergenceWarning)],
            "other_warnings": [str(w.message) for w in caught if not issubclass(w.category, ConvergenceWarning)],
            "resid": pd.Series(np.asarray(fit.resid) * scale, index=y.index), "filled": train["is_closed"].reindex(y.index),
            "capped": capped, "bands": pd.DataFrame(bands), "mean": on_calendar(sims.mean(axis=1)),
            "total": {f"{side}{lv}": np.percentile(total, q) for lv in LEVELS
                      for side, q in (("low", (100 - lv) / 2), ("high", 100 - (100 - lv) / 2))},
        })
        return on_calendar(back(np.asarray(fit.forecast(len(steps)))))


def holt_winters_grid() -> dict[str, HoltWinters]:
    """Önceden kararlaştırılan 6 varyant; başka arama yapılmaz."""
    return {f"{tn}, {fn}": HoltWinters(damped, tr) for damped, tn in ((False, "Trendsiz"), (True, "Damped"))
            for tr, fn in (("ham", "ham"), ("cap", "üst sınır"), ("log", "log"))}


# --- SARIMA / SARIMAX (Aşama 5) --------------------------------------------------
SARIMA_ORDERS = [(0, 1, 1), (1, 0, 1), (1, 1, 1)]  # hepsi x (0,1,1,6)
SEASONAL_ORDER = (0, 1, 1, SEASON)
# Sezon işaretleri: (başlangıç, bitiş) ay-gün. Tarihler veri görüldükten sonra seçildi.
SEASON_FLAGS = {
    "Eylül-ekim": (901, 1031), "1 Kasım-10 Aralık": (1101, 1210), "11-23 Aralık": (1211, 1223), "4-31 Ocak": (104, 131),
}


def fourier(index: pd.DatetimeIndex, k: int = 2) -> pd.DataFrame:
    """Yıllık Fourier terimleri. Yalnızca tarihe bakar."""
    t = 2 * np.pi * index.day_of_year.to_numpy() / 365.25
    return pd.DataFrame({f"{name}{i}": fn(i * t) for i in range(1, k + 1) for name, fn in (("sin", np.sin), ("cos", np.cos))}, index=index)


def season_flags(index: pd.DatetimeIndex) -> pd.DataFrame:
    """Sezon işaretleri (0/1). Yalnızca tarihe bakar; referans 1 Şubat - 31 Ağustos."""
    md = index.month * 100 + index.day
    return pd.DataFrame({name: ((md >= a) & (md <= b)).astype(float) for name, (a, b) in SEASON_FLAGS.items()}, index=index)


def ljung_box(resid: pd.Series, lag: int, params: int) -> float:
    """Eksik günleri atlamadan, yalnızca iki ucu da dolu çiftlerle Ljung-Box p değeri."""
    r = acf(resid, nlags=lag, missing="conservative")[1:]
    m = resid.notna().sum()
    q = m * (m + 2) * np.sum(r ** 2 / (m - np.arange(1, lag + 1)))
    return float(chi2.sf(q, lag - params))


class Sarimax:
    """SARIMA, isteğe bağlı takvim değişkenleriyle. Cumartesi çıkar, diğer kapalı günler eksik değer kalır."""

    def __init__(self, order: tuple, exog=None, paths: int = 2000, seed: int = 0):
        self.order, self.exog, self.paths, self.seed = order, exog, paths, seed
        self.runs = []

    def fit(self, train: pd.DataFrame):
        y = train["net_revenue"].mask(train["is_closed"])
        y = y[y.index.day_of_week != SATURDAY]
        scale = y.mean()
        x = None if self.exog is None else self.exog(y.index)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            res = SARIMAX((y / scale).to_numpy(), exog=None if x is None else x.to_numpy(),
                          order=self.order, seasonal_order=SEASONAL_ORDER).fit(disp=False, maxiter=500)
        burn = self.order[1] + SEASON
        resid = pd.Series(res.forecasts_error[0] * scale, index=y.index).where(y.notna()).iloc[burn:]
        params = self.order[0] + self.order[2] + 1
        names = list(res.model.param_names)
        if x is not None:
            names[:x.shape[1]] = x.columns
        return res, scale, {
            "params": pd.Series(res.params, index=names), "pvalues": pd.Series(res.pvalues, index=names), "scale": scale,
            "llf": res.llf, "converged": bool(res.mle_retvals["converged"]),
            "warnings": [f"{w.category.__name__}: {w.message}" for w in caught], "resid": resid,
            "acf": acf(resid, nlags=18, missing="conservative"), "lb": {lag: ljung_box(resid, lag, params) for lag in (12, 18)},
        }

    def __call__(self, train: pd.DataFrame, future: pd.DataFrame) -> pd.Series:
        res, scale, info = self.fit(train)
        # Eğitim testten bir gün önce biter; arada yalnızca cumartesi olabilir, o da seride yok.
        steps = future.index[future.index.day_of_week != SATURDAY]
        x = None if self.exog is None else self.exog(steps).to_numpy()
        opened = ~future.loc[steps, "is_closed"].to_numpy()
        fc = res.get_forecast(len(steps), exog=x)

        def on_calendar(values) -> pd.Series:
            return pd.Series(np.where(opened, np.asarray(values) * scale, 0.0), index=steps).reindex(future.index, fill_value=0.0)

        bands = {}
        for lv in LEVELS:
            ci = np.asarray(fc.conf_int(alpha=1 - lv / 100))
            bands[f"low{lv}"], bands[f"high{lv}"] = on_calendar(ci[:, 0]), on_calendar(ci[:, 1])
        sims = np.asarray(res.simulate(len(steps), anchor="end", repetitions=self.paths, exog=x,
                                       rng=np.random.default_rng(self.seed))).reshape(len(steps), -1)
        total = sims[opened].sum(axis=0) * scale
        info["bands"] = pd.DataFrame(bands)
        info["total"] = {f"{side}{lv}": np.percentile(total, q) for lv in LEVELS
                         for side, q in (("low", (100 - lv) / 2), ("high", 100 - (100 - lv) / 2))}
        self.runs.append(info)
        return on_calendar(fc.predicted_mean)


def order_name(order: tuple) -> str:
    return f"({','.join(map(str, order))})(0,1,1,6)"


def choose_order(train: pd.DataFrame) -> tuple[tuple, pd.DataFrame]:
    """SARIMAX'ın temel derecesini yalnızca eğitim residual'larıyla seçer (kural çalıştırmadan önce yazıldı)."""
    rows = []
    for order in SARIMA_ORDERS:
        info = Sarimax(order).fit(train)[2]
        rows.append({"order": order, "coefs": order[0] + order[2] + 1, "p12": info["lb"][12], "p18": info["lb"][18],
                     "acf1": info["acf"][1], "acf6": info["acf"][6], "converged": info["converged"]})
    t = pd.DataFrame(rows)
    t["worst"] = t[["p12", "p18"]].min(axis=1)
    ok = t[t["worst"] >= 0.05]
    best = ok.sort_values(["coefs", "worst"], ascending=[True, False]) if len(ok) else t.sort_values("worst", ascending=False)
    return best.iloc[0]["order"], t


def sarima_candidates(order: tuple) -> dict[str, Sarimax]:
    """Önceden kararlaştırılan 3 SARIMA ve 2 SARIMAX adayı."""
    return {**{f"SARIMA {order_name(o)}": Sarimax(o) for o in SARIMA_ORDERS},
            "X1: Fourier": Sarimax(order, fourier), "X2: sezon işaretleri": Sarimax(order, season_flags)}
