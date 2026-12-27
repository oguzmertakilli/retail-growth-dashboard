"""Aşama 2: keşif. Model kurmaz; data/reports/kesif_raporu.md dosyasını yazar.

Çalıştırma: .venv/bin/python scripts/02_kesif.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import explore as ex  # noqa: E402
from src.config import REPORTS_DIR, PROCESSED_DIR  # noqa: E402
from src.data import forecast_series  # noqa: E402
from src.report import gbp, n, pct, table  # noqa: E402

REPORT = REPORTS_DIR / "kesif_raporu.md"
JUMPS = ["2011-07-24", "2011-07-31", "2011-09-20"]
DAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
SEASON_RISE = 1.25  # haftalık ciro, ocak-ağustos medyanının bu katını 3 hafta üst üste aşarsa sezon başlamış sayılır


def dec(x, k=2) -> str:
    return f"{x:.{k}f}".replace(".", ",")


def compute() -> dict:
    tx, daily = (pd.read_parquet(PROCESSED_DIR / f"{f}.parquet") for f in ("transactions", "daily"))
    fc = forecast_series(daily)
    opened = fc[~fc.is_closed]
    od = ex.orders(tx)
    weekly = ex.full_weeks(fc.net_revenue)
    season = {}
    for year in (2010, 2011):
        y = weekly[weekly.index.year == year]
        base = y[(y.index.month <= 8) & (y > 0)].median()
        high = y > SEASON_RISE * base
        run = high & high.shift(-1, fill_value=False) & high.shift(-2, fill_value=False)
        start = run[(run.index.month >= 8) & run].index[0]
        season[year] = {"base": base, "start": start - pd.Timedelta(days=6), "peak": y.idxmax(), "peak_value": y.max(),
                        "season_mean": y[(y.index >= start) & (y.index.month <= 11)].mean()}
    by_dow = opened.net_revenue.groupby(opened.index.day_of_week)
    zeros = fc.is_closed.map({True: 0.0, False: 1.0})
    tests = {
        "Takvim serisi (kapalı günler 0)": (ex.stationarity(fc.net_revenue), (7, 14, 21)),
        "Yalnızca açık günler": (ex.stationarity(opened.net_revenue, (6, 12, 18)), (6, 12, 18)),
        "Yalnızca açık/kapalı takvimi (1/0)": (ex.stationarity(zeros), (7, 14, 21)),
        "7 günlük fark (bugün - geçen hafta)": (ex.stationarity(fc.net_revenue.diff(7).dropna()), (7, 14, 21)),
        "Haftalık toplam": (ex.stationarity(weekly, (1, 2, 3)), (1, 2, 3)),
    }
    return dict(tx=tx, fc=fc, opened=opened, od=od, weekly=weekly, yoy=ex.year_over_year(weekly), season=season, by_dow=by_dow,
                profile=ex.day_profile(od).reindex(opened.index), tests=tests)


def customer_part(r: dict) -> dict:
    tx, od = r["tx"], r["od"]
    total = tx.amount.sum()
    known = tx[tx.customer_id.notna()].groupby("customer_id").amount.sum().sort_values(ascending=False)
    return dict(total=total, known=known, top=known.head(10), unknown=tx.loc[tx.customer_id.isna(), "amount"].sum(),
                rhythm={c: ex.purchase_rhythm(od, c) for c in known.head(10).index},
                last_year={y: g.groupby("customer_id").amount.sum().nlargest(10).sum() / g.amount.sum() for y, g in tx.groupby(tx.day.dt.year)})


def write_report(r: dict) -> str:
    c = customer_part(r)
    yoy, w, opened = r["yoy"], r["weekly"], r["opened"]
    out = ["# Keşif raporu (Aşama 2)",
           "Bu dosyayı `scripts/02_kesif.py` üretir. Hedef seri: günlük net ciro, "
           f"{r['fc'].index[0].date()} - {r['fc'].index[-1].date()} (yarım gün hariç). Model kurulmadı, sıçramalar silinmedi."]
    add = out.append

    add("## 1. Trend")
    half = {k: (g.current.sum() / g.previous.sum() - 1) for k, g in
            {"Aralık 2010 - Ağustos 2011": yoy[:"2011-08-31"], "Eylül - Kasım 2011": yoy["2011-09-01":]}.items()}
    add(f"{len(w)} tam haftanın son 52'si, 52 hafta öncesiyle karşılaştırıldı. Toplam değişim **{pct(yoy.current.sum() / yoy.previous.sum() - 1)}**; "
        f"{n((yoy.change > 0).sum())} hafta yukarıda, {n((yoy.change < 0).sum())} hafta aşağıda. Haftalık değişimin medyanı {pct(yoy.change.median())}.")
    add(table(["Dönem", "Önceki yıl", "Bu yıl", "Değişim"], [
        [k, gbp(g.previous.sum()), gbp(g.current.sum()), pct(half[k])] for k, g in
        {"Aralık 2010 - Ağustos 2011": yoy[:"2011-08-31"], "Eylül - Kasım 2011": yoy["2011-09-01":]}.items()]))
    add("Hafta, pazar gününün tarihine göre döneme yazıldı.")
    m = pd.DataFrame({"previous": yoy.previous, "current": yoy.current}).groupby(yoy.index.to_period("M")).sum()
    add(table(["Ay (haftanın bittiği)", "Önceki yıl", "Bu yıl", "Değişim"],
              [[k, gbp(x.previous), gbp(x.current), pct(x.current / x.previous - 1)] for k, x in m.iterrows()]))

    add("## 2. Haftalık döngü (yalnızca açık günler)")
    add(table(["Gün", "Açık gün", "Medyan", "Ortalama", "Orta %50'lik aralık"], [
        [DAYS[k], n(len(g)), gbp(g.median()), gbp(g.mean()), f"{gbp(g.quantile(.25))} - {gbp(g.quantile(.75))}"] for k, g in r["by_dow"]]))
    med = r["by_dow"].median()
    add(f"En güçlü gün {DAYS[med.idxmax()].lower()}, en zayıf gün {DAYS[med.idxmin()].lower()} (medyanın {pct(med.min() / med.max())} kadarı).")

    add("## 3. Sezon")
    add(f"Başlangıç kuralı: haftalık ciro, o yılın ocak-ağustos medyanının {dec(SEASON_RISE)} katını üç hafta üst üste aşıyor.")
    add(table(["Yıl", "Ocak-ağustos medyanı", "Yükselişin başladığı hafta", "En yüksek hafta (bitiş)", "En yüksek hafta", "Başlangıçtan kasım sonuna ortalama"], [
        [y, gbp(s["base"]), s["start"].date(), s["peak"].date(), f"{gbp(s['peak_value'])} ({dec(s['peak_value'] / s['base'], 1)} kat)",
         f"{gbp(s['season_mean'])} ({dec(s['season_mean'] / s['base'], 1)} kat)"] for y, s in r["season"].items()]))
    after = w["2010-12-05":"2011-01-23"]
    add("Geçen yıl tahmin ufkuna denk gelen dönem (haftanın bitişi): " + ", ".join(f"{t.date()} {gbp(v)}" for t, v in after.items()) + ".")
    add("Sezonu yalnızca iki kez gördük. Yıllık mevsimselliği güvenilir öğrenmeye yetmez.")

    add("## 4. Sıçrayan günler")
    add("Normal: aynı haftanın gününün önceki ve sonraki 4 haftadaki medyanı. Sipariş: satış faturası.")
    prof, od = r["profile"], r["od"]
    cmps = {d: ex.compare_day(prof, d) for d in JUMPS}
    names = {"gross": "Brüt satış", "orders": "Sipariş sayısı", "customers": "Aktif müşteri (numarası belli)", "median_order": "Medyan sipariş",
             "top1": "En büyük sipariş", "top5": "En büyük 5 sipariş", "rest": "Kalan siparişler", "top1_share": "En büyük siparişin payı", "top5_share": "En büyük 5'in payı"}

    def show(k, v):
        return pct(v) if k.endswith("share") else (dec(v, 1).removesuffix(",0") if k in ("orders", "customers") else gbp(v))

    add(table(["Ölçüm"] + [f"{d} (normal)" for d in JUMPS], [
        [lab] + [f"{show(k, x.day[k])} ({show(k, x.normal[k])})" for x in cmps.values()] for k, lab in names.items()]
        + [["**Fazla satışta en büyük 5 siparişin payı**"] + [f"**{pct(ex.big_order_share(x))}**" for x in cmps.values()]]))
    for d in JUMPS:
        day = od[od.day == d]
        who = day[day.customer_id.notna()].groupby("customer_id").agg(a=("amount", "sum"), k=("invoice", "size"), co=("country", "first")).nlargest(3, "a")
        add(f"- {d}, en büyük 3 müşteri: " + "; ".join(f"{i} ({x.co}) {gbp(x.a)}, {x.k} sipariş, günün {pct(x.a / day.amount.sum())} kadarı" for i, x in who.iterrows()))
    add("Kampanya verisi yok; genel talep artışının nedenini bu veriden bilemeyiz.")
    ratio = ex.jump_ratio(opened.net_revenue)
    ups = ratio[ratio > 2.5].index
    rows = []
    for t in ups:
        day = od[od.day == t]
        g = day[day.customer_id.notna()].groupby("customer_id").amount.sum()
        x = ex.compare_day(prof, t)
        rows.append([t.date(), dec(ratio[t]), pct(ex.big_order_share(x)), dec(x.ratio["orders"]), g.idxmax(), pct(g.max() / day.amount.sum())])
    add("Medyanın 2,5 katını aşan bütün günler:")
    add(table(["Gün", "Net oranı", "Fazlada en büyük 5'in payı", "Sipariş sayısı oranı", "En büyük müşteri", "Müşterinin gündeki payı"], rows))
    top = pd.Series([r[4] for r in rows]).mode()[0]  # sıçrayan günlerde en sık birinci olan müşteri
    k = od[od.customer_id == top].groupby("day").amount.sum().nlargest(5)
    add("Bu müşterilerden en sık görülenin en büyük 5 alım günü: " + ", ".join(f"{t.date()} {gbp(v)}" for t, v in k.items()) + ".")

    add("## 5. Büyük müşteriler")
    add(table(["Pay (net ciro)", "Tutar", "Toplamın"], [
        ["En büyük 10 müşteri", gbp(c["top"].sum()), pct(c["top"].sum() / c["total"])],
        ["Diğer müşteriler", gbp(c["known"].sum() - c["top"].sum()), pct((c["known"].sum() - c["top"].sum()) / c["total"])],
        ["**Müşteri numarası olmayan**", gbp(c["unknown"]), pct(c["unknown"] / c["total"])],
        ["Toplam", gbp(c["total"]), pct(1)]]))
    add(f"Yalnızca numarası belli ciro içinde en büyük 10'un payı {pct(c['top'].sum() / c['known'].sum())} ({n(len(c['known']))} müşteri).")
    add("Düzenli mi alıyorlar? Alım günleri arasındaki boşluğun varyasyon katsayısı (CV): 0'a yakın düzenli, 1 civarı rastgele.")
    country = od.dropna(subset="customer_id").groupby("customer_id").country.first()
    add(table(["Müşteri", "Ülke", "Net ciro", "Alım günü", "Medyan boşluk", "Orta %50", "CV"], [
        [i, country[i], gbp(c["top"][i]), x["days"], f"{dec(x['median'], 1).removesuffix(',0')} gün", f"{x['q1']:.0f} - {x['q3']:.0f} gün", dec(x["cv"])] for i, x in c["rhythm"].items()]))

    add("## 6. Durağanlık ve ACF/PACF")
    add("ADF: küçük p durağanlık lehine. KPSS: küçük p durağanlık aleyhine. KPSS p değeri 0,01 ile 0,10 arasında kesilir; uçlar \"en fazla\" ve \"en az\" demektir.")

    def verdict(t):
        a, k = t["adf_p"] < .05, t["kpss_p"] >= .05
        return "durağan" if a and k else "durağan değil" if not a and not k else "çelişkili"

    def kp(v):
        return "≤0,01" if v <= .01 else "≥0,10" if v >= .1 else dec(v, 3)

    add(table(["Seri", "Gözlem", "ADF p", "KPSS p", "İkisi birlikte"], [
        [k, n(t["n"]), "<0,001" if t["adf_p"] < .001 else dec(t["adf_p"], 3), kp(t["kpss_p"]), verdict(t)] for k, (t, _) in r["tests"].items()]))
    add(table(["Seri", "Lag'ler", "ACF", "PACF", "Anlamlılık sınırı"], [
        [k, " / ".join(map(str, l)), " / ".join(dec(t["acf"][i]) for i in l), " / ".join(dec(t["pacf"][i]) for i in l), f"±{dec(t['band'])}"]
        for k, (t, l) in r["tests"].items()]))
    add("Açık günler serisinde cumartesi olmadığı için bir hafta genelde 6 gözlemdir; 7, 14, 21 yerine 6, 12, 18'e bakılır.")
    cal, op, z = (r["tests"][k][0] for k in list(r["tests"])[:3])
    if not (verdict(cal) == verdict(op) == "durağan değil" and cal["acf"][7] > op["acf"][6]):
        raise ValueError("Sıfırların etkisi metni sonuçlarla uyuşmuyor.")
    add("**Sıfırların etkisi**")
    add(f"- Karar değişmiyor: kapalı günler dahil de hariç de seri durağan çıkmıyor.\n"
        f"- Haftalık benzerlik şişiyor: sıfırlarla 7. lag ACF {dec(cal['acf'][7])}, açık günlerde bunun karşılığı olan 6. lag {dec(op['acf'][6])}.\n"
        f"- Yalnızca açık/kapalı takviminin 7. lag ACF'si {dec(z['acf'][7])}. Haftalık sinyalin bir kısmı müşteriden değil, kapalı cumartesiden geliyor.\n"
        "- 7 günlük fark alırken tatiller iki yapay hareket yaratır: tatil günü eksi, bir hafta sonrası artı. `is_closed` bu yüzden gerekli.")
    add("Haftalık toplam durağan çıkıyor, ama 104 gözlem az ve seri yılda bir yükselip iniyor. Bunu trend yok diye okuyoruz, sezon yok diye değil.")

    skew = opened.net_revenue.skew()
    s11 = r["season"][2011]
    add("## 7. Modelleme için 5 çıkarım")
    add(f"""1. **Günleri atma, takvimi modele ver.** SARIMA eşit aralıklı seri ister. Kapalı günler 0 kalsın, `is_closed` bilinen değişken olsun.
2. **Haftalık döngü ana mevsimsellik (s=7), 7 günlük fark ilk aday.** Seri ham haliyle durağan değil, 7 günlük farktan sonra iki teste göre de durağan. Farktan sonra 7. lag'de kalan eksi ACF'yi modelin yakalaması gerekecek.
3. **Güçlü bir büyüme trendi varsayma.** Yıllık değişim {pct(yoy.current.sum() / yoy.previous.sum() - 1)}. Kasım yükselişini trend sanıp uzatan model ocak ayını şişirir.
4. **Tahmin ufku zirveden inişe denk geliyor.** Son 6 hafta sezonun içinde, sonraki 6 hafta kapanış ve ocak düşüşü. Bu inişi veride yalnızca iki kez görüyoruz; belirsizlik aralığını geniş tut ve coverage'ı bu dönem için ayrı raporla.
5. **Hatalar simetrik olmayacak.** Seri sağa çarpık (çarpıklık {dec(skew, 1)}); büyük siparişler önceden bilinmiyor. WAPE ve MAE'yi RMSE ile birlikte oku.""")

    add("## 8. Sıçramalar modelde nasıl ele alınsın?")
    add(table(["Seçenek", "Artısı", "Eksisi"], [
        ["A. Olduğu gibi bırak", "Gerçek satış, veri değişmez", "Birkaç gün model katsayılarını ve aralığı çekebilir"],
        ["B. Her sıçramaya kukla değişken (dummy)", "Katsayılar temiz kalır", "Gelecekteki sıçramayı bilmez, aralığı yapay daraltır; gün seçimi elle"],
        ["C. Yalnızca eğitim verisinde üst sınır (cap)", "Tek günün etkisi azalır, kuralla yapılır", "Gerçek talep artışını da kırpar (24 Temmuz gibi)"],
        ["D. Büyük müşterileri ayrı tahmin et", "Nedene en yakın çözüm", "Alım aralıkları düzensiz, 42 gün önceden kestirmek zor"],
        ["E. Log dönüşümü", "Büyük değerlerin ağırlığını azaltır", "Kapalı günlerdeki 0 için log tanımsız, geri dönüşümde sapma"]]))
    add("**Öneri: A ana yol, C yalnızca karşılaştırma denemesi.** Sınır her fold'da sadece o fold'un eğitim verisinden hesaplanır, "
        "test günlerine hiç dokunulmaz. C, aynı fold'larda A'dan belirgin iyi değilse A kalır.")
    add("**Karar (Oğuz): A ana yol.** C ve E, model aşamalarında aynı fold'larda yalnızca karşılaştırma için denenir. "
        "E yalnızca açık günlerde log ile uygulanır; kapalı günler takvimden 0 kalır.")
    return "\n\n".join(out) + "\n"


def main() -> None:
    REPORT.write_text(write_report(compute()), encoding="utf-8")
    print(f"Yazıldı: {REPORT}")


if __name__ == "__main__":
    main()
