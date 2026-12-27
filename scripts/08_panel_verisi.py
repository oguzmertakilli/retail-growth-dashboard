"""Aşama 8B: panelin okuduğu küçük özet dosyaları app/data/ içine yazar. Bu dosyalar git'e girer.

Çalıştırma: .venv/bin/python scripts/08_panel_verisi.py (önce 01-07 ve 08_urun_ulke.py)
Müşteri numarası içeren hiçbir sütun yazılmaz; tests/test_app.py bunu ayrıca denetler.
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import baselines, customers as cu, evaluate, panel, products as pr  # noqa: E402
from src.config import REPORTS_DIR, PROCESSED_DIR  # noqa: E402
from src.data import customer_rows, forecast_series  # noqa: E402

OUT = ROOT / "app" / "data"
C, X2 = "c) Geçen yıl x oran", "X2: sezon işaretleri"
ROLE = {C: "main", X2: "alt"}


def load(name: str) -> pd.DataFrame:
    return pd.read_parquet(PROCESSED_DIR / f"{name}.parquet")


def reconciliation() -> pd.DataFrame:
    """Mutabakat tablosunu temizlik raporundan okur; ham veriye dokunmaz."""
    text = (REPORTS_DIR / "veri_kararlari.md").read_text(encoding="utf-8")
    lines = [x for x in text.split("## 2. Mutabakat")[1].split("\n\n")[1].splitlines() if x.startswith("|")]
    rows = [[c.strip().replace("**", "") for c in x.strip("|").split("|")] for x in lines]
    out = pd.DataFrame(rows[2:], columns=["step", "rows", "sales", "cancels", "net"])
    out["amount"] = [float(x.replace("£", "").replace(".", "").replace(",", ".")) for x in out.net]
    if abs(out.amount.iloc[:-1].sum() - out.amount.iloc[-1]) > .005:
        raise ValueError("Mutabakat adımları temiz ciroya ulaşmıyor.")
    return out


def trials(series: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Zaman makinesi: 8 geçmiş dönemin tahmini, geçen yılı ve gerçekleşeni. Aralık diğer 7 dönemin hatalarından gelir."""
    p = load("backtest_baselines").query("model == @C")
    errors = evaluate.score(p, ["fold"]).total_error
    rows, weeks = [], []
    for fold, train, _ in evaluate.folds(series):
        g = p[p.fold == fold].set_index("date")
        low, high = evaluate.total_range(g.forecast.sum(), errors.drop(fold))
        ratio, days = baselines.year_ratio(train)
        rows.append({"trial": fold, "start": g.index[0], "end": g.index[-1], "forecast": g.forecast.sum(), "low": low, "high": high, "ratio": ratio, "ratio_days": days, "actual": g.actual.sum()})
        w = pd.DataFrame({"forecast": g.forecast, "actual": g.actual, "last_year": series.net_revenue.reindex(g.index - baselines.YEAR).to_numpy(), "open_days": (~g.is_closed).astype(int)})
        w = w.groupby((g.index - g.index[0]).days // 7 + 1).sum()
        known = train.net_revenue.iloc[-56:]
        old = pd.DataFrame({"actual": known, "last_year": series.net_revenue.reindex(known.index - baselines.YEAR).to_numpy()})
        old = old.groupby((known.index - g.index[0]).days // 7 + 1).sum(min_count=7)
        weeks.append(pd.concat([old, w]).rename_axis("week").reset_index().assign(trial=fold))
    out = pd.concat(weeks)
    first = pd.DataFrame(rows).set_index("trial").start
    out["start"] = out.trial.map(first) + pd.to_timedelta(7 * (out.week - 1), unit="D")
    return pd.DataFrame(rows), out[["trial", "week", "start", "open_days", "last_year", "forecast", "actual"]]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    daily, totals, segments = load("daily"), load("forecast_totals").set_index("model"), load("segments")
    year = {w: daily.loc[a:b, "net_revenue"].sum() for w, (a, b) in cu.WINDOWS.items()}
    forecast = load("forecast_daily").assign(role=lambda x: x.model.map(ROLE))
    series = forecast_series(daily)
    ratio, ratio_days = baselines.year_ratio(series)
    # last_year: 364 gün önce gerçekleşen. base: tahminin çarptığı tutar; o gün kapalıysa çevresindeki açık günler (src/baselines.py).
    f = forecast[["date", "role", "week", "forecast", "low80", "high80", "is_closed"]].assign(last_year=series.net_revenue.reindex(forecast.date - baselines.YEAR).to_numpy())
    # O gün geçen yıl kapalıysa hesabın baktığı açık komşu günler (bir hafta öncesi ve sonrası).
    known = series.net_revenue[~series.is_closed]
    near = [[x for x in (d - baselines.YEAR - baselines.WEEK, d - baselines.YEAR + baselines.WEEK) if x in known.index] if r == "main" and not c and d - baselines.YEAR not in known.index else [] for d, r, c in zip(f.date, f.role, f.is_closed)]
    f["borrowed_from"] = [" ".join(f"{x:%Y-%m-%d}" for x in v) for v in near]
    f["base"] = (f.forecast / ratio).where(f.role == "main")
    trial, trial_weeks = trials(series)
    weeks = load("forecast_weekly").assign(role=lambda x: x.model.map(ROLE))
    weeks = weeks.pivot(index=["week", "start", "end", "open_days"], columns="role", values="forecast").reset_index()
    weeks = weeks.merge(f[f.role == "main"].groupby("week")[["last_year", "base"]].sum().reset_index())
    trans = load("segment_transitions")[["from", "to", "customers", "lost"]]
    cohorts = load("cohorts").query("age <= 12")[["cohort", "age", "size", "retention", "month"]]
    comp, products, countries = load("model_comparison"), load("products"), load("countries")
    keep = ["name", "actual", "expected", "gap", "status", "top1_share", "single_customer"]
    top = products[products.status == pr.ALARM].sort_values("gap").head(10)
    # Tek müşteri etkisi filtreyle yeniden hesaplanamaz; son 12 hafta için sabit durur.
    facts = pd.concat([countries.assign(kind="country", key=countries["name"]), products.assign(kind="product", key=products.code)])
    facts = facts[facts.status != pr.SMALL][["kind", "key", *keep[1:]]]

    # Kişi düzeyindeki dosyalardan yalnızca sayı ve toplam alınır.
    back = pd.read_csv(PROCESSED_DIR / "geri_kazanma_listesi.csv", usecols=["priority", "days_since", "best_year_revenue"]).query("priority == 1")
    tx = load("transactions")
    named = tx[tx.customer_id.notna()]
    second, _ = cu.second_order_within(customer_rows(tx), "2010-01-01", "2010-11-30")
    by_year = {w: named[named.day.between(a, b)].amount.sum() for w, (a, b) in cu.WINDOWS.items()}
    risk = segments[(segments.year == 2) & (segments.segment == cu.AT_RISK)].iloc[0]
    champions = trans[trans["from"] == cu.CHAMPION].set_index("to").customers
    te = load("backtest_baselines").query("model == @C").groupby("fold")[["forecast", "actual"]].sum()
    te = te.forecast / te.actual - 1
    period = pr.period(daily.index[-1])
    alarm, new = products[products.status == pr.ALARM], products[products.status == pr.NEW]
    y2010 = load("cohorts").query("'2010-01' <= cohort <= '2010-11' and age == 1")
    rec, main_ = reconciliation(), totals.loc[C]

    summary = {
        "data_end": f"{daily.index[-1]:%Y-%m-%d}", "last_12_months": year[2], "previous_12_months": year[1], "change": year[2] / year[1] - 1,
        "named_change": by_year[2] / by_year[1] - 1, "unnamed_share": 1 - by_year[2] / year[2], "unnamed_change": (year[2] - by_year[2]) / (year[1] - by_year[1]) - 1,
        "forecast": main_.forecast, "low": main_.low, "high": main_.high, "forecast_last_year": main_.last_year, "forecast_change": main_.change,
        "alt_forecast": totals.forecast[X2], "alt_low": totals.low[X2], "alt_high": totals.high[X2], "ratio": ratio, "ratio_days": ratio_days, "forecast_start": f"{main_.start:%Y-%m-%d}", "forecast_end": f"{main_.end:%Y-%m-%d}",
        "risk_customers": int(risk.customers), "risk_revenue": risk.revenue, "winback_customers": len(back), "winback_revenue": back.best_year_revenue.sum(),
        "champions": int(champions.sum()), "champions_stay": int(champions[cu.CHAMPION]), "lost": int(trans.lost.sum()), "second_order_year": second, "retention_month1": y2010.active.sum() / y2010["size"].sum(),
        "trial_periods": len(te), "trials_within_10": int((te.abs() < .1).sum()), "trial_worst_low": te.min(), "trial_worst_high": te.max(), "trial_new_year": te[1],
        "daily_error": comp.set_index("model").wape[C], "dec23": float(f[(f.role == "main") & (f.date == "2011-12-23")].forecast.iloc[0]),
        "dec23_past": [float(daily.net_revenue[d]) for d in ("2009-12-23", "2010-12-23")],
        "alarm_start": f"{period[0]:%Y-%m-%d}", "alarm_end": f"{period[1]:%Y-%m-%d}", "alarm_growth": float(countries.actual.sum() / countries.last_year.sum() - 1),
        "new_products": len(new), "new_share": new.actual.sum() / products.actual.sum(), "none_products": int((products.status == pr.NONE).sum()),
        "earlier_known": int(alarm.earlier_change.notna().sum()), "earlier_falling": int((alarm.earlier_change < 0).sum()),
        "limits": {"product": pr.LIMITS["stock_code"], "country": pr.LIMITS["country"]},
    }
    if products[products.status == pr.NONE].gap.min() < top.gap.max():
        raise ValueError("Satışı duran bir ürün ilk 10 kayba giriyor; 'Önce bunlara bak' listesine eklenmeli.")
    for name, frame in {"forecast": f, "trials": trial, "trial_weeks": trial_weeks,  "forecast_weeks": weeks, "segments": segments.drop(columns="orders"), "transitions": trans,
                        "cohorts": cohorts, "natural_return": load("natural_return"), **{f"country_{k}": load(f"country_{k}") for k in ("segments", "transitions", "natural_return", "totals")}, "concentration": load("concentration"), "facts": facts, "models": comp, "reconciliation": rec}.items():
        numbers = frame.select_dtypes("float").columns
        frame.assign(**{c: frame[c].round(4 if frame[c].abs().max() > 100 else 8) for c in numbers}).to_csv(OUT / f"{name}.csv", index=False, date_format="%Y-%m-%d")
    names = pr.names(tx)
    double = names.duplicated(keep=False)
    codes = pd.Index(sorted(tx.stock_code[tx.line_type != "discount"].unique()), name="product")
    label = names.where(~double, names + " (" + names.index + ")").reindex(codes)
    label = label.fillna(pd.Series("Adı bilinmeyen ürün (" + codes + ")", index=codes)).rename("name")
    label.to_frame().assign(first_sale=pr.first_sale(tx, "stock_code").reindex(codes)).to_csv(OUT / "product_names.csv", date_format="%Y-%m-%d")
    for name, by_product in (("week_country", False), ("week_product", True)):
        x = panel.aggregate(tx, by_product)
        x = x.astype({c: "category" for c in ("country", "product") if c in x} | {"piece": "int16", "orders": "int32"})
        x.to_parquet(OUT / f"{name}.parquet", index=False, compression="zstd")
    for old in ("products", "countries", "weekly", "history"):
        (OUT / f"{old}.csv").unlink(missing_ok=True)
    summary = {k: round(v, 8 if abs(v) < 100 else 4) if isinstance(v, float) else v for k, v in summary.items()}
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print(f"Yazıldı: {OUT} ({sum(x.stat().st_size for x in OUT.iterdir()) / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
