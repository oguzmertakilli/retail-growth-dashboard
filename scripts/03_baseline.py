"""Aşama 3: baseline'ların walk-forward sonuçları.

Çıktılar: data/reports/baseline_raporu.md ve data/processed/backtest_baselines.parquet
Çalıştırma: .venv/bin/python scripts/03_baseline.py
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import baselines, evaluate  # noqa: E402
from src.config import REPORTS_DIR, PROCESSED_DIR  # noqa: E402
from src.data import forecast_series  # noqa: E402
from src.report import gbp, n, pct, table  # noqa: E402

REPORT = REPORTS_DIR / "baseline_raporu.md"
NAMES = list(baselines.BASELINES)


def compute() -> dict:
    daily = forecast_series(pd.read_parquet(PROCESSED_DIR / "daily.parquet"))
    pred = evaluate.walk_forward(daily, baselines.BASELINES)

    def unscaled(train, future):
        """(c)'nin oransız hali: yalnızca oranın katkısını ölçmek için."""
        return baselines.last_year(train, future) / baselines.year_ratio(train)[0]

    raw = evaluate.score(evaluate.walk_forward(daily, {"c": unscaled}))["wape"].droplevel("model")
    return dict(daily=daily, pred=pred, score=evaluate.score(pred), raw=raw, folds=list(evaluate.folds(daily)),
                pooled={"Fold 1": evaluate.score(pred[pred.fold == 1], ["model"]), "Fold 2-8": evaluate.score(pred[pred.fold > 1], ["model"]),
                        "Bütün fold'lar": evaluate.score(pred, ["model"])})


def write_report(r: dict) -> str:
    s = r["score"]
    out = ["# Baseline raporu (Aşama 3)",
           "Bu dosyayı `scripts/03_baseline.py` üretir. Hedef: günlük net ciro. Sıçrayan günler olduğu gibi duruyor."]
    add = out.append
    add("## 1. Fold planı")
    add("Her fold'da eğitim 1 Aralık 2009'da başlar ve testten bir gün önce biter. Test 42 gün.")
    add(table(["Fold", "Eğitim (gün)", "Test", "Açık gün", "Gerçek ciro (42 gün)", "(c) için yıllık oran", "Oranın dayandığı gün"], [
        [i, n(len(tr)), f"{te.index[0].date()} - {te.index[-1].date()}", n((~te.is_closed).sum()), gbp(te.net_revenue.sum()),
         f"{baselines.year_ratio(tr)[0]:.2f}".replace(".", ","), baselines.year_ratio(tr)[1]] for i, tr, te in r["folds"]]))
    add("20 Ocak - 17 Şubat 2011 hiçbir fold'da test edilmiyor. **Fold 1'in oranı zayıf:** veri 1 Aralık 2009'da başladığı için "
        f"28 yerine {baselines.year_ratio(r['folds'][0][1])[1]} gün karşılaştırılabildi.")

    add("## 2. Yöntemler")
    add("- **a) Geçen hafta:** Eğitimdeki son açık aynı gün, 6 hafta boyunca tekrarlanır.\n"
        "- **b) 4 hafta medyanı:** Son 4 haftadaki açık aynı günlerin medyanı.\n"
        "- **c) Geçen yıl x oran:** 364 gün önceki gün, son 28 günün yıllık değişim oranıyla çarpılır. "
        "O gün geçen yıl kapalıysa bir hafta öncesi ve sonrasındaki açık aynı günlerin ortalaması alınır.\n"
        "- Kapalı günlerin tahmini takvimden 0. Modeller test döneminin satışını görmez, yalnızca takvimini görür.")

    add("## 3. Fold bazında sonuçlar")
    add("Hata = tahmin - gerçek; artı bias fazla tahmin demektir. WAPE, MAE, RMSE ve bias açık günlerde, toplam hata 42 günün cirosunda. Kalın: o fold'un en iyisi.")

    def cells(col, fmt, key=lambda v: v):
        t = s[col].unstack()[NAMES]
        best = t.map(key).idxmin(axis=1)
        return [[f] + [f"**{fmt(v)}**" if m == best[f] else fmt(v) for m, v in row.items()] for f, row in t.iterrows()]

    for title, col, fmt, key in [("WAPE", "wape", pct, abs), ("42 günlük toplam ciro hatası", "total_error", pct, abs),
                                 ("MAE", "mae", gbp, abs), ("RMSE", "rmse", gbp, abs), ("Bias (günlük ortalama)", "bias", gbp, abs)]:
        add(f"### {title}")
        add(table(["Fold"] + NAMES, cells(col, fmt, key)))

    add("## 4. Özet")
    add("Birleşik WAPE: bütün açık günlerin hata toplamı / ciro toplamı.")
    for name, t in r["pooled"].items():
        add(f"### {name}")
        add(table(["Yöntem", "WAPE", "MAE", "RMSE", "Bias", "Toplam hata"], [
            [m, pct(x.wape), gbp(x.mae), gbp(x.rmse), gbp(x.bias), pct(x.total_error)] for m, x in t.iterrows()]))
    add("Birden çok fold'un toplam hatasında artılar eksileri götürür; fold bazındaki tabloya bakın.")

    w = s["wape"].unstack()[NAMES]
    add("## 5. Oran (c)'ye ne kattı?")
    add(table(["Fold", "Oranla WAPE", "Oransız WAPE"], [[f, pct(w.loc[f, NAMES[2]]), pct(r["raw"][f])] for f in w.index]))
    better = (w[NAMES[2]] < r["raw"]).sum()
    add(f"Oran {n(better)} fold'da işe yaradı, {n(len(w) - better)} fold'da zarar verdi.")

    add("## 6. Okuma notları")
    best = w.idxmin(axis=1)
    add("- WAPE'de en iyi: " + "; ".join(f"{m}: fold {', '.join(map(str, best.index[best == m]))}" for m in NAMES if (best == m).any()) + ".\n"
        "- WAPE'de en zayıf: " + "; ".join(f"{m}: fold {', '.join(map(str, w.index[w.idxmax(axis=1) == m]))}" for m in NAMES if (w.idxmax(axis=1) == m).any()) + ".\n"
        "- Yılbaşı dönemi tek fold. Buradaki sonuç bir kanıt değil, tek bir gözlemdir.\n"
        "- Baseline'lara prediction interval eklenmedi; aralık ve coverage model aşamalarında ölçülecek.")
    t, one = r["pooled"]["Bütün fold'lar"], r["pooled"]["Fold 1"]
    add(f"**Çıta (Oğuz'un kararı, model denenmeden önce):** bütün fold'larda WAPE < {pct(t.wape[NAMES[2]])} ve Fold 1'de WAPE <= {pct(one.wape[NAMES[2]])}. "
        "Fark 1 yüzde puandan azsa basit yöntem seçilir. (c)'deki yıllık oran, sonuçlara bakılarak değiştirilmedi.")
    return "\n\n".join(out) + "\n"


def main() -> None:
    r = compute()
    r["pred"].to_parquet(PROCESSED_DIR / "backtest_baselines.parquet", index=False)
    REPORT.write_text(write_report(r), encoding="utf-8")
    print(f"Yazıldı: {REPORT}")


if __name__ == "__main__":
    main()
