"""Aşama 1: temizlik, günlük seri ve mutabakat.

Çıktılar: data/processed/{transactions,excluded,daily}.parquet ve data/reports/veri_kararlari.md
Çalıştırma: .venv/bin/python scripts/01_temizlik.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import data  # noqa: E402
from src.explore import jump_ratio  # noqa: E402
from src.config import REPORTS_DIR, EXCEPTIONS, PARTIAL_DAYS, PROCESSED_DIR  # noqa: E402
from src.report import gbp, gbp2, n, pct, table  # noqa: E402

REPORT = REPORTS_DIR / "veri_kararlari.md"
HIGH, LOW = 2.5, 0.4  # sıçrama eşiği: aynı haftanın gününün 9 haftalık medyanına oran


def cancellation_lag(ev: pd.DataFrame) -> pd.DataFrame:
    """Ürün iptallerini aynı müşteri, ürün, miktar ve fiyattaki en yakın önceki satışla eşler."""
    keys = ["customer_id", "stock_code", "units", "price"]
    x = ev[ev.customer_id.notna()].assign(units=lambda d: d.quantity.abs())
    c, s = (x[x.line_type == t].sort_values("invoice_date") for t in ("cancel", "sale"))
    m = pd.merge_asof(c[keys + ["invoice_date", "amount"]], s[keys + ["invoice_date"]].assign(sale_date=s.invoice_date),
                      on="invoice_date", by=keys)
    m = m[m.sale_date.notna()]
    return m.assign(days=(m.invoice_date.dt.normalize() - m.sale_date.dt.normalize()).dt.days,
                    other_month=m.invoice_date.dt.to_period("M") != m.sale_date.dt.to_period("M"))


def reconcile(raw: pd.DataFrame, dropped: pd.DataFrame, ev: pd.DataFrame) -> str:
    """Ham toplamdan temiz net ciroya; her adım C ve C dışı faturalara ayrılır."""
    def parts(x):
        return [len(x), x.loc[~x.is_cancel, "amount"].sum(), x.loc[x.is_cancel, "amount"].sum(), x.amount.sum()]

    balance = parts(raw)
    rows = [["**Ham toplam (iki sayfa alt alta)**", *balance]]
    steps = [("Çakışan dönemin ikinci kopyası (karar 1)", dropped)] + [
        (label, ev[ev.line_type == t]) for label, t in [
            ("Sıfır fiyatlı satırlar (karar 7)", "zero_price"),
            ("Platform, banka, komisyon, şüpheli alacak (karar 3)", "expense"),
            ("Numune ve test (karar 3)", "sample"),
            ("Manuel kayıtlar (karar 5)", "manual"),
            ("Hediye çekleri (karar 6)", "gift"),
            ("Kargo, ayrı sütuna taşındı (karar 4)", "shipping")]]
    for label, x in steps:
        p = parts(x)
        balance = [b - v for b, v in zip(balance, p)]
        rows.append([label, *(-v for v in p)])
    clean = parts(ev[ev.line_type.isin(data.KEPT)])
    if any(abs(b - c) > 0.01 for b, c in zip(balance, clean)):
        raise ValueError(f"Mutabakat tutmuyor: {balance} / {clean}")
    rows.append(["**Temiz net ciro**", *clean])
    return table(["Adım", "Satır", "C dışı faturalar", "C faturaları", "Net tutar"],
                 [[r[0], n(r[1]), *(gbp2(v) for v in r[2:])] for r in rows])


def write_report(raw, dropped, ev, daily) -> str:
    by = {t: g for t, g in ev.groupby("line_type")}
    tx = ev[ev.line_type.isin(data.KEPT)]
    rev = tx[tx.is_reversal]
    rs, rc = rev[rev.line_type == "sale"], rev[rev.line_type == "cancel"]
    e = EXCEPTIONS[0]
    ex = ev[(ev.invoice == e["invoice"])]
    partial = daily[daily.is_partial_day]
    fc = data.forecast_series(daily)
    open_days = fc[~fc.is_closed]
    dup = ev.duplicated(list(data.COLUMNS.values())) & ev.line_type.isin(data.KEPT)
    ship = by["shipping"]

    def eff(*types):
        x = ev[ev.line_type.isin(types)]
        return n(-len(x)), gbp(-x.amount.sum())

    out = ["# Veri kararları (Aşama 1)",
           "Bu dosyayı `scripts/01_temizlik.py` üretir. Kurallar `src/data.py`, listeler ve istisnalar `src/config.py` içinde. "
           "Ham dosya değişmedi; çıkarılan satırlar `data/processed/excluded.parquet` içinde duruyor."]
    add = out.append

    add("## 1. Kararlar ve etkileri")
    add("Satır ve tutar, kararın net ciroya etkisidir. Kararları Oğuz onayladı.")
    add(table(["#", "Karar", "Satır", "Net etki", "Neden"], [
        [1, "Çakışan dönem bir kez sayılır", n(-len(dropped)), gbp(-dropped.amount.sum()), "İki sayfadaki satırlar bire bir aynı"],
        [2, "Aynı fatura içindeki tekrarlar kalır", 0, gbp(0), f"Hata olduklarına kanıt yok. Kalan tekrar: {n(dup.sum())} satır, {gbp(ev.loc[dup, 'amount'].sum())}"],
        [3, "Gider, şüpheli alacak, numune ve test çıkar", *eff("expense", "sample"), "Müşteriye ürün satışı değil"],
        [4, "Kargo ürün cirosundan çıkar, ayrı sütunda durur", *eff("shipping"), f"Ürün talebini ölçmek için. Kargo neti {gbp(ship.amount.sum())}"],
        [5, "Manuel kayıtlar çıkar, bir istisna düzeltilir", *eff("manual"), "Ürüne bağlanamıyor; istisna bölüm 3'te"],
        [6, "Hediye çekleri çıkar, indirimler kalır", *eff("gift"), f"İndirim gerçek gelir kaybı: {n(len(by['discount']))} satır, {gbp(by['discount'].amount.sum())} ciroda kaldı"],
        [7, "Sıfır fiyatlı satırlar çıkar", *eff("zero_price"), "Stok düzeltmesi gibi; ciro etkisi yok"],
        [8, "Aynı gün geri alınan siparişler brütten, sepetten ve RFM'den çıkar", 0, gbp(rev.amount.sum()), f"Brüt satıştan {gbp(-rs.amount.sum())}; neti etkilemez (bölüm 4)"],
        [9, "Kapalı günler 0 yazılır ve takvimden işaretlenir", 0, gbp(0), f"{n(daily.is_closed.sum())} gün (bölüm 5)"],
        [10, "Yarım gün tahmin serisine girmez", 0, gbp(0), f"{', '.join(PARTIAL_DAYS)}: seriden {gbp(-partial.net_revenue.sum())}, temiz veride duruyor"],
    ]))
    add("Teknik düzeltme: ürün kodları büyük harfe çevrildi (`85123a` ile `85123A` aynı ürün). Tutarı etkilemez.")

    add("## 2. Mutabakat: ham toplamdan temiz toplama")
    add(reconcile(raw, dropped, ev))
    add("C faturası iptal demektir. \"C dışı\" sütunu A ile başlayan şüpheli alacak kayıtlarını da içerir. "
        f"Karar 5'teki istisna, manuel kayıtlardan ürün iptaline {gbp2(ex.amount.sum())} taşıdı; ham toplamı değiştirmedi.")
    add("### Temiz net cironun içi")
    add(table(["Kalem", "Tutar"], [
        ["Satış satırlarının toplamı", gbp2(by["sale"].amount.sum())],
        ["Aynı gün geri alınan siparişler", gbp2(-rs.amount.sum())],
        ["**Brüt satış** (`gross_sales`)", gbp2(daily.gross_sales.sum())],
        ["İptaller, aynı gün geri alınanlar hariç (`cancellations`)", gbp2(daily.cancellations.sum())],
        ["İndirimler (`discounts`)", gbp2(daily.discounts.sum())],
        ["**Temiz net ciro** (`net_revenue`)", gbp2(daily.net_revenue.sum())],
        ["Yarım gün", gbp2(-partial.net_revenue.sum())],
        ["**Tahmin serisinin toplamı**", gbp2(fc.net_revenue.sum())],
    ]))

    add("## 3. Elle düzeltilen istisna")
    s = e["set"]
    add(f"`{e['invoice']}`, kod `{e['stock_code']}` -> kod `{s['stock_code']}`, {s['quantity']} adet x £{s['price']:.2f}. {e['reason']}")

    keys = ["customer_id", "stock_code", "units", "day"]
    x = ev[ev.customer_id.notna()].assign(units=lambda d: d.quantity.abs())
    four = x[(x.line_type == "cancel")].merge(x[x.line_type == "sale"][keys].drop_duplicates(), on=keys)
    lines_total = ev[ev.line_type == "sale"].groupby("invoice").size()
    full = (rs.groupby("invoice").size() == lines_total.reindex(rs.invoice.unique())).sum()
    add("## 4. Aynı gün geri alınan siparişler")
    add("Kural: aynı müşteri, ürün, miktar ve gün. İki koşul eklendi: **fiyat aynı** ve **iptal satıştan sonra**. "
        "İptal satıştan önceyse fatura iptal edilip yeniden kesilmiştir, ikinci satış gerçektir. Her iptal tek bir satışla eşleşir.")
    add(table(["Ölçüm", "Değer"], [
        ["Dört koşulu sağlayan iptal satırı", n(len(four))],
        ["Altı koşulu sağlayan ve eşleşen", n(len(rc))],
        ["Etkilenen sipariş (fatura)", n(rs.invoice.nunique())],
        ["Bunlardan tamamı geri alınan", n(full)],
        ["Müşteri", n(rs.customer_id.nunique())],
        ["Brüt satıştan çıkan tutar", gbp(rs.amount.sum())],
        ["£1.000 ve üzeri satır", f"{n((rs.amount >= 1000).sum())} satır, {gbp(rs.loc[rs.amount >= 1000, 'amount'].sum())}"],
    ]))
    add("Kural büyüklüğe bakmaz. Tutarın çoğu birkaç dev siparişten, satırların çoğu küçük düzeltmelerden gelir. En büyük 5:")
    add(table(["Fatura", "Gün", "Kod", "Adet", "Tutar"], [
        [r.invoice, r.day.date(), r.stock_code, n(r.quantity), gbp(r.amount)] for r in rs.nlargest(5, "amount").itertuples()]))
    cust = data.customer_rows(tx)
    add(f"RFM girdisi (`customer_rows`): {n(len(cust))} satır, {n(cust.customer_id.nunique())} müşteri. "
        "Müşteri numarası olmayan satırlar ciroda kalır, burada yoktur.")

    odd_open = daily[daily.is_closed & (daily.orders > 0)]
    odd_zero = daily[~daily.is_closed & (daily.orders == 0)]
    add("## 5. Kapalı günler")
    add("`is_closed` satışa bakmaz; cumartesi, resmi tatil, Paskalya pazarı ve 24 Aralık - 3 Ocak kuralından gelir. "
        "Bu yüzden gelecek 6 hafta için de kurulabilir.")
    add(table(["Neden", "Gün"], [[k, n(v)] for k, v in daily[daily.is_closed].closed_reason.value_counts().items()]))
    add(f"Takvim ile veri karşılaştırması: takvimde kapalı ama satış olan gün {n(len(odd_open))} "
        f"({', '.join(f'{t.date()}, {gbp(v)}' for t, v in odd_open.net_revenue.items()) or 'yok'}); "
        f"takvimde açık ama satış olmayan gün {n(len(odd_zero))}. "
        "Varsayım: yılbaşı kapanışının tarihleri iki yılın verisine bakılarak yazıldı.")

    raw_net = ev.groupby("day").amount.sum()
    lag = cancellation_lag(ev)
    add("## 6. Net ciro günlük olarak ne kadar oynak?")
    add("İptal, satış gününe değil iptal faturasının gününe yazılır. Satışıyla eşleştirilebilen "
        f"{n(len(lag))} ürün iptalinde (toplam {n(len(by['cancel']))}): {pct((lag.days > 0).mean())} kadarı başka bir güne, "
        f"{pct(lag.other_month.mean())} kadarı başka bir aya yazılmış. Medyan gecikme {n(lag.days.median())} gün.")
    ratios = {c: jump_ratio(open_days[c]) for c in ("net_revenue", "gross_sales")}
    flags = {c: (r > HIGH) | (r < LOW) for c, r in ratios.items()}
    share = -open_days.cancellations / open_days.gross_sales
    neg = raw_net[raw_net < 0]
    add(f"Aşağıdaki karşılaştırma {n(len(open_days))} açık günü kapsar (kapalı ve yarım günler hariç). "
        f"Sıçrama: günün, aynı haftanın gününün 9 haftalık medyanının {HIGH:g} katını aşması veya {LOW:g} katının altında kalması.".replace("2.5", "2,5").replace("0.4", "0,4"))
    add(table(["Ölçüm", "Net ciro", "Brüt satış"], [
        ["Negatif gün, temizlikten önce", f"{n(len(neg))} ({', '.join(str(t.date()) for t in neg.index)})", "-"],
        ["Negatif gün, temizlikten sonra", n((daily.net_revenue < 0).sum()), n((daily.gross_sales < 0).sum())],
        ["Sıçrayan gün", n(flags["net_revenue"].sum()), n(flags["gross_sales"].sum())],
        ["Medyana oranın standart sapması", *(f"{ratios[c].std():.3f}".replace(".", ",") for c in ratios)],
        ["Günlük ortalama", *(gbp(open_days[c].mean()) for c in ratios)],
        ["Varyasyon katsayısı (std / ortalama)", *(pct(open_days[c].std() / open_days[c].mean()) for c in ratios)],
    ]))
    add(f"İptallerin günlük brüt satışa oranı: medyan {pct(share.median())}, en yüksek {pct(share.max())} ({share.idxmax().date()}). "
        f"Oranın %10'u geçtiği gün sayısı: {n((share > .1).sum())}. "
        f"Net ile brüt arasındaki korelasyon: {open_days.net_revenue.corr(open_days.gross_sales):.3f}.".replace("0.", "0,"))
    either = flags["net_revenue"] | flags["gross_sales"]
    add("Sıçrayan günler (oran = medyanın kaç katı):")
    add(table(["Gün", "Brüt satış", "İptal", "Net ciro", "Net oranı", "Brüt oranı"], [
        [f"{t.date()}", gbp(r.gross_sales), gbp(r.cancellations), gbp(r.net_revenue),
         *(f"{ratios[c][t]:.2f}".replace(".", ",") for c in ratios)] for t, r in open_days[either].iterrows()]))
    add("İptalin net ciroyu en çok düşürdüğü 5 gün:")
    add(table(["Gün", "Brüt satış", "İptal", "Net ciro", "İptal oranı"], [
        [str(t.date()), gbp(r.gross_sales), gbp(r.cancellations), gbp(r.net_revenue), pct(share[t])]
        for t, r in open_days.nsmallest(5, "cancellations").iterrows()]))
    top = {c: set(np.log(r).abs().nlargest(10).index) for c, r in ratios.items()}
    add("## 7. Tahmin hedefi: net ciro")
    add("Kararı Oğuz verdi. **Hedef günlük net ciro; brüt satış panelde yanında gösterilir.** Gerekçe:")
    add(f"- Temizlikten sonra net cirosu negatif gün sayısı: {n((daily.net_revenue < 0).sum())}.\n"
        f"- Net ve brüt neredeyse aynı oynaklıkta (bölüm 6). En büyük 10 sıçramanın {len(top['net_revenue'] & top['gross_sales'])} tanesi iki seride de aynı.\n"
        "- Yönetici elde kalan parayla karar verir.")
    add(f"Bedeli: iptaller geçmiş satışlara ait olabilir, bu yüzden net ciro o günün talebini birebir göstermez. "
        f"İptallerin brüt satışın %20'sini aştığı gün sayısı: {n((share > .2).sum())}.")
    return "\n\n".join(out) + "\n"


def main() -> None:
    first, second = (data.standardize(x) for x in data.read_raw().values())
    combined, dropped = data.combine_sheets(first, second)
    tx, ev = data.clean(combined)
    daily = data.daily_series(ev)
    if abs(tx.amount.sum() - daily.net_revenue.sum()) > 0.01:
        raise ValueError("Günlük seri temiz satırlarla tutmuyor.")
    raw = pd.concat([first, second], ignore_index=True)
    report = write_report(raw, dropped, ev, daily)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    tx.to_parquet(PROCESSED_DIR / "transactions.parquet", index=False)
    ev[~ev.line_type.isin(data.KEPT)].to_parquet(PROCESSED_DIR / "excluded.parquet", index=False)
    daily.to_parquet(PROCESSED_DIR / "daily.parquet")
    REPORT.write_text(report, encoding="utf-8")
    print(f"Yazıldı: {REPORT} ve {PROCESSED_DIR}/*.parquet")


if __name__ == "__main__":
    main()
