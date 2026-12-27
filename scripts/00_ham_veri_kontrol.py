"""Aşama 0: ham veri kontrolü.

Excel'i okur, sayar ve data/reports/ham_veri_raporu.md dosyasını yazar.
Hiçbir satırı silmez veya düzeltmez; temiz veri dosyası üretmez.

Çalıştırma: .venv/bin/python scripts/00_ham_veri_kontrol.py
"""
import hashlib
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import config  # noqa: E402
from src.config import REPORTS_DIR, NON_PRODUCT, RAW_COLUMNS, RAW_XLSX  # noqa: E402
from src.data import read_raw  # noqa: E402
from src.report import gbp, n, pct, table  # noqa: E402

REPORT = REPORTS_DIR / "ham_veri_raporu.md"

UK_HOLIDAYS = pd.to_datetime(config.UK_HOLIDAYS)
EASTER_SUNDAYS = pd.to_datetime(config.EASTER_SUNDAYS)
DAYS_TR = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- hesap -------------------------------------------------------------------
def row_ids(df: pd.DataFrame) -> pd.DataFrame:
    """Satırları karşılaştırmak için metne çevirir; boş hücreler birbirine eşittir."""
    return pd.DataFrame({
        c: df[c].astype(object).where(df[c].notna(), "<boş>").astype(str) for c in RAW_COLUMNS
    })


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    """Yardımcı sütun ekler, ham sütunlara dokunmaz."""
    inv = df["Invoice"].astype(str)
    code = df["StockCode"].astype(str).str.strip().str.upper()
    out = df.assign(
        inv=inv, code=code, rev=df["Quantity"] * df["Price"],
        day=df["InvoiceDate"].dt.normalize(),
        cancel=inv.str.startswith("C"), bad_debt=inv.str.startswith("A"),
        no_cust=df["Customer ID"].isna(),
    )
    out["sale"] = ~out.cancel & ~out.bad_debt & (out.rev > 0)
    group = {c: g for g, codes in NON_PRODUCT.items() for c in codes}
    out["np_group"] = code.map(group)
    out.loc[code.str.startswith("GIFT"), "np_group"] = "Hediye çeki"
    return out


def match_cancellations(d: pd.DataFrame) -> pd.DataFrame:
    """Her iptali; aynı müşteri, kod, adet ve fiyattaki en yakın önceki satışla eşler."""
    keys = ["Customer ID", "code", "qty", "Price"]
    cols = keys + ["InvoiceDate", "inv", "rev", "Description"]
    c = d[d.cancel & ~d.no_cust].assign(qty=lambda x: -x.Quantity)[cols]
    s = d[d.sale & ~d.no_cust].assign(qty=lambda x: x.Quantity)[keys + ["InvoiceDate", "inv"]]
    s = s.rename(columns={"inv": "sale_inv"}).assign(sale_time=s.InvoiceDate)
    m = pd.merge_asof(
        c.sort_values("InvoiceDate"), s.sort_values("InvoiceDate"),
        on="InvoiceDate", by=keys, direction="backward",
    )
    m["gap"] = m.InvoiceDate - m.sale_time
    return m


# --- rapor -------------------------------------------------------------------
def build_report(sheets: dict[str, pd.DataFrame], digest: str) -> str:
    names = list(sheets)
    if len(names) != 2:
        raise ValueError(f"İki sayfa bekleniyordu, {len(names)} bulundu: {names}")
    a, b = sheets.values()
    for name, df in sheets.items():
        if list(df.columns) != RAW_COLUMNS:
            raise ValueError(f"{name}: beklenmeyen sütunlar {list(df.columns)}")

    out = [
        "# Ham veri raporu (Aşama 0)",
        "Bu dosyayı `scripts/00_ham_veri_kontrol.py` üretir. Ham veride hiçbir satır "
        "silinmedi veya düzeltilmedi.",
        f"Kaynak: UCI Online Retail II (Chen, D.), CC BY 4.0. Dosya: `data/raw/{RAW_XLSX.name}`  \n"
        f"SHA-256: `{digest}`",
    ]
    add = out.append

    # 1-2. Sayfalar, sütunlar, eksikler
    add("## 1. Sayfalar ve tarih aralığı")
    add(table(["Sayfa", "Satır", "Fatura", "İlk kayıt", "Son kayıt"], [
        [k, n(len(v)), n(v.Invoice.astype(str).nunique()), v.InvoiceDate.min(), v.InvoiceDate.max()]
        for k, v in sheets.items()
    ]))
    add(f"İki sayfa alt alta: **{n(len(a) + len(b))} satır**.")

    add("## 2. Sütunlar, tipler ve eksik değerler")
    add(table(["Sütun", "Tip", "Hücre türleri", f"Eksik ({names[0]})", f"Eksik ({names[1]})"], [
        [c, " / ".join(sorted({str(a[c].dtype), str(b[c].dtype)})),
         ", ".join(sorted({t.__name__ for df in (a, b) for t in df[c].dropna().map(type).unique()})),
         f"{n(a[c].isna().sum())} ({pct(a[c].isna().mean())})",
         f"{n(b[c].isna().sum())} ({pct(b[c].isna().mean())})"]
        for c in RAW_COLUMNS
    ]))
    add("`Invoice` ve `StockCode` sayı ve metin karışık geliyor; temizlikte ikisi de metne çevrilmeli.")

    # 3. Çakışma
    start, end = b.InvoiceDate.min(), a.InvoiceDate.max()
    oa, ob = a[a.InvoiceDate >= start], b[b.InvoiceDate <= end]
    ca, cb = (row_ids(x).value_counts() for x in (oa, ob))
    diff = int(ca.sub(cb, fill_value=0).abs().sum())
    if diff:
        raise ValueError(f"Çakışan dönem iki sayfada aynı değil ({diff} satır); rapor varsayımı geçersiz.")
    over_rev = (oa.Quantity * oa.Price).sum()
    add("## 3. İki sayfanın çakıştığı dönem")
    add(table(["Ölçüm", names[0], names[1]], [
        ["Satır", n(len(oa)), n(len(ob))],
        ["Fatura", n(oa.Invoice.astype(str).nunique()), n(ob.Invoice.astype(str).nunique())],
        ["Net tutar", gbp(over_rev), gbp((ob.Quantity * ob.Price).sum())],
    ]))
    add(f"Çakışma **{start} - {end}** arasında. İki sayfadaki satırlar bire bir aynı (fark: {diff} satır). "
        f"Düzeltilmezse {n(len(oa))} satır ve {gbp(over_rev)} iki kez sayılır.")

    d = enrich(pd.concat([a[a.InvoiceDate < start], b], ignore_index=True))
    gross = d.loc[d.sale, "rev"].sum()
    add(f"> **Bundan sonraki bütün sayılar çakışan dönemi bir kez sayar: {n(len(d))} satır.** "
        "Bu yalnızca raporlama içindir, veri dosyası değişmedi.")
    add(table(["Tutar", "GBP"], [
        ["Brüt satış (iptal ve A faturası hariç, tutarı pozitif satırlar)", gbp(gross)],
        ["İptaller (C faturaları)", gbp(d.loc[d.cancel, "rev"].sum())],
        ["Şüpheli alacak kayıtları (A faturaları)", gbp(d.loc[d.bad_debt, "rev"].sum())],
        ["Net toplam (bütün satırlar)", gbp(d.rev.sum())],
    ]))
    add("Brüt satışın içinde kargo ve manuel kayıtlar da var (bölüm 7).")

    # 4. Tekrarlar
    ids = row_ids(d)
    dup = ids.duplicated()
    adjacent = dup & (ids == ids.shift()).all(axis=1)
    all_dup = row_ids(pd.concat([a, b], ignore_index=True)).duplicated().sum()
    add("## 4. Tam tekrar eden satırlar")
    add("Sekiz sütunun tamamı aynıysa tekrar sayılır. İlk satır değil, fazladan gelenler sayılır.")
    add(table(["Ölçüm", "Değer"], [
        ["İki sayfa alt alta konunca toplam tekrar", n(all_dup)],
        ["Sayfa çakışmasından gelen", n(all_dup - dup.sum())],
        ["Aynı fatura içinde kalan tekrar", f"{n(dup.sum())} satır, {n(d.loc[dup, 'inv'].nunique())} fatura"],
        ["Bunların net tutarı", f"{gbp(d.loc[dup, 'rev'].sum())} (net toplamın {pct(d.loc[dup, 'rev'].sum() / d.rev.sum())} kadarı)"],
        ["Bir önceki satırın aynısı olan", n(adjacent.sum())],
        ["Araya başka ürün girmiş olan", n(dup.sum() - adjacent.sum())],
    ]))
    add("Veri, aynı fatura içindeki tekrarın çift kayıt mı yoksa aynı ürünün iki kez okutulması mı "
        "olduğunu söylemiyor. Çoğunun arasına başka ürün girmesi ikinci ihtimalle uyumlu, ama kanıt değil.")

    # 5. İptaller
    c = d[d.cancel]
    m = match_cancellations(d)
    found = m[m.gap.notna()]
    add("## 5. İptaller")
    add(table(["Ölçüm", "Değer"], [
        ["C ile başlayan satır", f"{n(len(c))} ({pct(len(c) / len(d))})"],
        ["İptal faturası", n(c.inv.nunique())],
        ["Toplam iptal tutarı", f"{gbp(c.rev.sum())} (brüt satışın {pct(-c.rev.sum() / gross)} kadarı)"],
        ["Bunun ürünlere ait kısmı", gbp(c.loc[c.np_group.isna(), "rev"].sum())],
        ["Bunun ürün olmayan kodlara ait kısmı", gbp(c.loc[c.np_group.notna(), "rev"].sum())],
        ["Müşteri numarası olmayan iptal satırı", n(c.no_cust.sum())],
        ["Miktarı pozitif olan iptal satırı", n((c.Quantity > 0).sum())],
        ["Fatura no harfle başlayan diğer satırlar", f"{n(d.bad_debt.sum())} (A faturası, \"Adjust bad debt\")"],
    ]))
    add("### Satışıyla eşleşen iptaller")
    add("Eşleşme: aynı müşteri, kod, adet ve fiyat; iptalden önceki en yakın satış. Kısmi iadeler eşleşmez. "
        "Aynı satış birden fazla iptalle eşleşebilir, bu yüzden tutarlar üst sınırdır.")
    add(table(["Süre", "İptal satırı", "Tutar"], [
        [label, n((found.gap <= pd.Timedelta(days=k)).sum()), gbp(found.loc[found.gap <= pd.Timedelta(days=k), "rev"].sum())]
        for label, k in [("1 gün içinde", 1), ("7 gün içinde", 7), ("30 gün içinde", 30), ("Herhangi bir süre", 9999)]
    ] + [["Eşleşmeyen (müşterisi belli)", n(m.gap.isna().sum()), gbp(m.loc[m.gap.isna(), "rev"].sum())]]))
    add("### En büyük 10 satış satırı")
    top = d[d.sale].nlargest(10, "rev")
    add(table(["Fatura", "Tarih", "Kod", "Açıklama", "Adet", "Fiyat", "Tutar"], [
        [r.inv, r.InvoiceDate, r.code, r.Description, n(r.Quantity), f"{r.Price:.2f}", gbp(r.rev)] for r in top.itertuples()
    ]))
    add("### En büyük 10 iptal satırı")
    low = c.nsmallest(10, "rev").merge(found[["inv", "code", "rev", "sale_inv", "gap"]].drop_duplicates(["inv", "code", "rev"]), how="left", on=["inv", "code", "rev"])
    add(table(["Fatura", "Tarih", "Kod", "Açıklama", "Adet", "Tutar", "Eşleşen satış"], [
        [r.inv, r.InvoiceDate, r.code, r.Description, n(r.Quantity), gbp(r.rev),
         "-" if pd.isna(r.gap) else f"{r.sale_inv} ({str(r.gap).replace('days', 'gün')} önce)"] for r in low.itertuples()
    ]))

    # 6. Fiyat ve miktar
    zero, neg = d.Price == 0, d.Price < 0
    nq = ~d.cancel & (d.Quantity < 0)
    add("## 6. Sıfır ve negatif fiyat, miktar")
    add(table(["Durum", "Satır", "Net tutar", "Not"], [
        ["Fiyat = 0", n(zero.sum()), gbp(d.loc[zero, "rev"].sum()), f"{n((zero & (d.Quantity > 0)).sum())} satırda miktar pozitif, {n((zero & ~d.no_cust).sum())} satırda müşteri var"],
        ["Fiyat < 0", n(neg.sum()), gbp(d.loc[neg, "rev"].sum()), f"{n((neg & d.bad_debt).sum())} tanesi A faturası"],
        ["0 < fiyat < 0,01", n(((d.Price > 0) & (d.Price < .01)).sum()), gbp(d.loc[(d.Price > 0) & (d.Price < .01), "rev"].sum()), "kodlar: " + ", ".join(d.loc[(d.Price > 0) & (d.Price < .01), "code"].unique())],
        ["Miktar = 0", n((d.Quantity == 0).sum()), gbp(0), ""],
        ["Miktar < 0, iptal", n((d.cancel & (d.Quantity < 0)).sum()), gbp(d.loc[d.cancel & (d.Quantity < 0), "rev"].sum()), ""],
        ["Miktar < 0, iptal değil", n(nq.sum()), gbp(d.loc[nq, "rev"].sum()), f"{n((nq & zero).sum())} tanesinin fiyatı 0, {n((nq & ~d.no_cust).sum())} tanesinde müşteri var"],
    ]))
    words = d.loc[nq, "Description"].dropna().astype(str).str.lower().str.strip().value_counts().head(10)
    add("İptal olmayan negatif miktarlarda en sık açıklamalar: " + ", ".join(f"{k} ({v})" for k, v in words.items())
        + ". Bunlar satış değil, stok düzeltmesi gibi duruyor.")

    # 7. Ürün olmayan kodlar
    add("## 7. Ürün olmayan kodlar")
    add("Liste bir öneridir. Büyük/küçük harf farkı (`M` ve `m`) birleştirildi.")
    rows = []
    for (g, code), x in d[d.np_group.notna()].groupby(["np_group", "code"], sort=False):
        desc = x.Description.dropna().mode()
        rows.append([g, code, desc.iloc[0] if len(desc) else "-", len(x), x.loc[x.sale, "rev"].sum(), x.rev.sum()])
    rows.sort(key=lambda r: (r[0], -r[3]))
    add(table(["Grup", "Kod", "En sık açıklama", "Satır", "Satış tutarı", "Net tutar"],
              [[g, k, t, n(r), gbp(s), gbp(v)] for g, k, t, r, s, v in rows]))
    np_ = d[d.np_group.notna()]
    add(f"Toplam: **{n(len(np_))} satır**, satış tutarı {gbp(np_.loc[np_.sale, 'rev'].sum())} "
        f"(brüt satışın {pct(np_.loc[np_.sale, 'rev'].sum() / gross)} kadarı), net tutar {gbp(np_.rev.sum())}.")
    odd = d[d.np_group.isna() & ~d.code.str.match(r"^\d{5}")]
    add(f"Kalıba uymayan ama ürün gibi görünen kodlar ({n(len(odd))} satır, net {gbp(odd.rev.sum())}): "
        + ", ".join(f"`{k}`" for k in sorted(odd.code.unique())) + ".")

    # 8. Müşteri numarası
    nc = d[d.no_cust]
    add("## 8. Müşteri numarası olmayan satırlar")
    add(table(["Ölçüm", "Değer"], [
        ["Satır", f"{n(len(nc))} ({pct(len(nc) / len(d))})"],
        ["Satış tutarı", f"{gbp(nc.loc[nc.sale, 'rev'].sum())} (brüt satışın {pct(nc.loc[nc.sale, 'rev'].sum() / gross)} kadarı)"],
        ["Fatura", n(nc.inv.nunique())],
        ["Müşterisi belli olan farklı müşteri", n(d["Customer ID"].nunique())],
    ]))

    # 9. Satışsız günler
    daily = d[d.sale].groupby("day").rev.sum()
    cal = pd.date_range(d.day.min(), d.day.max())
    empty = cal.difference(daily.index)
    weekday = empty[empty.day_of_week != 5]

    def reason(t):
        if t in UK_HOLIDAYS:
            return "resmi tatil"
        if t in EASTER_SUNDAYS:
            return "Paskalya pazarı"
        if (t.month, t.day) >= (12, 24) or (t.month, t.day) <= (1, 3):
            return "yılbaşı kapanışı"
        return "AÇIKLANAMADI"

    reasons = pd.Series([reason(t) for t in weekday], index=weekday)
    add("## 9. Satış olmayan günler")
    add(f"Takvimde {n(len(cal))} gün var; **{n(len(empty))} günde satış yok** "
        f"({n(len(cal.difference(d.day.unique())))} günde hiç kayıt yok).")
    add(table(["Gün", "Takvimde", "Satış olan", "Satışsız", "Ortalama brüt satış (satış olan gün)"], [
        [DAYS_TR[i], n((cal.day_of_week == i).sum()), n((daily.index.day_of_week == i).sum()),
         n((empty.day_of_week == i).sum()), gbp(daily[daily.index.day_of_week == i].mean())] for i in range(7)
    ]))
    sat = daily[daily.index.day_of_week == 5]
    add("Satış olan cumartesiler: " + (", ".join(f"{t.date()} ({gbp(v)})" for t, v in sat.items()) or "yok") + ".")
    add(f"Cumartesi dışındaki {n(len(weekday))} satışsız gün:")
    add(table(["Neden", "Gün sayısı", "Tarihler"], [
        [k, n(len(g)), ", ".join(str(t.date()) for t in g.index)] for k, g in reasons.groupby(reasons)
    ]))
    add("Tatil listesi elle yazıldı, veriden gelmiyor.")
    netday = d.groupby("day").rev.sum()
    add("Net tutarı negatif olan günler: " + (", ".join(f"{t.date()} ({gbp(v)})" for t, v in netday[netday < 0].items()) or "yok") + ".")

    # 10. Son günler ve aylar
    add("## 10. Son günler ve aylık görünüm")
    last = d[d.day >= d.day.max() - pd.Timedelta(days=11)].groupby("day")
    add(table(["Gün", "Fatura", "Brüt satış", "Net tutar", "Son kayıt saati"], [
        [f"{t.date()} {DAYS_TR[t.day_of_week]}", n(x.inv.nunique()), gbp(x.loc[x.sale, "rev"].sum()), gbp(x.rev.sum()),
         x.InvoiceDate.max().strftime("%H:%M")] for t, x in last
    ]))
    big = d[d.sale & (d.day == d.day.max())].nlargest(1, "rev").iloc[0]
    add(f"Son gün {d.InvoiceDate.max():%H:%M} saatinde bitiyor. O günün en büyük satırı {big.inv} "
        f"({gbp(big.rev)}); bu satır çıkınca günün brüt satışı {gbp(daily.iloc[-1] - big.rev)}.")
    add(table(["Ay", "Brüt satış", "İptal", "Net tutar (A faturaları dahil)"], [
        [p, gbp(x.loc[x.sale, "rev"].sum()), gbp(x.loc[x.cancel, "rev"].sum()), gbp(x.rev.sum())]
        for p, x in d.groupby(d.InvoiceDate.dt.to_period("M"))
    ]))
    add(f"Son ay yalnızca {d.InvoiceDate.max():%d.%m.%Y} gününe kadar.")

    # 11. Ülkeler
    ctry = d[d.sale].groupby("Country").rev.sum().sort_values(ascending=False)
    add("## 11. Ülkeler")
    add(f"{n(d.Country.nunique())} farklı değer var. Ülke olmayan değerler: "
        + ", ".join(f"{k} ({n((d.Country == k).sum())} satır)" for k in ["Unspecified", "European Community"]) + ".")
    add(table(["Ülke", "Brüt satış", "Pay"], [[k, gbp(v), pct(v / gross)] for k, v in ctry.head(8).items()]))
    return "\n\n".join(out) + "\n"


def main() -> None:
    before = sha256(RAW_XLSX)
    report = build_report(read_raw(), before)
    if sha256(RAW_XLSX) != before:
        raise RuntimeError("Ham dosya çalışma sırasında değişti.")
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(report, encoding="utf-8")
    print(f"Yazıldı: {REPORT}")


if __name__ == "__main__":
    main()
