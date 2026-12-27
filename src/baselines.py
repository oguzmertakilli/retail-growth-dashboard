"""Baseline tahminler.

Ortak imza: model(train, future) -> tahmin serisi
- train: test başlangıcından önceki günler (net_revenue, is_closed)
- future: test günlerinin takvimi (yalnızca is_closed); satış bilgisi içermez
"""
import pandas as pd

WEEK, YEAR = pd.Timedelta(days=7), pd.Timedelta(days=364)  # 364 gün = 52 tam hafta, haftanın günü aynı kalır
RECENT_DAYS = 28


def _finish(values: list[float], future: pd.DataFrame) -> pd.Series:
    """Kapalı günlere 0 yazar; açık günlerde boş tahmin kalmışsa durur."""
    out = pd.Series(values, index=future.index, dtype=float).mask(future["is_closed"], 0.0)
    if out.isna().any():
        raise ValueError(f"Tahmin üretilemeyen açık günler: {list(out.index[out.isna()].date)}")
    return out


def _open(train: pd.DataFrame) -> pd.Series:
    return train.loc[~train["is_closed"], "net_revenue"]


def last_week(train: pd.DataFrame, future: pd.DataFrame) -> pd.Series:
    """(a) Her gün için, eğitimdeki son açık aynı gün. Son hafta 6 hafta boyunca tekrarlanır."""
    known = _open(train)
    last = known.groupby(known.index.day_of_week).last()
    return _finish([last.get(d, float("nan")) for d in future.index.day_of_week], future)


def four_week_median(train: pd.DataFrame, future: pd.DataFrame) -> pd.Series:
    """(b) Son 4 haftadaki açık aynı günlerin medyanı."""
    known = _open(train.loc[train.index[-1] - 4 * WEEK + pd.Timedelta(days=1):])
    median = known.groupby(known.index.day_of_week).median()
    return _finish([median.get(d, float("nan")) for d in future.index.day_of_week], future)


def year_ratio(train: pd.DataFrame) -> tuple[float, int]:
    """Son 28 günün, 364 gün öncesine oranı. (oran, karşılaştırılabilen gün sayısı) döner."""
    recent = train["net_revenue"].iloc[-RECENT_DAYS:]
    before = train["net_revenue"].reindex(recent.index - YEAR)
    ok = before.notna().to_numpy()
    if ok.sum() < 7 or before[ok].sum() <= 0:
        return 1.0, int(ok.sum())
    return recent[ok].sum() / before[ok].sum(), int(ok.sum())


def last_year(train: pd.DataFrame, future: pd.DataFrame) -> pd.Series:
    """(c) 364 gün önceki gün, son 28 günün yıllık oranıyla ölçeklenir.

    O gün geçen yıl kapalıysa bir hafta öncesi ve sonrasındaki açık aynı günlerin ortalaması alınır.
    """
    known, ratio = _open(train), year_ratio(train)[0]
    values = []
    for day in future.index - YEAR:
        if day in known.index:
            values.append(known[day] * ratio)
        else:
            values.append(known.reindex([day - WEEK, day + WEEK]).mean() * ratio)
    return _finish(values, future)


BASELINES = {
    "a) Geçen hafta": last_week,
    "b) 4 hafta medyanı": four_week_median,
    "c) Geçen yıl x oran": last_year,
}
