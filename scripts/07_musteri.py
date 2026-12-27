"""Aşama 7: RFM segmentleri, geçişler, cohort, ciro yoğunlaşması ve geri kazanma listesi.

Çalıştırma: .venv/bin/python scripts/07_musteri.py (önce 01_temizlik.py)
Çıktılar: data/reports/musteri_raporu.md (müşteri numarası içermez); data/processed/ altında rfm, segments,
segment_transitions, cohorts, concentration parquet dosyaları ve geri_kazanma_listesi.csv.
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import customers as cu  # noqa: E402
from src.config import REPORTS_DIR, PROCESSED_DIR  # noqa: E402
from src.data import customer_rows  # noqa: E402
from src.panel import COUNTRIES as TURKISH  # noqa: E402
from src.report import gbp, gbp2, n, pct, table  # noqa: E402

REPORT = REPORTS_DIR / "musteri_raporu.md"
RULES = {
    cu.CHAMPION: "R, F ve M en az 4", cu.LOYAL: "R >= 3, F >= 4 veya M >= 4 (Şampiyon değil)", cu.GROWING: "R >= 3, en az 2 sipariş, F ve M en çok 3",
    cu.ONCE: "R >= 3, tek sipariş", cu.AT_RISK: "R <= 2, F >= 4 veya M >= 4", cu.SLEEPING: "R <= 2, F ve M en çok 3",
    cu.NEGATIVE: "Net ciro <= 0 veya dönemde yalnızca iade var",
}
ACTIONS = {  # öneridir, veriden çıkan sonuç değildir
    cu.CHAMPION: ("Elde tutmak", "Kişisel e-posta, telefon", "Yeni koleksiyonu herkesten önce görün, stok ayıralım", "Sonraki 90 günde sipariş veren oran"),
    cu.LOYAL: ("Sıklığı veya sepeti artırmak", "E-posta", "Sık aldığınız ürünlerin yanına gidenler; belli tutar üstüne avantaj", "Müşteri başına sipariş sayısı"),
    cu.GROWING: ("Düzenli müşteriye çevirmek", "E-posta otomasyonu", "Son siparişinizi tek tıkla yenileyin", "60 günde bir sonraki siparişi verenlerin oranı"),
    cu.ONCE: ("İkinci siparişi almak", "Sipariş sonrası e-posta serisi", "İkinci siparişe özel teklif, çok satanlar", "60 günde ikinci sipariş oranı"),
    cu.AT_RISK: ("Kaybetmeden geri çağırmak", "Telefon, kişisel e-posta", "Bir sorun mu oldu? Size özel fiyat listesi", "Yeniden sipariş veren oran ve geri gelen ciro"),
    cu.SLEEPING: ("Düşük maliyetle denemek", "Toplu e-posta", "Sizi özledik: yeni sezon ürünleri", "Yeniden aktivasyon oranı, abonelikten çıkma oranı"),
    cu.NEGATIVE: ("İade nedenini anlamak", "Müşteri hizmetleri", "Siparişinizde ne ters gitti?", "İade nedeni bilinen müşteri oranı"),
}


def compute() -> dict:
    tx = pd.read_parquet(PROCESSED_DIR / "transactions.parquet")
    rows = customer_rows(tx)
    win = {w: cu.window(rows, *b) for w, b in cu.WINDOWS.items()}
    raw = {w: cu.rfm(win[w], cu.WINDOWS[w][1]) for w in win}
    cuts = cu.thresholds(raw[1])
    tables = {w: cu.add_segments(raw[w], cuts) for w in raw}
    seg = {w: cu.segment_table(win[w], tables[w]) for w in tables}
    trans = cu.transitions(tables[1], tables[2])
    coh = cu.cohorts(rows)
    back = cu.winback(rows, tables, cuts, cu.WINDOWS[2][1])
    if (trans["from"].value_counts().reindex(cu.SEGMENTS).fillna(0) != seg[1].customers).any() or (trans["to"].value_counts().reindex(cu.SEGMENTS).fillna(0) != seg[2].customers).any():
        raise ValueError("Geçiş tablosu segment sayılarıyla tutmuyor.")
    for w in tables:
        if round(seg[w].revenue.sum(), 2) != round(win[w].amount.sum(), 2) or seg[w].customers.sum() != win[w].customer_id.nunique():
            raise ValueError(f"Pencere {w}: segment toplamı müşterili net ciroyla tutmuyor.")
    natural = cu.natural_return(rows, tables[1], tables[2], cu.WINDOWS[1][1])
    home = cu.home_country(rows)
    lands = {k: x.assign(country=x.country.map(TURKISH)) for k, x in cu.by_country(rows, tables, trans, home).items()}
    for w in tables:
        part = lands["segments"][lands["segments"].year == w].groupby("segment")[["customers", "revenue"]].sum().reindex(cu.SEGMENTS)
        if (part.customers != seg[w].customers).any() or (part.revenue - seg[w].revenue).abs().max() > .005:
            raise ValueError(f"Pencere {w}: ülke toplamları segment toplamlarıyla tutmuyor.")
    return dict(lands=lands, home=home, natural=natural, tx=tx, rows=rows, win=win, cuts=cuts, tables=tables, seg=seg, trans=trans, coh=coh, back=back,
                conc={w: cu.concentration(t) for w, t in tables.items()}, summary=summary(trans, coh, rows))


def summary(trans: pd.DataFrame, coh: pd.DataFrame, rows: pd.DataFrame) -> dict:
    """Rapor ve defterin ortak özet sayıları."""
    before = trans[trans.orders_1.fillna(0) > 0]
    lost, new = trans[trans.lost], trans[trans["from"] == cu.NEW]
    top = before[before["from"] == cu.CHAMPION]
    full = coh[coh.month < pd.Period("2011-12")]

    def curve(start, end):
        c = full[(full.index.get_level_values("cohort") >= pd.Period(start)) & (full.index.get_level_values("cohort") <= pd.Period(end))].groupby("age")
        return c["active"].sum() / c["size"].sum()

    early = rows[(rows.day < cu.WINDOWS[1][0]) & (rows.line_type == "sale")].customer_id.unique()
    return dict(new_seen=int(new.index.isin(early).sum()), second=cu.second_order_within(rows, "2010-01-01", "2010-11-30"),
                buyers=len(before), before_revenue=before.revenue_1.sum(), lost=lost, new=new, new_revenue=new.revenue_2.sum(),
                buyers_2=int((trans.orders_2.fillna(0) > 0).sum()), only_returns=int(lost.segment_2.notna().sum()),
                champions=len(top), champions_stay=int((top.to == cu.CHAMPION).sum()), champions_rev=(top.revenue_1.sum(), top.revenue_2.sum()),
                dec09=curve("2009-12", "2009-12"), y2010=curve("2010-01", "2010-11"), y2011=curve("2010-12", "2011-10"))


def change(a: float, b: float) -> str:
    return pct(b / a - 1) if a > 0 else "-"


def write_report(r: dict) -> str:
    out = ["# Müşteri raporu (Aşama 7)", "Bu dosyayı `scripts/07_musteri.py` üretir. Müşteri numarası içermez; müşteri düzeyindeki dosyalar yalnızca `data/processed` içindedir."]
    add = out.append
    s, seg, tx, S = r["summary"], r["seg"], r["tx"], cu.SEGMENTS
    label = {w: f"{a:%d.%m.%Y} - {b:%d.%m.%Y}" for w, (a, b) in cu.WINDOWS.items()}

    add("## 1. Kapsam: hangi ciro analizin içinde?")
    lines = []
    parts = {f"{w}. yıl ({label[w]})": tx[tx.day.between(*cu.WINDOWS[w])] for w in (1, 2)} | {"1-9 Aralık 2009 (pencere dışı)": tx[tx.day < cu.WINDOWS[1][0]]}
    for name, t in parts.items():
        inside = customer_rows(t).amount.sum()
        anon = t[t.customer_id.isna()].amount.sum()
        if abs(t.amount.sum() - inside - anon) > .005:
            raise ValueError("Kapsam tablosu toplamı tutmuyor.")
        lines.append([name, gbp(t.amount.sum()), gbp(inside), gbp(anon), pct(anon / t.amount.sum()), gbp(t[t.is_reversal & (t.line_type == "sale")].amount.sum())])
    add(table(["Dönem", "Net ciro", "Müşterili (analizde)", "Müşteri numarası yok", "Payı", "Aynı gün geri alınan satış"], lines))
    add("Aynı gün geri alınan siparişler çıkarıldı; satış ve iptali birbirini sıfırladığı için neti değiştirmez. 9 Aralık 2011 yarım gündür. Referans tarih her pencerenin son günü.")

    add("## 2. RFM puanları ve segment kuralları")
    c = r["cuts"]
    f = lambda v: f"{v:.0f}"  # noqa: E731
    add("Puan sınırları **yalnızca ilk yılın** net cirosu artı olan müşterilerinden geldi ve iki yıla da aynen uygulandı.")
    add(table(["Ölçü", "Puan 1", "Puan 2", "Puan 3", "Puan 4", "Puan 5"], [
        ["R: son siparişten geçen gün", f"> {f(c['recency'][3])}", f"<= {f(c['recency'][3])}", f"<= {f(c['recency'][2])}", f"<= {f(c['recency'][1])}", f"<= {f(c['recency'][0])}"],
        ["F: sipariş sayısı"] + [f"<= {f(v)}" for v in c["orders"]] + [f"> {f(c['orders'][3])}"],
        ["M: net ciro"] + [f"<= {gbp(v)}" for v in c["revenue"]] + [f"> {gbp(c['revenue'][3])}"]]))
    add(table(["Segment", "Kural"], [[k, RULES[k]] for k in S]))
    neg = r["tables"]
    add("Kurallar sonuçlar görülmeden yazıldı; her müşteri tek segmentte. \"Tek siparişliler\" yalnızca o yıla bakar: yeni müşteri olduğu kesin değildir.")
    add("**Net cirosu sıfır veya eksi olanlar** silinmedi, puanlanmadı, kendi segmentinde toplandı; yoksa toplam ciroyla tutmazdı. "
        + " ".join(f"{w}. yıl: {n((t.segment == cu.NEGATIVE).sum())} müşteri, {gbp(t.revenue[t.segment == cu.NEGATIVE].sum())}; {n((t.orders == 0).sum())} tanesinin o yıl hiç siparişi yok, yalnızca önceki alışların iadesi var." for w, t in neg.items()))

    add("## 3. Segmentler")
    for w in (1, 2):
        add(f"### {w}. yıl ({label[w]})")
        add(table(["Segment", "Müşteri", "Müşteri payı", "Net ciro", "Ciro payı", "Medyan sepet"], [
            [k, n(x.customers), pct(x.customer_share), gbp(x.revenue), pct(x.revenue_share), gbp(x.median_basket)] for k, x in seg[w].iterrows()]
            + [["**Toplam**", n(seg[w].customers.sum()), "%100", gbp2(seg[w].revenue.sum()), "%100", "-"]]))
    a, b = seg[1], seg[2]
    add("### 2. yılda değişim")
    add(table(["Segment", "Müşteri", "Değişim", "Net ciro", "Değişim", "Ciro payı", "Medyan sepet, değişim"], [
        [k, f"{n(a.customers[k])} → {n(b.customers[k])}", change(a.customers[k], b.customers[k]), f"{gbp(a.revenue[k])} → {gbp(b.revenue[k])}", change(a.revenue[k], b.revenue[k]),
         f"{pct(a.revenue_share[k])} → {pct(b.revenue_share[k])}", change(a.median_basket[k], b.median_basket[k])] for k in S]
        + [["**Toplam**", f"{n(a.customers.sum())} → {n(b.customers.sum())}", change(a.customers.sum(), b.customers.sum()), f"{gbp(a.revenue.sum())} → {gbp(b.revenue.sum())}", change(a.revenue.sum(), b.revenue.sum()), "-", "-"]]))
    add("Medyan sepet: sipariş başına satış tutarının medyanı, iptaller düşülmeden.")

    add("## 4. Geçişler: 1. yılın müşterileri 2. yılda nerede?")
    t = pd.crosstab(r["trans"]["from"], r["trans"]["to"]).reindex(index=S + [cu.NEW], columns=S + [cu.ABSENT], fill_value=0)
    gone = s["lost"].groupby("from").size().reindex(t.index, fill_value=0)
    add(table(["1. yıl ↓ / 2. yıl →"] + list(t.columns) + ["Toplam", "Kaybedilen"], [[k] + [n(v) for v in x] + [n(x.sum()), n(gone[k])] for k, x in t.iterrows()]
              + [["**Toplam**"] + [n(v) for v in t.sum()] + [n(t.to_numpy().sum()), n(gone.sum())]]))
    lost = s["lost"]
    ghosts = int((r["tables"][1].orders == 0).sum())
    add(f"Satır ve sütun toplamları bölüm 3'teki segment sayılarına eşittir. **Kaybedilen** ayrı sayılır: 1. yılda sipariş verip 2. yılda vermeyen {n(len(lost))} müşteri; "
        f"{n(len(lost) - s['only_returns'])} tanesinin 2. yılda hiç hareketi yok, {n(s['only_returns'])} tanesinin yalnızca iadesi var.")
    add(f"Kayıp oranının paydası 1. yılda en az bir sipariş veren {n(s['buyers'])} müşteri: {pct(len(lost) / s['buyers'])}. 1. yıl tablosundaki {n(len(r['tables'][1]))} müşterinin {n(ghosts)} tanesi o yıl hiç sipariş vermedi (yalnızca iade), "
        "bu yüzden kaybedilmiş sayılamaz ve paydada yer almaz.")
    add(f"Yeni gelen: 1. yıl penceresinde hiç hareketi yok. {n(s['new_seen'])} tanesi 1-9 Aralık 2009'da sipariş vermiş, yani aslında eski müşteri.")
    g = lost.groupby("from").revenue_1.agg(["size", "sum"]).reindex(S, fill_value=0)
    base = r["trans"][r["trans"].orders_1.fillna(0) > 0].groupby("from").revenue_1.agg(["size", "sum"]).reindex(S)
    add("### Kaybedilenler ve 1. yıldaki ciroları")
    rows = [[k, n(g["size"][k]), pct(g["size"][k] / base["size"][k]), gbp(g["sum"][k]), pct(g["sum"][k] / base["sum"][k]) if base["sum"][k] > 0 else "-"] for k in S]
    add(table(["1. yıl segmenti", "Kaybedilen", "Segmentin yüzdesi", "1. yıldaki cirosu", "Segment cirosunun yüzdesi"],
              rows + [["**Toplam**", n(len(lost)), pct(len(lost) / s["buyers"]), gbp(lost.revenue_1.sum()), pct(lost.revenue_1.sum() / s["before_revenue"])]]))
    add(f"1. yılın {n(s['champions'])} Şampiyonundan {n(s['champions_stay'])} tanesi ({pct(s['champions_stay'] / s['champions'])}) 2. yılda da Şampiyon. Bu grubun cirosu {gbp(s['champions_rev'][0])} iken {gbp(s['champions_rev'][1])} oldu ({change(*s['champions_rev'])}). "
        "En iyileri seçip ertesi yıla bakınca bir miktar düşüş doğaldır; hepsi memnuniyetsizlik anlamına gelmez.")
    add(f"Yeni gelen {n(len(s['new']))} müşteri, o yılın {n(s['buyers_2'])} alıcısının {pct(len(s['new']) / s['buyers_2'])} kadarı; getirdikleri ciro {gbp(s['new_revenue'])} ({pct(s['new_revenue'] / b.revenue.sum())}).")

    add("## 5. Ciro kaç müşteriye bağlı?")
    add(table(["En büyük", "Müşteri, 1. yıl", "Ciro payı, 1. yıl", "Müşteri, 2. yıl", "Ciro payı, 2. yıl"], [
        [pct(x.share).replace(",0", ""), n(x.customers), pct(x.revenue_share), n(y.customers), pct(y.revenue_share)] for x, y in zip(r["conc"][1].itertuples(), r["conc"][2].itertuples())]))
    add("Payda müşterili net ciro. Veride toptancı/perakende etiketi olmadığı için böyle bir ayrım yapılmadı.")

    add("## 6. Cohort: ilk sipariş ayına göre tekrar satın alma")
    coh = r["coh"]
    ret = coh.retention.unstack()
    ages = list(range(1, 13))
    mark = {pd.Period("2009-12"): " (*)", pd.Period("2011-12"): " (**)"}

    def cell(co, k):
        v = ret.loc[co].get(k)
        if pd.isna(v):
            return ""
        return f"{100 * v:.0f}" + ("**" if co + k == pd.Period("2011-12") else "")

    add("Hücre: o cohort'un kaçta kaçı (%) k ay sonra sipariş verdi.")
    add(table(["Cohort", "Müşteri"] + [f"+{k}" for k in ages], [[f"{co}{mark.get(co, '')}", n(coh.loc[(co, 0), "size"])] + [cell(co, k) for k in ages] for co in ret.index]))
    add("(*) Gerçek yeni müşteri değil: veri 1 Aralık 2009'da başlıyor, eski müşteriler de burada \"ilk kez\" görünüyor. Aynı etki azalarak 2010'un ilk aylarına da sızar.\n\n(**) Aralık 2011 yalnızca 9 günlük; bu aya düşen oranlar eksik.")
    add("### Özet")
    add(table(["Cohort grubu"] + [f"+{k} ay" for k in (1, 2, 3, 6, 11)], [
        [name] + [pct(s[key][k]) if k in s[key].index and ok(k) else "-" for k in (1, 2, 3, 6, 11)]
        for name, key, ok in (("Aralık 2009 (*)", "dec09", lambda k: True), ("Ocak - Kasım 2010", "y2010", lambda k: True), ("Aralık 2010 - Ekim 2011", "y2011", lambda k: k == 1))]))
    add("Gruplar müşteri sayısıyla ağırlıklı. Son grup için yalnızca +1 ay verildi; sonraki aylarda bütün cohort'lar tam gözlenmiyor.")
    add(f"**Ertesi ay dönmemek kaybetmek değildir:** Ocak-Kasım 2010 arasında ilk siparişini veren {n(s['second'][1])} müşterinin {pct(s['second'][0])} kadarı 365 gün içinde yeniden sipariş verdi.")
    add("### Cohort cirosu")
    total = coh.revenue.groupby(level="cohort").sum()
    y = coh.assign(year=[m.year for m in coh.month]).groupby([coh.index.get_level_values("cohort"), "year"]).revenue.sum().unstack(fill_value=0)
    first = coh.revenue.xs(0, level="age")
    add(table(["Cohort", "Müşteri", "İlk ay", "Bugüne kadar", "Müşteri başına", "2011'deki ciro"], [
        [f"{co}{mark.get(co, '')}", n(coh.loc[(co, 0), "size"]), gbp(first[co]), gbp(total[co]), gbp(total[co] / coh.loc[(co, 0), "size"]), gbp(y.loc[co, 2011])] for co in total.index]))
    k0 = pd.Period("2009-12")
    add(f"Aralık 2009 cohort'u bütün cohort cirosunun {pct(total[k0] / total.sum())} kadarı. Eski cohort'ların toplamı daha uzun süreyi kapsar; \"müşteri başına\" sütunu cohort'lar arasında doğrudan karşılaştırılmaz.")
    add(f"Mutabakat: cohort toplamı {gbp2(total.sum())} + ilk siparişinden önceki aya düşen iadeler {gbp2(coh.attrs['before_first_order'])} + hiç siparişi olmayanların iadeleri {gbp2(coh.attrs['never_ordered'])} = müşterili net ciro {gbp2(r['rows'].amount.sum())}.")

    add("## 7. Geri kazanma listesi")
    bk = r["back"]
    add(f"Kural: iki yıldan birinde M = 5 (yıllık net ciro > {gbp(c['revenue'][3])}) ve 9 Aralık 2011 itibarıyla son siparişin üstünden {f(c['recency'][2])} günden fazla geçmiş. Liste `data/processed/geri_kazanma_listesi.csv` içinde, git'e girmez.")
    add(table(["Öncelik", "Müşteri", "En iyi yıllarındaki toplam ciro", "Tek siparişi olan"], [
        [name, n(len(q)), gbp(q.best_year_revenue.sum()), n((q.orders == 1).sum())] for name, q in
        ((f"1: {f(c['recency'][3])} günden uzun süredir yok", bk[bk.priority == 1]), (f"2: {f(c['recency'][2])}-{f(c['recency'][3])} gündür yok", bk[bk.priority == 2]), ("**Toplam**", bk))]))
    add("Bu tutar geri kazanılacak ciro tahmini değildir; müşterilerin geçmişte bir yılda bıraktığı cirodur. 2. öncelik, seyrek ama düzenli alan müşterileri de içerebilir.")

    add("### Kampanya olmadan kaç kişi dönüyor?")
    nat, last = r["natural"], cu.WINDOWS[1][1]
    add(f"1. yılın sonunda ({last:%d.%m.%Y}) segmentte olanların, izleyen 60 günde ({last + pd.Timedelta(days=1):%d.%m.%Y} - {last + pd.Timedelta(days=60):%d.%m.%Y}) en az bir sipariş verenleri. Paneldeki geri kazanma hesabının varsayılanıdır.")
    add(table(["Segment", "Müşteri", "60 günde dönen", "Oran", "Ortalama sepet, 2. yıl"], [[k, n(x.customers), n(x.returned), pct(x.rate), gbp(x.mean_basket)] for k, x in nat.iterrows()]))
    add("Bu 60 gün yılbaşı kapanışını (24 Aralık - 3 Ocak) içerir; başka bir mevsimde oran farklı çıkabilir. Dönenlerin arasında bilmediğimiz bir kampanyadan etkilenenler de olabilir.")

    add("### Müşteriler hangi ülkede?")
    many = r["rows"].groupby("customer_id").country.nunique()
    two = r["rows"][r["rows"].customer_id.isin(many.index[many > 1])]
    moved = two[two.country.astype(str) != two.customer_id.map(r["home"])].amount.sum()
    add(f"Segment, müşterinin bütün alışverişinden hesaplanır; ülkeye göre yeniden kurulmaz. {n((many > 1).sum())} müşteri birden fazla ülkeden sipariş vermiş. Her biri bir kez, bütün veride en çok alışveriş yaptığı ülkede sayılır ve cirosunun tamamı o ülkeye yazılır "
        f"(başka ülkeye ait {gbp(moved)}). Böylece ülkelerin müşteri ve ciro toplamı bütün ülkelerle kuruşu kuruşuna tutar. Paneldeki Genel Bakış ise ciroyu siparişin ülkesine yazar ve müşteri numarası olmayan siparişleri de içerir.")
    t2 = r["lands"]["totals"].query("year == 2").sort_values("customers", ascending=False)
    big = t2[t2.customers >= 30]
    rest = t2[t2.customers < 30]
    add(table(["Ülke, 2. yıl", "Müşteri", "Net ciro"], [[x.country, n(x.customers), gbp(x.revenue)] for x in big.itertuples()] + [[f"30'dan az müşterili {len(rest)} ülke", n(rest.customers.sum()), gbp(rest.revenue.sum())], ["**Toplam**", n(t2.customers.sum()), gbp2(t2.revenue.sum())]]))

    add("## 8. Segment başına pazarlama önerisi")
    add("**Bunlar veriden çıkan sonuç değil, öneridir.** Veride kanal, kampanya veya iletişim izni bilgisi yok; etkileri ancak kontrol gruplu bir testle ölçülebilir.")
    add(table(["Segment", "Amaç", "Kanal", "Mesaj", "Ölçülecek metrik"], [[k, *ACTIONS[k]] for k in S]))
    return "\n\n".join(out) + "\n"


def main() -> None:
    r = compute()
    REPORT.write_text(write_report(r), encoding="utf-8")
    frames = {
        "rfm": pd.concat([t.assign(year=w) for w, t in r["tables"].items()]).reset_index(),
        "segments": pd.concat([t.assign(year=w) for w, t in r["seg"].items()]).reset_index(),
        "segment_transitions": r["trans"].groupby(["from", "to"]).agg(customers=("to", "size"), lost=("lost", "sum"), revenue_1=("revenue_1", "sum"), revenue_2=("revenue_2", "sum")).reset_index(),
        "cohorts": r["coh"].reset_index().assign(cohort=lambda x: x.cohort.astype(str), month=lambda x: x.month.astype(str)),
        "natural_return": r["natural"].reset_index(),
        **{f"country_{k}": x for k, x in r["lands"].items()},
        "concentration": pd.concat([t.assign(year=w) for w, t in r["conc"].items()]),
    }
    for name, frame in frames.items():
        frame.attrs = {}
        frame.to_parquet(PROCESSED_DIR / f"{name}.parquet", index=False)
    r["back"].to_csv(PROCESSED_DIR / "geri_kazanma_listesi.csv", index=False, float_format="%.2f")
    print(f"Yazıldı: {REPORT}")


if __name__ == "__main__":
    main()
