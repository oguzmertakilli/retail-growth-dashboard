"""Aşama 8A: son 12 tam haftada beklentinin altında ve üstünde kalan ürün ve ülkeler.

Çalıştırma: .venv/bin/python scripts/08_urun_ulke.py (önce 01_temizlik.py)
Çıktılar: data/reports/urun_ulke_raporu.md, data/processed/products.parquet ve countries.parquet
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import products as pr  # noqa: E402
from src.config import REPORTS_DIR, PROCESSED_DIR  # noqa: E402
from src.panel import COUNTRIES as TURKISH  # noqa: E402
from src.report import gbp, n, pct, table  # noqa: E402

REPORT = REPORTS_DIR / "urun_ulke_raporu.md"


def compute() -> dict:
    tx = pd.read_parquet(PROCESSED_DIR / "transactions.parquet")
    start, end = pr.period(tx.day.max())
    out = {"start": start, "end": end, "tx": tx}
    for key, by in (("products", "stock_code"), ("countries", "country")):
        t, out["growth"] = pr.compare(tx, by, start, end, pr.LIMITS[by])
        old = tx[tx.day.between(start - pr.YEAR, end - pr.YEAR)]
        t["customers_last_year"] = old.groupby(by).customer_id.nunique().reindex(t.index).fillna(0).astype(int)
        t["first_sale"] = pr.first_sale(tx, by).reindex(t.index)
        t["earlier_change"] = pr.earlier_change(tx, by, start).reindex(t.index)
        out[key] = t
    out["products"].insert(0, "name", pr.names(tx).reindex(out["products"].index).fillna("(açıklama yok)"))
    named = [TURKISH.get(c, c) for c in out["countries"].index]
    missing = [c for c in out["countries"].index[out["countries"].status != pr.SMALL] if c not in TURKISH]
    if missing:
        raise ValueError(f"Türkçe adı olmayan ülke: {missing}")
    out["countries"].insert(0, "name", named)
    return out


def write_report(r: dict) -> str:
    out = ["# Ürün ve ülke raporu (Aşama 8A)", "Bu dosyayı `scripts/08_urun_ulke.py` üretir."]
    add = out.append
    p, c, g, d = r["products"], r["countries"], r["growth"], lambda t: f"{t:%d.%m.%Y}"
    now, old = (r["tx"][r["tx"].day.between(r["start"] - k * pr.YEAR, r["end"] - k * pr.YEAR)].amount.sum() for k in (0, 1))
    add("## 1. Yöntem")
    add(f"- Dönem: son 12 tam hafta (pazartesi-pazar), {d(r['start'])} - {d(r['end'])}. Karşılaştırma: 364 gün öncesi, {d(r['start'] - pr.YEAR)} - {d(r['end'] - pr.YEAR)}.\n"
        f"- Toplam net ciro {gbp(old)} iken {gbp(now)} oldu: {pct(g - 1)}. **Beklenti = geçen yılki ciro x {f'{g:.3f}'.replace('.', ',')}**. Beklentinin altında kalan alarmdır.\n"
        "- \"Yeni\": geçen yılın aynı haftalarında satışı yok. \"Satış yok\": bu dönemde hiç satışı yok.\n"
        "- \"Küçük tabandan\": geçen yıl satılmış, ama beklentisi aşağıdaki sınırın altında; bu yılki cirosu sınırı geçmiş. Ayrı listelenir, çünkü yüzde değişimi güvenilir değil.\n"
        "- **Stok durumunu bilmiyoruz.** Satışın durması talebin bittiğini de, ürünün tükendiğini veya kataloğdan çıktığını da gösterebilir.\n"
        "- Ürün tablosunda indirim satırları yok; ürüne bağlanamıyorlar.")
    q = r["tx"][r["tx"].day.between(r["start"] - pr.YEAR, r["end"] - pr.YEAR)]
    lines = q[q.line_type == "sale"].groupby(["stock_code", "invoice"]).amount.sum()
    orders = q[q.line_type == "sale"].groupby("invoice").amount.sum()
    rows = []
    for name, t, by in (("Ürün", p, "stock_code"), ("Ülke", c, "country")):
        big = t[t.expected >= pr.LIMITS[by]]
        rows.append([name, gbp(pr.LIMITS[by]), f"{n(len(big))} / {n((t.last_year != 0).sum())}", pct(big.last_year.sum() / t.last_year.sum())])
    add("### Alt sınır (12 haftalık beklenti)")
    add(table(["", "Sınır", "Sınırı geçen", "Geçen yılki cironun payı"], rows))
    add(f"Sınırlar yalnızca geçen yılın dağılımına bakılarak seçildi. Üründe bir siparişteki tek satır 100 seferin 99'unda {gbp(lines.quantile(.99))} altında; £1.000'in altındaki ürünlerde birkaç satır sonucu ters çevirebilir. "
        f"Ülkede ortalama sipariş {gbp(orders.mean())}, sınır yaklaşık 10 sipariş. \"Yeni\" ve \"küçük tabandan\" gruplarında sınır bu yılki ciroya uygulanır.")
    add("### Tek müşteri etkisi")
    add("Farkla aynı yöndeki bütün müşteri hareketlerinin içinde en büyük müşterinin payı; %50 ve üstü işaretlenir. İlk denenen ölçüt payı net farka bölüyordu. Çok müşterili ülkelerde iniş ve çıkışlar birbirini götürdüğü için pay %100'ü aşıyordu, sonuç görüldükten sonra düzeltildi.")

    add("## 2. Genel tablo")
    for name, t in (("Ürün", p), ("Ülke", c)):
        s = t.groupby("status").agg(size=("gap", "size"), actual=("actual", "sum"), gap=("gap", "sum"), single=("single_customer", "sum")).reindex([pr.ALARM, pr.NONE, pr.GROWING, pr.LOW_BASE, pr.NEW, pr.SMALL]).fillna(0)
        add(f"### {name}")
        add(table(["Durum", "Adet", "Bu yılki ciro", "Beklentiden fark", "Tek müşteri etkisi"], [[k, n(x["size"]), gbp(x.actual), gbp(x.gap), n(x.single)] for k, x in s.iterrows()]))
    al, new = p[p.status == pr.ALARM], p[p.status == pr.NEW]
    add(f"**Alarm sayısı yanıltmasın:** beklenti hesaplanan ürünlerin çoğu alarmda, çünkü {n(len(new))} yeni ürün dönem cirosunun {pct(new.actual.sum() / p.actual.sum())} kadarını ({gbp(new.actual.sum())}) aldı. "
        "Ürün yelpazesi yenilenirken eski ürünlerin ortalama olarak düşmesi beklenir. Bu yüzden listeyi adede göre değil, kaybın büyüklüğüne göre okumak gerekir.")
    e = al.earlier_change
    add(f"**Düşüş önceden başlamış mıydı?** Yılın önceki aylarıyla karşılaştırılabilen {n(e.notna().sum())} alarmın {n((e < 0).sum())} tanesi ({pct((e < 0).sum() / e.notna().sum())}) ocak-eylülde de geçen yılın altındaydı, "
        f"{n((e >= 0).sum())} tanesi ise büyüyordu. İlk grup modası geçen ürüne uyuyor, ikincisi ani düşüşe; ama stok verisi olmadan ikisi de kanıtlanamaz. Yalnızca ürünün iki yılda da satışta olduğu haftalar sayılır; ortak süresi {pr.MIN_WEEKS} haftadan kısa olan {n(e.isna().sum())} ürün \"bilinmiyor\".")
    old_start, old_end = r["start"] - pr.YEAR, r["end"] - pr.YEAR
    late = p[(p.first_sale > old_start + pd.Timedelta(days=6)) & (p.first_sale <= old_end)]
    k = late.groupby("status").gap.agg(["size", "sum"])
    before = int((new.first_sale < old_start).sum())
    add("### Satışa başlama tarihi karşılaştırmayı bozuyor mu?")
    add(f"Geçen yılki 12 haftanın içinde satışa başlayan ürünün tabanı eksiktir, beklentisi olduğundan düşük çıkar. Bu durumda {n(k['size'][pr.ALARM])} alarm (kayıpları olduğundan küçük görünür, liste dışı kalmazlar) ve "
        f"{n(k['size'][pr.GROWING])} büyüyen ürün var (büyümelerinin, toplam {gbp(k['sum'][pr.GROWING])}, bir kısmı eksik tabandan gelebilir). "
        f"\"Yeni\" sayılan {n(len(new))} ürünün {n(before)} tanesi daha önce satılmış. Veri 1 Aralık 2009'da başladığı için daha eski satışlar görülemez.")

    def listing(t, count=15, earlier=False):
        return table(["", "Bu yıl", "Beklenti", "Fark", "Fark %", "Geçen yılki müşteri", "En büyük müşterinin etkisi"] + ["Ocak-eylülde de düşüyordu"] * earlier, [
            [x["name"], gbp(x.actual), gbp(x.expected), gbp(x.gap), pct(x.gap / x.expected) if x.expected > 0 and x.status != pr.LOW_BASE else "-", n(x.customers_last_year), pct(x.top1_share) + (" **tek müşteri**" if x.single_customer else "")]
            + ["bilinmiyor" if pd.isna(x.earlier_change) else "evet" if x.earlier_change < 0 else "hayır"] * earlier
            for _, x in t.head(count).iterrows()])

    add("## 3. Ülkeler")
    add("### Beklentinin altında")
    add(listing(c[c.status == pr.ALARM]))
    add("### Beklentinin üstünde")
    add(listing(c[c.status == pr.GROWING].sort_values("gap", ascending=False)))
    add("### Küçük tabandan büyüyenler")
    add(listing(c[c.status == pr.LOW_BASE].sort_values("gap", ascending=False)))
    add("## 4. Ürünler (her listede ilk 15)")
    for title, st, asc in (("Satış yok", pr.NONE, True), ("Büyüyen", pr.GROWING, False), ("Küçük tabandan", pr.LOW_BASE, False), ("Yeni", pr.NEW, False)):
        add(f"### {title}")
        add(listing(p[p.status == st].sort_values("gap", ascending=asc)))
    first = al.sort_values("gap").head(10)
    add(f"## 5. Beklentinin altındaki ürünler: tam liste ({n(len(al))})")
    add(f"Sterlin olarak en büyük kayıptan küçüğe. Panelde \"Önce bunlara bak\" başlığıyla yalnızca ilk 10 gösterilir; bu 10 ürün toplam {gbp(-first.gap.sum())}, bütün alarmlardaki kaybın {pct(first.gap.sum() / al.gap.sum())} kadarıdır. "
        f"\"Ocak-eylülde de düşüyordu\": {r['start'].year} başından {d(r['start'] - pd.Timedelta(days=1))} tarihine kadarki ciro, 364 gün öncesinin altındaydı; geçen yıl ortasında satışa başlayan ürün iki yılda da o tarihten itibaren sayılır. \"Bilinmiyor\": karşılaştırılabilir süre {pr.MIN_WEEKS} haftadan kısa.")
    add(listing(al.sort_values("gap"), len(al), earlier=True))
    return "\n\n".join(out) + "\n"


def main() -> None:
    r = compute()
    REPORT.write_text(write_report(r), encoding="utf-8")
    for k in ("products", "countries"):
        r[k].rename_axis("code").reset_index().to_parquet(PROCESSED_DIR / f"{k}.parquet", index=False)
    print(f"Yazıldı: {REPORT}")


if __name__ == "__main__":
    main()
