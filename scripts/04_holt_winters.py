"""Aşama 4: Holt-Winters varyantlarının walk-forward sonuçları.

Çıktılar: data/reports/holt_winters_raporu.md ve data/processed/backtest_holt_winters.parquet
Çalıştırma: .venv/bin/python scripts/04_holt_winters.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.tsa.stattools import acf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import evaluate, models  # noqa: E402
from src.baselines import BASELINES  # noqa: E402
from src.config import REPORTS_DIR, PROCESSED_DIR  # noqa: E402
from src.data import forecast_series  # noqa: E402
from src.report import gbp, n, pct, table  # noqa: E402

REPORT = REPORTS_DIR / "holt_winters_raporu.md"
B, C = list(BASELINES)[1:]
LAGS = (1, 6, 12, 18)


def dec(x, k=2) -> str:
    return "-" if pd.isna(x) else f"{x:.{k}f}".replace(".", ",")


def coverage(pred: pd.DataFrame, model: models.HoltWinters, name: str) -> pd.DataFrame:
    """Her fold için açık günlerde ve 42 günlük toplamda gerçek değer aralığın içinde mi?"""
    rows = []
    for (fold, g), run in zip(pred[pred.model == name].groupby("fold"), model.runs):
        g = g.set_index("date")
        o, b = g[~g.is_closed], run["bands"]
        row = {"fold": fold, "days": len(o)}
        for lv in models.LEVELS:
            low, high = b.loc[o.index, f"low{lv}"], b.loc[o.index, f"high{lv}"]
            row[f"in{lv}"] = ((o.actual >= low) & (o.actual <= high)).sum()
            row[f"total{lv}"] = run["total"][f"low{lv}"] <= g.actual.sum() <= run["total"][f"high{lv}"]
        rows.append({**row, "low80": run["total"]["low80"], "high80": run["total"]["high80"], "actual": g.actual.sum()})
    return pd.DataFrame(rows).set_index("fold")


def compute() -> dict:
    daily = forecast_series(pd.read_parquet(PROCESSED_DIR / "daily.parquet"))
    grid = models.holt_winters_grid()
    pred = evaluate.walk_forward(daily, grid)
    base = pd.read_parquet(PROCESSED_DIR / "backtest_baselines.parquet")
    old = {k: models.HoltWinters(m.damped, m.transform, rescale=False) for k, m in grid.items()}
    both = pd.concat([base, pred], ignore_index=True)
    return dict(daily=daily, grid=grid, pred=pred, score=evaluate.score(both), names=list(grid),
                pooled=evaluate.score(both, ["model"]), quiet=evaluate.score(both[both.fold > 1], ["model"]),
                unscaled=evaluate.score(evaluate.walk_forward(daily, old), ["model"])["wape"])


def write_report(r: dict) -> str:
    s, names, grid, pooled = r["score"], r["names"], r["grid"], r["pooled"]
    w, tot = s["wape"].unstack(), s["total_error"].unstack()
    out = ["# Holt-Winters raporu (Aşama 4)",
           "Bu dosyayı `scripts/04_holt_winters.py` üretir. Aynı 8 fold, aynı metrikler. Hata = tahmin - gerçek."]
    add = out.append

    add("## 1. Kurulum")
    add("- Cumartesiler eğitimden çıkar, hafta 6 gün (s=6). Diğer kapalı günler yalnızca eğitimde, önceki 4 haftanın açık aynı günlerinin medyanıyla doldurulur. Kapalı gün tahmini 0.\n"
        "- Altı varyant: trendsiz ve damped trend; her biri ham, üst sınırlı (eğitimde 9 haftalık medyanın 2,5 katı) ve log.\n"
        "- Haftalık döngü toplamalı. Yıllık mevsimsellik yok: iki tam yıl eğitim verisi yok.\n"
        "- Aralıklar modelin kendi hatalarından 2.000 simülasyonla.")

    add("## 2. WAPE, fold bazında")
    cols = [B, C] + names
    add(table(["Fold"] + cols, [[f] + [f"**{pct(v)}**" if m == row[cols].idxmin() else pct(v) for m, v in row[cols].items()] for f, row in w.iterrows()]
              + [["**Hepsi**"] + [f"**{pct(pooled.wape[m])}**" for m in cols], ["Fold 2-8"] + [pct(r["quiet"].wape[m]) for m in cols]]))
    add("### 42 günlük toplam ciro hatası")
    add(table(["Fold"] + cols, [[f] + [pct(v) for v in row[cols]] for f, row in tot.iterrows()]))
    add("### Bütün fold'lar, diğer metrikler")
    add(table(["Yöntem", "WAPE", "MAE", "RMSE", "Bias"], [[m, pct(pooled.wape[m]), gbp(pooled.mae[m]), gbp(pooled.rmse[m]), gbp(pooled.bias[m])] for m in cols]))

    add("## 3. Çıta")
    bar, one = pooled.wape[C], w.loc[1, C]
    ok = {m: (pooled.wape[m] < bar, w.loc[1, m] <= one, bar - pooled.wape[m] >= .01) for m in names}
    yes = lambda v: "evet" if v else "hayır"  # noqa: E731
    add(table(["Model", f"WAPE < {pct(bar)}", f"Fold 1 <= {pct(one)}", "(c)'den en az 1 puan iyi", "Çıtayı geçti"], [
        [m, f"{yes(v[0])} ({pct(pooled.wape[m])})", f"{yes(v[1])} ({pct(w.loc[1, m])})", f"{yes(v[2])} ({dec(100 * (bar - pooled.wape[m]), 1)} puan)", f"**{yes(all(v))}**"] for m, v in ok.items()]))
    passed = [m for m, v in ok.items() if all(v)]
    add(f"Çıtayı geçen: **{', '.join(passed) or 'yok'}**.")
    spread = pooled.wape[names]
    add(f"Altı model denedik; en iyisi ({spread.idxmin()}) biraz da şansla iyi görünebilir. En iyi ile en kötü arasındaki fark yalnızca {dec(100 * (spread.max() - spread.min()), 1)} puan. "
        f"Fold bazında en iyi varyant da değişiyor: {', '.join(f'fold {f}: {m}' for f, m in w[names].idxmin(axis=1).items())}.")

    add("## 4. Smoothing katsayıları ve convergence")
    add("Alpha seviyenin, beta eğimin, gamma haftalık düzenin yeni bilgiye verdiği ağırlık. Phi eğimin her adımda ne kadar kaldığı. Tabloda 8 fold'un en küçük ve en büyük değeri.")
    runs = {m: pd.DataFrame(grid[m].runs) for m in names}

    def span(x):
        return "-" if x.isna().all() else f"{dec(x.min())} - {dec(x.max())}"

    add(table(["Model", "Alpha", "Beta", "Gamma", "Phi", "Yakınsayan fold", "Convergence uyarısı", "Üst sınıra çekilen gün"], [
        [m, *(span(x[k]) for k in ("alpha", "beta", "gamma", "phi")), f"{x.converged.sum()} / {len(x)}", n(x.warnings.map(len).sum()), f"{x.capped.min()} - {x.capped.max()}"] for m, x in runs.items()]))
    add("**Bulunan sorun:** ham sterlin ölçeğinde optimizasyon uyarı vermeden \"yakınsadım\" diyor ama en iyi noktaya ulaşmıyordu. Seri kendi ortalamasına bölünerek düzeltildi; "
        "model aynı, yalnızca hesap doğru. Düzeltmenin gerekçesi test sonucu değil, eğitim hatasıdır.")
    add(table(["Model", "WAPE, düzeltmeden önce", "WAPE, sonra"], [[m, pct(r["unscaled"][m]), pct(pooled.wape[m])] for m in names]))

    add("## 5. Logdan geri dönüş")
    add("Log tahmininin üssünü almak ortalamayı değil medyanı verir. Sağa çarpık seride medyan ortalamadan küçüktür, bu yüzden toplam ciro eksik çıkar. "
        "\"Ortalama\" sütunu 2.000 simülasyonun ortalamasıdır; yalnızca kontrol, 7. model değildir.")
    rows = []
    for m in [x for x in names if grid[x].transform == "log"]:
        p = r["pred"][r["pred"].model == m].copy()
        p2 = p.assign(forecast=np.concatenate([run["mean"].to_numpy() for run in grid[m].runs]))
        a, b = evaluate.score(p, ["model"]).iloc[0], evaluate.score(p2, ["model"]).iloc[0]
        a2, b2 = (evaluate.score(x[x.fold > 1], ["model"]).iloc[0] for x in (p, p2))
        rows += [[m, "Düz geri dönüş (medyan)", pct(a.wape), pct(a.total_error), pct(a2.wape), pct(a2.total_error)],
                 [m, "Ortalama", pct(b.wape), pct(b.total_error), pct(b2.wape), pct(b2.total_error)]]
        r.setdefault("lift", {})[m] = p2.forecast.sum() / p.forecast.sum() - 1
    add(table(["Model", "Geri dönüş", "WAPE", "Toplam hata", "WAPE, Fold 2-8", "Toplam hata, Fold 2-8"], rows))
    add("Düzeltme tahmini şu kadar yükseltiyor: " + ", ".join(f"{m} {pct(v)}" for m, v in r["lift"].items()) + ".")

    add("## 6. Prediction interval ve coverage")
    add("Açık günlerde gerçek değerin aralığa düşme oranı ve 42 günlük toplamın aralıkta kaldığı fold sayısı.")
    cov = {m: coverage(r["pred"], grid[m], m) for m in names}
    rows = []
    for m, x in cov.items():
        q = x.loc[2:]
        rows.append([m] + [pct(x[f"in{lv}"].sum() / x.days.sum()) for lv in models.LEVELS] + [pct(x.loc[1, f"in{lv}"] / x.loc[1, "days"]) for lv in models.LEVELS]
                    + [pct(q[f"in{lv}"].sum() / q.days.sum()) for lv in models.LEVELS] + [f"{x.total80.sum()} / 8"])
    add(table(["Model", "%80, hepsi", "%95, hepsi", "%80, Fold 1", "%95, Fold 1", "%80, Fold 2-8", "%95, Fold 2-8", "Toplam %80 aralığında"], rows))

    add("## 7. Residual kontrolü")
    add("Son fold'un eğitim verisinde (en uzun). İyi bir modelden kalan hata rastgele olmalı: ACF sıfıra yakın, Ljung-Box p değeri 0,05'in üstünde. Lag 6 bir haftadır.")
    rows, r["resid_acf"] = [], {}
    for m in names:
        res = [run["resid"] for run in grid[m].runs]
        a = acf(res[-1], nlags=max(LAGS))
        r["resid_acf"][m] = a
        df = 4 if grid[m].damped else 2
        p = [acorr_ljungbox(x, lags=[12, 18], model_df=df)["lb_pvalue"].to_numpy() for x in res]
        rows.append([m, *(dec(a[i]) for i in LAGS), *(("<0,001" if v < .001 else dec(v, 3)) for v in p[-1]), f"{sum(v[0] >= .05 for v in p)} / 8"])
    r["band"] = 1.96 / len(res[-1]) ** .5
    add(table(["Model"] + [f"ACF {i}" for i in LAGS] + ["Ljung-Box p (12)", "Ljung-Box p (18)", "Rastgele görünen fold (lag 12)"], rows))
    add(f"ACF anlamlılık sınırı ±{dec(r['band'])}.")

    add("### Doldurulan günlerin etkisi")
    m = names[0]
    res = grid[m].runs[-1]["resid"]
    rows = []
    for y in (2010, 2011):
        first = res[f"{y}-01-04":f"{y}-01-14"]
        rows.append([f"4-14 Ocak {y}", len(first), gbp(first.mean()), f"{(first < 0).sum()} / {len(first)}"])
    add(f"Yılbaşı kapanışı aralık temposuyla dolduğu için model ocağa yüksek girer. {m}, eğitimdeki bir gün ilerisi hatası (gerçek - tahmin):")
    add(table(["Dönem", "Gün", "Ortalama hata", "Fazla tahmin edilen gün"], rows))
    return "\n\n".join(out) + "\n"


def main() -> None:
    r = compute()
    r["pred"].to_parquet(PROCESSED_DIR / "backtest_holt_winters.parquet", index=False)
    REPORT.write_text(write_report(r), encoding="utf-8")
    print(f"Yazıldı: {REPORT}")


if __name__ == "__main__":
    main()
