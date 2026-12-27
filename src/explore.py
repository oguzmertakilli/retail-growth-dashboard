"""Keşif hesapları: trend, haftalık döngü, sıçrayan günler, müşteri yoğunluğu, durağanlık."""
import warnings

import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import acf, adfuller, kpss, pacf


def jump_ratio(s: pd.Series) -> pd.Series:
    """Her günü, aynı haftanın gününün çevresindeki 9 haftalık medyana böler."""
    return s / s.groupby(s.index.day_of_week).transform(lambda x: x.rolling(9, center=True, min_periods=5).median())


def full_weeks(net: pd.Series) -> pd.Series:
    """Pazartesi-pazar haftalık toplam; baştaki ve sondaki eksik haftalar atılır. Etiket haftanın pazarıdır."""
    weekly = net.resample("W-SUN").agg(["sum", "size"])
    return weekly.loc[weekly["size"] == 7, "sum"]


def year_over_year(weekly: pd.Series) -> pd.DataFrame:
    """Her haftayı 52 hafta öncesiyle karşılaştırır (haftanın günleri hizalı kalır)."""
    out = pd.DataFrame({"previous": weekly.shift(52), "current": weekly}).dropna()
    return out.assign(change=out["current"] / out["previous"].where(out["previous"] > 0) - 1)


def orders(tx: pd.DataFrame) -> pd.DataFrame:
    """Sipariş = satış faturası; aynı gün geri alınan satırlar hariç."""
    s = tx[(tx["line_type"] == "sale") & ~tx["is_reversal"]]
    return s.groupby(["day", "invoice"], as_index=False).agg(
        amount=("amount", "sum"), customer_id=("customer_id", "first"), country=("country", "first"))


def day_profile(od: pd.DataFrame) -> pd.DataFrame:
    """Gün başına sipariş yapısı. rest: en büyük 5 sipariş dışındaki satış."""
    g = od.groupby("day")["amount"]
    out = pd.DataFrame({
        "gross": g.sum(), "orders": g.size(), "customers": od.groupby("day")["customer_id"].nunique(),
        "median_order": g.median(), "top1": g.max(), "top5": g.apply(lambda x: x.nlargest(5).sum()),
    })
    return out.assign(rest=out["gross"] - out["top5"], top1_share=out["top1"] / out["gross"], top5_share=out["top5"] / out["gross"])


def compare_day(profile: pd.DataFrame, day, weeks: int = 4) -> pd.DataFrame:
    """Günü, aynı haftanın gününün önceki ve sonraki `weeks` haftadaki medyanıyla karşılaştırır."""
    day = pd.Timestamp(day)
    gap = np.abs((profile.index - day).days)
    near = profile[(profile.index.day_of_week == day.day_of_week) & (gap > 0) & (gap <= 7 * weeks)]
    return pd.DataFrame({"day": profile.loc[day], "normal": near.median()}).assign(ratio=lambda x: x["day"] / x["normal"])


def big_order_share(cmp: pd.DataFrame) -> float:
    """Normalin üstündeki satışın ne kadarı en büyük 5 siparişten geliyor?"""
    extra = cmp["day"] - cmp["normal"]
    return extra["top5"] / extra["gross"]


def purchase_rhythm(od: pd.DataFrame, customer) -> dict:
    """Alım günleri arasındaki boşluklar. cv = std/ortalama: 0'a yakın düzenli, 1 civarı rastgele."""
    days = pd.Series(sorted(od.loc[od["customer_id"] == customer, "day"].unique()))
    gaps = days.diff().dt.days.dropna()
    return {"days": len(days), "median": gaps.median(), "q1": gaps.quantile(.25), "q3": gaps.quantile(.75), "cv": gaps.std() / gaps.mean()}


def stationarity(s: pd.Series, lags=(7, 14, 21)) -> dict:
    """ADF ve KPSS (sabitli) ile seçili lag'lerde ACF/PACF. KPSS p değeri tablo dışındaysa 0,01 veya 0,10'da kesilir."""
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*p-value.*")  # tablo sınırı; raporda belirtiliyor
        a, k = adfuller(s, autolag="AIC", result_object=False), kpss(s, regression="c", nlags="auto", result_object=False)
    r, p = acf(s, nlags=max(lags)), pacf(s, nlags=max(lags), method="ywm")
    return {"n": len(s), "adf_p": a[1], "adf_lags": a[2], "kpss_p": k[1], "band": 1.96 / len(s) ** .5,
            "acf": {i: r[i] for i in lags}, "pacf": {i: p[i] for i in lags}, "acf_all": r}
