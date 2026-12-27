"""Aşama 6: model seçimi ve 9 Aralık 2011 - 19 Ocak 2012 tahmini.

Çalıştırma: .venv/bin/python scripts/06_nihai_tahmin.py (önce 01, 03, 04, 05)
Çıktılar: data/reports/nihai_tahmin_raporu.md ve data/reports/model_karti.md; data/processed/ altında forecast_daily, forecast_weekly,
forecast_totals ve model_comparison parquet dosyaları (panel bunları okur).
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import baselines, evaluate, models  # noqa: E402
from src.config import REPORTS_DIR, HORIZON, PROCESSED_DIR  # noqa: E402
from src.data import calendar, forecast_series  # noqa: E402
from src.report import gbp, n, pct, table  # noqa: E402

REPORT = REPORTS_DIR / "nihai_tahmin_raporu.md"
C, X2 = "c) Geçen yıl x oran", "X2: sezon işaretleri"
CARD = REPORTS_DIR / "model_karti.md"
ROLE = {C: "ana tahmin", X2: "alternatif senaryo"}
FILES = ("baselines", "holt_winters", "sarimax")
BAR_ALL, BAR_FOLD1 = .348, .486  # modeller denenmeden önce yazılan çıta


def dec(x, digits: int = 2) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def nearest_only(train: pd.DataFrame, future: pd.DataFrame) -> pd.Series:
    """Denenen alternatif kural: kapalı gün için ortalama yerine en yakın tek açık aynı gün (eşitlikte önceki)."""
    known, ratio = baselines._open(train), baselines.year_ratio(train)[0]
    steps = [0, *(s * k for k in range(1, 5) for s in (-1, 1))]
    values = [next((known[d + k * baselines.WEEK] for k in steps if d + k * baselines.WEEK in known.index), float("nan")) * ratio
              for d in future.index - baselines.YEAR]
    return baselines._finish(values, future)


def sources(train: pd.DataFrame, future: pd.DataFrame) -> list[dict]:
    """Açık olup 364 gün öncesi kapalı olan günler ve (c)'nin kullandığı günler."""
    known, rows = baselines._open(train), []
    for day in future.index[~future["is_closed"]]:
        src = day - baselines.YEAR
        if src not in known.index:
            rows.append({"day": day, "source": src, "used": [d for d in (src - baselines.WEEK, src + baselines.WEEK) if d in known.index]})
    return rows


def compute() -> dict:
    daily = forecast_series(pd.read_parquet(PROCESSED_DIR / "daily.parquet"))
    start = daily.index[-1] + pd.Timedelta(days=1)
    future = calendar(start, start + pd.Timedelta(days=HORIZON - 1))
    back = pd.concat([pd.read_parquet(PROCESSED_DIR / f"backtest_{k}.parquet") for k in FILES], ignore_index=True)

    # 1. Kapalı güne denk gelen günler
    gaps = []
    for fold, train, test in evaluate.folds(daily):
        gaps += [{"fold": f"Fold {fold}", "actual": test.net_revenue[g["day"]], "forecast": baselines.last_year(train, test)[g["day"]],
                  "alt": nearest_only(train, test)[g["day"]], **g} for g in sources(train, test)]
    main, alt = baselines.last_year(daily, future), nearest_only(daily, future)
    gaps += [{"fold": "Nihai", "actual": None, "forecast": main[g["day"]], "alt": alt[g["day"]], **g} for g in sources(daily, future)]
    rule = evaluate.score(evaluate.walk_forward(daily, {"var": baselines.last_year, "alt": nearest_only}))["wape"].unstack()
    rule_all = evaluate.score(evaluate.walk_forward(daily, {"var": baselines.last_year, "alt": nearest_only}), ["model"])["wape"]

    # 2. Nihai tahmin ve aralıklar
    order, _ = models.choose_order(next(iter(evaluate.folds(daily)))[1])
    x2 = models.sarima_candidates(order)[X2]
    forecasts = {C: main, X2: x2(daily[["net_revenue", "is_closed"]].copy(), future[["is_closed"]].copy())}
    before = daily["net_revenue"].reindex(future.index - pd.DateOffset(years=1)).to_numpy()
    fold_score = evaluate.score(back)
    days, totals, lofo = [], [], {}
    for m, f in forecasts.items():
        p = back[back.model == m]
        low, high = evaluate.ratio_band(p)
        lofo[m] = evaluate.leave_one_fold_out(p)
        days.append(pd.DataFrame({"model": m, "role": ROLE[m], "forecast": f, "low80": f * low, "high80": f * high, "last_year": before,
                                  "is_closed": future.is_closed, "closed_reason": future.closed_reason}))
        errors = fold_score.total_error.xs(m, level="model")
        tl, th = evaluate.total_range(f.sum(), errors)
        totals.append({"model": m, "role": ROLE[m], "start": future.index[0], "end": future.index[-1], "open_days": int((~future.is_closed).sum()),
                       "forecast": f.sum(), "low": tl, "high": th, "last_year": before.sum(), "change": f.sum() / before.sum() - 1,
                       "ratio_low": low, "ratio_high": high})
    day = pd.concat(days).rename_axis("date").reset_index()
    day["week"] = (day.date - start).dt.days // 7 + 1
    week = day.groupby(["model", "week"], sort=False).agg(start=("date", "min"), end=("date", "max"), open_days=("is_closed", lambda s: int((~s).sum())),
                                                          forecast=("forecast", "sum"), last_year=("last_year", "sum")).reset_index()

    # 3. Bütün modeller
    every, quiet = evaluate.score(back, ["model"]), evaluate.score(back[back.fold > 1], ["model"])
    te = fold_score.total_error.unstack()
    comp = pd.DataFrame({"wape": every.wape, "wape_fold1": fold_score.wape.unstack().loc[1], "wape_without_fold1": quiet.wape,
                         "total_error_fold1": te.loc[1], "total_error_mean_abs": te.abs().mean(), "bias": every.bias}).loc[every.index]
    comp["passes_all"], comp["passes_fold1"] = comp.wape < every.wape[C], comp.wape_fold1 <= comp.wape_fold1[C]
    if comp.wape_fold1.idxmin() != C or comp.total_error_mean_abs.idxmin() != C or comp.wape.idxmin() != X2:
        raise ValueError("Karar gerekçeleri sonuçlarla uyuşmuyor.")
    comp["decision"] = [reason(m, x) for m, x in comp.iterrows()]
    return dict(daily=daily, future=future, gaps=gaps, rule=rule, rule_all=rule_all, day=day, week=week, totals=pd.DataFrame(totals), lofo=lofo,
                comp=comp, x2=x2.runs[-1], te=te, ratio=baselines.year_ratio(daily), back=back)


def reason(name: str, x: pd.Series) -> str:
    if name == C:
        return "Seçildi, ana tahmin: Fold 1'de ve dönem toplamında en iyi, açıklaması basit"
    if name == X2:
        return "Alternatif senaryo: genelde en iyi, Fold 1 koşulunda kaldı"
    failed = [t for ok, t in ((x.passes_all, "genel WAPE"), (x.passes_fold1, "Fold 1")) if not ok]
    if not failed:
        raise ValueError(f"{name} çıtayı geçiyor, gerekçe yazılmalı.")
    return f"Seçilmedi: {' ve '.join(failed)} koşulunda kaldı"


def write_report(r: dict) -> str:
    out = ["# Nihai tahmin ve model seçimi (Aşama 6)",
           "Bu dosyayı `scripts/06_nihai_tahmin.py` üretir. Ana tahmin **(c) Geçen yıl x oran**, alternatif senaryo **X2** (Oğuz'un kararı). Hata = tahmin - gerçek."]
    add = out.append
    d = lambda t: f"{t:%d.%m.%Y}"  # noqa: E731
    t = r["totals"].set_index("model")

    add("## 1. Geçen yıl kapalı olan günler")
    add("(c), 364 gün önceki güne bakar. O gün kapalıysa bir hafta öncesi ve sonrasındaki açık aynı günlerin ortalamasını alır. Bu kural Aşama 3'ten beri var; hiçbir açık gün 0 veya boş kalmıyor.")
    add(table(["Dönem", "Açık gün", "364 gün öncesi (kapalı)", "Kullanılan gün", "Mevcut kural", "En yakın tek gün", "Gerçek"], [
        [g["fold"], d(g["day"]), d(g["source"]), ", ".join(d(u) for u in g["used"]), gbp(g["forecast"]), gbp(g["alt"]), "-" if g["actual"] is None else gbp(g["actual"])] for g in r["gaps"]]))
    add("\"En yakın tek gün\": en yakın açık aynı gün; önceki ve sonraki hafta eşit uzaktaysa önceki.")
    diff = [f for f in r["rule"].index if abs(r["rule"].loc[f, "var"] - r["rule"].loc[f, "alt"]) > 1e-9]
    add(table(["WAPE", "Mevcut kural", "En yakın tek gün"], [[f"Fold {f}", pct(x["var"]), pct(x["alt"])] for f, x in r["rule"].iterrows()]
              + [["**Hepsi**", pct(r["rule_all"]["var"]), pct(r["rule_all"]["alt"])]]))
    add(f"Farklı çıkan fold: {', '.join(map(str, diff)) or 'yok'}. Mevcut kural kaldı.")

    add("## 2. Tahmin: 9 Aralık 2011 - 19 Ocak 2012")
    add(f"Yıllık oran {dec(r['ratio'][0], 3)} (son 28 gün, {r['ratio'][1]} karşılaştırılabilir gün). Dönemde {t.open_days[C]} açık gün var. Geçen yıl: 9 Aralık 2010 - 19 Ocak 2011, {gbp(t.last_year[C])}.")
    add(table(["Yöntem", "Rol", "42 günlük tahmin", "Aralık, kabaca %80", "Geçen yıla göre"], [[m, x["role"], gbp(x.forecast), f"{gbp(x.low)} - {gbp(x.high)}", pct(x.change)] for m, x in t.iterrows()]))
    add("Toplam aralığı: gerçek = tahmin / (1 + hata), 8 fold'un en düşük ve en yüksek sonucu. 8 gözlemin uçları kabaca %80'lik aralık sayılır; daha yüksek bir güven düzeyi iddia edilemez.")
    add("X2'nin aralığı aynı yöntemle, ama sezon tarihleri veri görüldükten sonra seçildiği için fold hataları, dolayısıyla aralığı olduğundan dar görünebilir.")

    add("### Hafta hafta")
    w = r["week"].pivot(index="week", columns="model", values="forecast")
    info = r["week"][r["week"].model == C].set_index("week")
    gap = w[X2] - w[C]
    add(table(["Hafta", "Tarih", "Açık gün", "Geçen yıl", "(c)", "X2", "X2 - (c)", "Fark %"], [
        [str(i), f"{x.start:%d.%m} - {x.end:%d.%m}", str(x.open_days), gbp(x.last_year), gbp(w.loc[i, C]), gbp(w.loc[i, X2]), gbp(gap[i]), pct(gap[i] / w.loc[i, C]) if w.loc[i, C] else "-"]
        for i, x in info.iterrows()]))
    add(f"En büyük ayrışma: hafta {gap.abs().idxmax()} ({gbp(gap[gap.abs().idxmax()])}).")
    rows = []
    for label, (a, b), (la, lb) in (("9-23 Aralık", ("2011-12-09", "2011-12-23"), ("2010-12-09", "2010-12-23")),
                                    ("4-19 Ocak", ("2012-01-04", "2012-01-19"), ("2011-01-04", "2011-01-19"))):
        old = r["daily"].loc[la:lb]
        o = r["day"][r["day"].date.between(a, b) & ~r["day"].is_closed].groupby("model").forecast
        rows.append([label, gbp(old.net_revenue[~old.is_closed].mean()), gbp(o.mean()[C]), gbp(o.mean()[X2]), gbp(o.sum()[X2] - o.sum()[C])])
    add(table(["Açık gün ortalaması", "Geçen yıl", "(c)", "X2", "Dönem toplamında X2 - (c)"], rows))
    add("Geçen yıl sütunu aynı takvim günleri. (c) ise haftanın gününü korumak için 364 gün öncesine bakar, bu yüzden bir gün kayar.")
    g = r["gaps"][-1]
    late = r["daily"].net_revenue[["2009-12-23", "2010-12-23"]]
    add(f"**Dikkat, {d(g['day'])}:** (c) bu güne {gbp(g['forecast'])} yazıyor, çünkü {d(g['used'][0])} gününü kopyalıyor. Oysa 23 Aralık'ta ciro 2009'da {gbp(late.iloc[0])}, 2010'da {gbp(late.iloc[1])} idi. "
        "Kural tek tarihe özel olamayacağı için sayı düzeltilmedi; toplam tahmin bu yüzden bir miktar yüksek olabilir.")

    add("## 3. Günlük %80 aralık")
    add("Fold'larda açık günlerin gerçek / tahmin oranı; alt ve üst %10 atılır. Yöntem coverage görülmeden sabitlendi. Coverage'da her fold sırayla dışarıda bırakıldı, sınırlar diğer 7 fold'dan geldi.")
    for m in (C, X2):
        q = r["lofo"][m]
        add(f"**{m}:** günlük tahmin x {dec(t.ratio_low[m])} ile x {dec(t.ratio_high[m])} arası. Coverage: **{pct(q.inside.sum() / q.days.sum())}** ({n(q.inside.sum())} / {n(q.days.sum())} gün).")
    add(table(["Fold", "(c) coverage", "Altında", "Üstünde", "X2 coverage", "Altında", "Üstünde"], [
        [str(int(f))] + [v for m in (C, X2) for q in [r["lofo"][m].loc[f]] for v in (pct(q.inside / q.days), n(q.below), n(q.above))] for f in r["lofo"][C].index]))

    add("## 4. Bütün modeller")
    add(table(["Model", "WAPE, genel", "Fold 1", "Fold 1 hariç", "Toplam ciro hatası, Fold 1", "Toplam ciro hatası, ortalama mutlak", "Karar"], [
        [f"**{m}**" if m in ROLE else m, pct(x.wape), pct(x.wape_fold1), pct(x.wape_without_fold1), pct(x.total_error_fold1), pct(x.total_error_mean_abs), x.decision] for m, x in r["comp"].iterrows()]))
    add(f"Çıta: genel WAPE < {pct(BAR_ALL)} ve Fold 1 <= {pct(BAR_FOLD1)}. {len(r['comp']) - 3} model ve 3 baseline aynı 8 fold'da ölçüldü; en iyinin bir kısmı şans olabilir.")
    return "\n\n".join(out) + "\n"


def write_card(r: dict) -> str:
    """Teknik olmayan okuyucu için model kartı."""
    t, comp = r["totals"].set_index("model"), r["comp"]
    x, alt, e, q = t.loc[C], t.loc[X2], r["te"][C], r["lofo"][C]
    near = int((e.abs() < .1).sum())
    peak = r["day"][r["day"].model == C].set_index("date").forecast
    spike = peak.idxmax()
    src = r["daily"].net_revenue[spike - baselines.YEAR]
    gap = r["gaps"][-1]
    if (near, e.idxmin(), e.idxmax()) != (6, 4, 7) or spike != pd.Timestamp("2012-01-10"):
        raise ValueError("Model kartı metni sonuçlarla uyuşmuyor.")
    return f"""# Model kartı: 6 haftalık ciro tahmini

Bu dosyayı `scripts/06_nihai_tahmin.py` üretir.

**Kısaca:** 9 Aralık 2011 - 19 Ocak 2012 için beklenen net ciro **{gbp(x.forecast)}**. Makul aralık **{gbp(x.low)} - {gbp(x.high)}**. Geçen yılın aynı döneminde {gbp(x.last_year)} idi.

## Ne tahmin eder?
Mağazanın önümüzdeki 42 gündeki günlük net cirosunu, yani satışlardan iptal ve indirimler düşüldükten sonra kalan tutarı. Ürün, müşteri veya ülke bazında tahmin yapmaz.

## Nasıl çalışır?
1. Geçen yılın aynı haftasındaki aynı güne bakar. Pazartesiyi pazartesiyle karşılaştırır.
2. Son 4 haftanın cirosu geçen yıla göre ne kadar değişmiş, hesaplar. Şu an {pct(r["ratio"][0] - 1)} yukarıda.
3. Geçen yılın rakamını bu oranla çarpar.
4. Kapalı günlere sıfır yazar: cumartesiler, resmi tatiller ve 24 Aralık - 3 Ocak. Yılbaşı kapanışını satıcı söylemedi, önceki iki yılın verisinden varsaydık.

## Ne zaman güvenilir?
- **Dönem toplamında.** Geçmişte 8 ayrı dönemde denedik. {near} tanesinde 42 günlük toplam {pct(.1)}'dan az saptı.
- **Yılbaşı döneminde, diğer yöntemlere göre.** Geçen yılın aynı döneminde toplamı {pct(e[1])} fazla tahmin etti. Denediğimiz gelişmiş modellerin en iyisi {pct(comp.total_error_fold1.drop([C]).min())} fazla tahmin etmişti. Bu, tek bir yılbaşına dayanıyor.

## Ne zaman güvenilmez?
- **Tek bir gün için.** Günlük tahmin ortalama {pct(comp.wape[C])} şaşıyor. Tek güne bakarak stok veya personel kararı vermeyin.
- **Büyüme hızı aniden değişirse.** Mayıs-haziran 2011'de ciroyu {pct(-e[4])} eksik, eylül-ekim 2011'de {pct(e[7])} fazla tahmin etti.
- **Geçen yıl olmayan bir şey olursa.** Yeni kampanya, büyük müşteri kaybı, fiyat değişikliği veya stok sorununu bilemez.

## Aralık ne anlama geliyor?
- Toplam aralığı, geçmiş 8 denemedeki iki uç sapmadan (en çok fazla ve en çok eksik tahmin) gelir. Kabaca 10 seferin 8'inde gerçek sonucun aralığa düşmesini bekleriz. Aralığın dışına çıkmak mümkündür.
- Günlük aralık geçmişte günlerin {pct(q.inside.sum() / q.days.sum())} kadarını kapsadı. Geçen yılbaşı döneminde ise yalnızca {pct(q.inside[1] / q.days[1])} kadarını; o günlerde sapmaların çoğu gerçek cironun beklenenden düşük kalmasıydı.

## Bilinen zayıflıklar
- **Geçen yılın tesadüflerini kopyalar.** {spike:%d.%m.%Y} için {gbp(peak[spike])} diyor, çünkü geçen yıl o hafta {gbp(src)}'lık tek bir sıra dışı gün vardı.
- **Noel öncesi günü kaçırabilir.** {gap["day"]:%d.%m.%Y} için {gbp(gap["forecast"])} yazıyor, oysa 23 Aralık'ta ciro önceki iki yılda yaklaşık £11 bin kaldı. Toplam bu yüzden bir miktar yüksek olabilir.
- **Yalnızca bir önceki yıla dayanır.** İki yıllık veriyle kalıcı bir yıllık düzen öğrenilemez.
- **Oran, son 4 haftadaki tek bir büyük siparişten etkilenir.**

## Alternatif senaryo
Yılın dönemlerini takvimden bilen ikinci bir model (X2) **{gbp(alt.forecast)}** diyor, yani {gbp(alt.forecast - x.forecast)} daha fazla. Yılın genelinde günlük hatası daha düşük ({pct(comp.wape[X2])}), ama geçen yılbaşında toplamı {pct(comp.total_error_fold1[X2])} fazla tahmin etti. Dönem tarihlerini veriyi gördükten sonra seçtiğimiz için başarısı olduğundan iyi görünebilir. Bu yüzden ikinci görüş olarak gösterilir, plan ana tahmine göre yapılır.

## Ne zaman yenilenmeli?
- Yeni satış verisi geldikçe, en geç her 6 haftalık dönem bitince.
- Dönem ortasında gidişat belirgin biçimde aralığın dışına yöneliyorsa hemen.
- 31 Ocak 2012'den sonrası için önce tatil listesi uzatılmalı.
- Her yenilemede geçen dönemin tahmini gerçekleşenle karşılaştırılmalı.

Veri: UCI Online Retail II (Chen, D.), CC BY 4.0. Ayrıntılı sonuçlar: [nihai_tahmin_raporu.md](nihai_tahmin_raporu.md)
"""


def main() -> None:
    r = compute()
    REPORT.write_text(write_report(r), encoding="utf-8")
    CARD.write_text(write_card(r), encoding="utf-8")
    for name, frame in (("forecast_daily", r["day"]), ("forecast_weekly", r["week"]), ("forecast_totals", r["totals"]), ("model_comparison", r["comp"].rename_axis("model").reset_index())):
        frame.to_parquet(PROCESSED_DIR / f"{name}.parquet", index=False)
    print(f"Yazıldı: {REPORT}; X2 yakınsadı: {r['x2']['converged']}, uyarı: {len(r['x2']['warnings'])}")


if __name__ == "__main__":
    main()
