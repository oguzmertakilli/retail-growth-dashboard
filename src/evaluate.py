"""Walk-forward validation ve metrikler. Bütün modeller aynı fold'larda buradan geçer."""
from typing import Callable, Iterator

import pandas as pd

from src.config import FOLD_STARTS, HORIZON

Model = Callable[[pd.DataFrame, pd.DataFrame], pd.Series]


def folds(daily: pd.DataFrame, starts=FOLD_STARTS, horizon: int = HORIZON) -> Iterator[tuple[int, pd.DataFrame, pd.DataFrame]]:
    """(fold no, eğitim, test) üretir. Eğitim her zaman serinin başından test başlangıcına kadardır."""
    for i, start in enumerate(pd.to_datetime(starts), 1):
        train = daily.loc[:start - pd.Timedelta(days=1)]
        test = daily.loc[start:start + pd.Timedelta(days=horizon - 1)]
        if len(test) != horizon:
            raise ValueError(f"Fold {i}: {horizon} gün bekleniyordu, {len(test)} bulundu.")
        yield i, train, test


def walk_forward(daily: pd.DataFrame, models: dict[str, Model], **kwargs) -> pd.DataFrame:
    """Her model ve fold için tahmin üretir.

    Leakage önlemi: model test döneminin yalnızca takvimini (is_closed) görür, gerçekleşen satışı almaz.
    """
    parts = []
    for i, train, test in folds(daily, **kwargs):
        for name, model in models.items():
            forecast = model(train[["net_revenue", "is_closed"]].copy(), test[["is_closed"]].copy())
            if not forecast.index.equals(test.index):
                raise ValueError(f"{name}, fold {i}: tahmin günleri test günleriyle aynı değil.")
            parts.append(pd.DataFrame({
                "fold": i, "model": name, "actual": test["net_revenue"], "forecast": forecast, "is_closed": test["is_closed"]}))
    return pd.concat(parts).rename_axis("date").reset_index()


def metrics(g: pd.DataFrame) -> pd.Series:
    """Hata = tahmin - gerçek; artı bias fazla tahmin demektir. total_error bütün günleri, diğerleri açık günleri kapsar."""
    o = g[~g["is_closed"]]
    e = o["forecast"] - o["actual"]
    return pd.Series({
        "wape": e.abs().sum() / o["actual"].abs().sum(), "mae": e.abs().mean(), "rmse": (e ** 2).mean() ** .5, "bias": e.mean(),
        "actual_total": g["actual"].sum(), "forecast_total": g["forecast"].sum(),
        "total_error": g["forecast"].sum() / g["actual"].sum() - 1,
    })


def score(predictions: pd.DataFrame, by=("fold", "model")) -> pd.DataFrame:
    return predictions.groupby(list(by), sort=False)[["actual", "forecast", "is_closed"]].apply(metrics)


def total_range(forecast_total: float, errors: pd.Series) -> tuple[float, float]:
    """Dönem toplamının aralığı: gerçek = tahmin / (1 + hata), fold'ların en düşük ve en yüksek sonucu.

    n gözlemin uçları arasına yeni bir gözlemin düşme ihtimali (n - 1) / (n + 1); 8 fold için yaklaşık %78.
    """
    actual = forecast_total / (1 + errors)
    return float(actual.min()), float(actual.max())


def ratio_band(predictions: pd.DataFrame, level: int = 80) -> tuple[float, float]:
    """Açık günlerde gerçek / tahmin oranının alt ve üst sınırı. Günlük tahminle çarpılınca aralık olur."""
    o = predictions[~predictions["is_closed"]]
    if (o["forecast"] <= 0).any():
        raise ValueError("Oran aralığı için açık gün tahminleri pozitif olmalı.")
    ratio, tail = o["actual"] / o["forecast"], (1 - level / 100) / 2
    return float(ratio.quantile(tail)), float(ratio.quantile(1 - tail))


def leave_one_fold_out(predictions: pd.DataFrame, level: int = 80) -> pd.DataFrame:
    """Her fold'un coverage'ı, sınırlar yalnızca diğer fold'lardan hesaplanarak."""
    rows = {}
    for fold, g in predictions.groupby("fold"):
        low, high = ratio_band(predictions[predictions["fold"] != fold], level)
        o = g[~g["is_closed"]]
        inside = o["actual"].between(o["forecast"] * low, o["forecast"] * high)
        rows[fold] = {"low": low, "high": high, "days": len(o), "inside": int(inside.sum()),
                      "below": int((o["actual"] < o["forecast"] * low).sum()), "above": int((o["actual"] > o["forecast"] * high).sum())}
    return pd.DataFrame(rows).T.rename_axis("fold")
