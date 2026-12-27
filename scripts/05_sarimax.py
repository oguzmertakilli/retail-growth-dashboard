"""Aşama 5: SARIMA ve SARIMAX adaylarının walk-forward sonuçları.

Çıktılar: data/reports/sarimax_raporu.md, data/processed/backtest_sarimax.parquet ve sarimax_runs.pkl
Çalıştırma: .venv/bin/python scripts/05_sarimax.py
"""
import importlib.util
import pickle
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from src import evaluate, models  # noqa: E402
from src.config import REPORTS_DIR, PROCESSED_DIR  # noqa: E402
from src.data import forecast_series  # noqa: E402
from src.report import gbp, n, pct, table  # noqa: E402

spec = importlib.util.spec_from_file_location("hw", HERE / "04_holt_winters.py")
hw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hw)
dec, coverage, C = hw.dec, hw.coverage, hw.C

REPORT = REPORTS_DIR / "sarimax_raporu.md"
CACHE = PROCESSED_DIR / "sarimax_runs.pkl"
HW = "Damped, ham"


def compute() -> dict:
    daily = forecast_series(pd.read_parquet(PROCESSED_DIR / "daily.parquet"))
    order, selection = models.choose_order(next(iter(evaluate.folds(daily)))[1])
    grid = models.sarima_candidates(order)
    pred = evaluate.walk_forward(daily, grid)
    old = pd.concat([pd.read_parquet(PROCESSED_DIR / f"backtest_{k}.parquet") for k in ("baselines", "holt_winters")])
    both = pd.concat([old, pred], ignore_index=True)
    last = list(evaluate.folds(daily))[-1][1]
    january = {}
    for name, m in {HW: models.HoltWinters(True, "ham"), **{k: models.Sarimax(g.order, g.exog) for k, g in grid.items()}}.items():
        if name == HW:
            m(last, daily.iloc[-42:][["is_closed"]])
            res = m.runs[0]["resid"]
        else:
            res = m.fit(last)[2]["resid"]
        january[name] = {y: res[f"{y}-01-04":f"{y}-01-14"].dropna() for y in (2010, 2011)}
    return dict(daily=daily, order=order, selection=selection, grid=grid, names=list(grid), pred=pred, score=evaluate.score(both),
                pooled=evaluate.score(both, ["model"]), quiet=evaluate.score(both[both.fold > 1], ["model"]), january=january)


def pv(v) -> str:
    return "<0,001" if v < .001 else dec(v, 3)


def write_report(r: dict) -> str:
    names, grid, pooled, quiet = r["names"], r["grid"], r["pooled"], r["quiet"]
    w, tot = r["score"]["wape"].unstack(), r["score"]["total_error"].unstack()
    cols = [C, HW] + names
    base = models.order_name(r["order"])
    out = ["# SARIMA ve SARIMAX raporu (Aşama 5)",
           "Bu dosyayı `scripts/05_sarimax.py` üretir. Aynı 8 fold, metrikler ve çıta. Hata = tahmin - gerçek."]
    add = out.append

    add("## 1. Kurulum")
    add("- Cumartesiler çıkar (s=6). Diğer kapalı günler doldurulmaz, eksik değer kalır. Ham seri, eğitim ortalamasına bölünmüş ölçek.\n"
        "- SARIMA: üç aday, hepsinin haftalık kısmı (0,1,1,6).\n"
        "- X1: yıllık Fourier terimleri, K=2. X2: sezon işaretleri (1 Eylül - 31 Ekim, 1 Kasım - 10 Aralık, 11-23 Aralık, 4-31 Ocak; referans 1 Şubat - 31 Ağustos).\n"
        "- Dışsal değişkenler yalnızca tarihten hesaplanır.")
    add("**Uyarı:** X2'nin tarihleri verinin tamamı görüldükten sonra seçildi. Test dönemleri de o verinin içinde, bu yüzden X2'nin sonucu olduğundan iyi görünebilir.")

    add("## 2. SARIMAX'ın temel derecesi")
    add("Yalnızca Fold 1'in eğitim verisiyle seçildi. Kural çalıştırmadan önce yazıldı: Ljung-Box p değeri 12 ve 18. lag'de en az 0,05 olanlardan en az katsayılısı. "
        "Fark dereceleri farklı olduğu için AIC karşılaştırılmadı.")
    add(table(["Aday", "Katsayı", "Ljung-Box p (12)", "Ljung-Box p (18)", "ACF 1", "ACF 6"], [
        [f"**{models.order_name(t.order)}**" if t.order == r["order"] else models.order_name(t.order), t.coefs, pv(t.p12), pv(t.p18), dec(t.acf1), dec(t.acf6)]
        for t in r["selection"].itertuples()]))
    add(f"Seçilen: **{base}**.")

    add("## 3. WAPE, fold bazında")
    add(table(["Fold"] + cols, [[f] + [f"**{pct(v)}**" if m == row[cols].idxmin() else pct(v) for m, v in row[cols].items()] for f, row in w.iterrows()]
              + [["**Hepsi**"] + [f"**{pct(pooled.wape[m])}**" for m in cols], ["Fold 1 hariç"] + [pct(quiet.wape[m]) for m in cols]]))
    add("### 42 günlük toplam ciro hatası")
    add(table(["Fold"] + cols, [[f] + [pct(v) for v in row[cols]] for f, row in tot.iterrows()]))
    add("### Bütün fold'lar, diğer metrikler")
    add(table(["Yöntem", "WAPE", "MAE", "RMSE", "Bias"], [[m, pct(pooled.wape[m]), gbp(pooled.mae[m]), gbp(pooled.rmse[m]), gbp(pooled.bias[m])] for m in cols]))
    p = r["pred"][~r["pred"].is_closed]
    neg = (p.forecast < 0).groupby(p.model, sort=False).sum()
    add("Açık günde eksi tahmin sayısı: " + ", ".join(f"{m} {n(v)}" for m, v in neg.items()) + ". Eksi tahminler düzeltilmedi.")

    add("## 4. Çıta")
    bar, one = pooled.wape[C], w.loc[1, C]
    r["ok"] = ok = {m: (pooled.wape[m] < bar, w.loc[1, m] <= one, bar - pooled.wape[m] >= .01) for m in names}
    yes = lambda v: "evet" if v else "hayır"  # noqa: E731
    add(table(["Model", f"WAPE < {pct(bar)}", f"Fold 1 <= {pct(one)}", "(c)'den en az 1 puan iyi", "Çıtayı geçti"], [
        [m, f"{yes(v[0])} ({pct(pooled.wape[m])})", f"{yes(v[1])} ({pct(w.loc[1, m])})", f"{yes(v[2])} ({dec(100 * (bar - pooled.wape[m]), 1)} puan)", f"**{yes(all(v))}**"] for m, v in ok.items()]))
    add(f"Çıtayı geçen: **{', '.join(m for m, v in ok.items() if all(v)) or 'yok'}**.")
    add(f"Aşama 4 ile birlikte {6 + len(names)} model denendi. Aynı 8 fold'a tekrar tekrar baktıkça en iyinin şansla iyi görünme ihtimali artar.")

    add("## 5. Convergence ve katsayılar")
    rows = []
    for m in names:
        runs = grid[m].runs
        P, V = (pd.DataFrame([x[k] for x in runs]) for k in ("params", "pvalues"))
        for c in [c for c in P if c.startswith(("ar.", "ma."))]:
            rows.append([m, c, f"{dec(P[c].min())} - {dec(P[c].max())}", f"{(V[c] < .05).sum()} / 8"])
    done = ", ".join(f"{m} {sum(x['converged'] for x in grid[m].runs)}/8" for m in names)
    add(f"Yakınsayan: {done}. Uyarı sayısı: {n(sum(len(x['warnings']) for m in names for x in grid[m].runs))}.")
    add(table(["Model", "Katsayı", "8 fold'da aralık", "Anlamlı fold (p < 0,05)"], rows))
    add("`ma.L1` günlük hatanın, `ma.S.L6` haftalık hatanın ağırlığı. `ma.S.L6` -1'e yakınsa haftalık düzen sabit demektir; sınırda p değerleri güvenilir değildir.")
    r["coefs"] = {}
    for m in names[-2:]:
        runs = grid[m].runs
        P = pd.DataFrame([x["params"] * x["scale"] for x in runs], index=range(1, 9))
        V = pd.DataFrame([x["pvalues"] for x in runs], index=range(1, 9))
        xs = [c for c in P if not c.startswith(("ar.", "ma.", "sigma2"))]
        r["coefs"][m] = P[xs], V[xs]
        add(f"### {m}: katsayılar fold'lar arasında ne kadar oynuyor?")
        add("Günlük sterlin etkisi. Yıldız: p < 0,05.")
        add(table(["Fold"] + xs, [[f] + [gbp(P.loc[f, c]) + ("*" if V.loc[f, c] < .05 else "") for c in xs] for f in P.index]))

    add("## 6. Residual kontrolü")
    add("ACF son fold'un eğitiminden. Ljung-Box, 0,05'in üstünde kalan fold sayısı.")
    add(table(["Model", "ACF 1", "ACF 6", "ACF 12", "ACF 18", "Ljung-Box p (12)", "Ljung-Box p (18)", "Geçen fold (12)", "Geçen fold (18)"], [
        [m, *(dec(grid[m].runs[-1]["acf"][i]) for i in (1, 6, 12, 18)), pv(grid[m].runs[-1]["lb"][12]), pv(grid[m].runs[-1]["lb"][18]),
         *(f"{sum(x['lb'][k] >= .05 for x in grid[m].runs)} / 8" for k in (12, 18))] for m in names]))
    add(f"ACF anlamlılık sınırı yaklaşık ±{dec(1.96 / grid[names[0]].runs[-1]['resid'].notna().sum() ** .5)}.")

    add("## 7. Coverage")
    r["cov"] = cov = {m: coverage(r["pred"], grid[m], m) for m in names}
    rows = []
    for m, x in cov.items():
        q = x.loc[2:]
        rows.append([m] + [pct(x[f"in{lv}"].sum() / x.days.sum()) for lv in models.LEVELS] + [pct(x.loc[1, f"in{lv}"] / x.loc[1, "days"]) for lv in models.LEVELS]
                    + [pct(q[f"in{lv}"].sum() / q.days.sum()) for lv in models.LEVELS] + [f"{x.total80.sum()} / 8", f"{x.total95.sum()} / 8"])
    add(table(["Model", "%80, hepsi", "%95, hepsi", "%80, Fold 1", "%95, Fold 1", "%80, Fold 2-8", "%95, Fold 2-8", "Toplam %80'de", "Toplam %95'te"], rows))

    add("## 8. Ocak şişmesi azaldı mı?")
    add("Son fold'un eğitiminde, 4-14 Ocak'taki bir gün ilerisi hatası (burada gerçek - tahmin; eksi, fazla tahmin demektir). Holt-Winters kapalı günleri dolduruyordu, SARIMA eksik bırakıyor.")
    add(table(["Model"] + [f"{y}, {k}" for y in (2010, 2011) for k in ("ortalama", "medyan", "fazla tahmin")], [
        [m, *(v for y in (2010, 2011) for v in (gbp(x[y].mean()), gbp(x[y].median()), f"{(x[y] < 0).sum()} / {len(x[y])}"))] for m, x in r["january"].items()]))
    add("On günlük ortalamayı tek bir sıçrayan gün çekebilir, medyan bu yüzden yanında. 2010 Ocak'ta modeller yalnızca birkaç haftalık veri görmüştür.")
    add("### Asıl sınav: Fold 1'in ocak tahmini")
    add("8 Aralık 2010'da durup 4-19 Ocak 2011'e bakınca (açık günler, burada tahmin - gerçek; artı, fazla tahmin demektir).")
    hw_pred = pd.read_parquet(PROCESSED_DIR / "backtest_holt_winters.parquet")
    f1 = pd.concat([hw_pred[hw_pred.model == HW], r["pred"]])
    f1 = f1[(f1.fold == 1) & ~f1.is_closed & (f1.date >= "2011-01-01")].groupby("model")[["actual", "forecast"]].mean().loc[[HW, *names]]
    r["f1_january"] = f1
    add(table(["Model", "Gerçek, günlük", "Tahmin, günlük", "Fark"],
              [[m, gbp(x.actual), gbp(x.forecast), gbp(x.forecast - x.actual)] for m, x in f1.iterrows()]))
    return "\n\n".join(out) + "\n"


def main() -> None:
    r = compute()
    report = write_report(r)
    r["pred"].to_parquet(PROCESSED_DIR / "backtest_sarimax.parquet", index=False)
    REPORT.write_text(report, encoding="utf-8")
    CACHE.write_bytes(pickle.dumps(r))
    print(f"Yazıldı: {REPORT}")


if __name__ == "__main__":
    main()
