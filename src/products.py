"""Ürün ve ülke: son 12 tam hafta, geçen yılın aynı haftalarına göre beklentinin neresinde?"""
import numpy as np
import pandas as pd

WEEKS = 12
YEAR = pd.Timedelta(days=364)  # haftanın günleri aynı kalsın
LIMITS = {"stock_code": 1_000.0, "country": 5_000.0}  # 12 haftalık beklenti (£); gerekçe: data/reports/urun_ulke_raporu.md
NEAR = .05  # beklentiden sapma bundan küçükse "beklentiye yakın" sayılır
SINGLE = .5  # farkla aynı yöndeki hareketin en az yarısı tek müşteriden geliyorsa işaretlenir
MIN_WEEKS = 8  # ocak-eylül karşılaştırması için en az ortak satış süresi
ALARM, GROWING, LOW_BASE, NEW, NONE, SMALL = "alarm", "büyüyen", "küçük tabandan", "yeni", "satış yok", "küçük"


def period(last_day: pd.Timestamp, weeks: int = WEEKS) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Verinin son gününe kadarki son tam (pazartesi-pazar) haftalar."""
    end = last_day - pd.Timedelta(days=(last_day.day_of_week + 1) % 7)
    return end - pd.Timedelta(days=7 * weeks - 1), end


def compare(tx: pd.DataFrame, by: str, start: pd.Timestamp, end: pd.Timestamp, limit: float) -> tuple[pd.DataFrame, float]:
    """Her ürün/ülke için gerçek, beklenti, durum ve farkın müşterilere dağılımı. (tablo, toplam değişim çarpanı) döner.

    Beklenti = geçen yılın cirosu x toplam cironun değişimi. Ürün tablosunda indirim satırları yoktur, çarpanda vardır.
    """
    now, old = tx[tx["day"].between(start, end)], tx[tx["day"].between(start - YEAR, end - YEAR)]
    growth = now["amount"].sum() / old["amount"].sum()
    if by == "stock_code":
        now, old = (x[x["line_type"] != "discount"] for x in (now, old))
    out = pd.DataFrame({"actual": now.groupby(by)["amount"].sum(), "last_year": old.groupby(by)["amount"].sum()}).fillna(0.0)
    sold = [x[x["line_type"] == "sale"].groupby(by).size().reindex(out.index, fill_value=0) > 0 for x in (now, old)]
    out["expected"] = out["last_year"] * growth
    out["gap"] = out["actual"] - out["expected"]
    out["status"] = np.select(
        [~sold[1] & (out["actual"] >= limit), ~sold[0] & (out["expected"] >= limit), (out["expected"] >= limit) & (out["gap"] < 0),
         (out["expected"] >= limit) & (out["gap"] > 0), sold[1] & (out["actual"] >= limit) & (out["gap"] > 0)], [NEW, NONE, ALARM, GROWING, LOW_BASE], default=SMALL)

    # Farkın müşterilere dağılımı: katkı = bu yılki ciro - geçen yılki ciro x çarpan. Katkıların toplamı farka eşittir.
    part = pd.concat([now.assign(part=now["amount"]), old.assign(part=-old["amount"] * growth)])
    part["who"] = part["customer_id"].fillna(-1)
    c = part.groupby([by, "who"])["part"].sum().reset_index()
    c["toward"] = c["part"] * np.sign(c[by].map(out["gap"]))  # farkla aynı yöndeki katkı artıdır
    c["toward"] = c["toward"].clip(lower=0)  # payda net fark değil, farkla aynı yöndeki toplam hareket; pay 0-1 arasında kalır
    moved = c.groupby(by)["toward"].sum().reindex(out.index)
    named = c[c["who"] != -1].sort_values("toward", ascending=False).groupby(by)["toward"]
    out["top1_share"] = named.first().reindex(out.index).fillna(0) / moved
    out["top2_share"] = named.apply(lambda s: s.head(2).sum()).reindex(out.index).fillna(0) / moved
    out["unknown_share"] = c[c["who"] == -1].set_index(by)["toward"].reindex(out.index).fillna(0) / moved
    out["single_customer"] = out["top1_share"] >= SINGLE
    return out.sort_values("gap"), float(growth)


def first_sale(tx: pd.DataFrame, by: str) -> pd.Series:
    """Verideki ilk satış günü. Veri 1 Aralık 2009'da başladığı için daha eski başlangıçlar görülemez."""
    return tx[tx["line_type"] == "sale"].groupby(by)["day"].min().rename("first_sale")


def earlier_change(tx: pd.DataFrame, by: str, start: pd.Timestamp) -> pd.Series:
    """Yılbaşından karşılaştırma dönemine kadarki cironun, 364 gün öncesine göre değişimi: düşüş önceden başlamış mıydı?

    Yalnızca iki yılda da satışta olunan haftalar: geçen yıl ortasında satışa başlayan ürün, bu yıl da o tarihin karşılığından
    itibaren sayılır. Karşılaştırılabilir süre MIN_WEEKS haftadan kısaysa boş kalır (bilinmiyor).
    """
    january = pd.Timestamp(year=start.year, month=1, day=4) - YEAR
    since = first_sale(tx, by).clip(lower=january)
    day, begin = tx["day"], tx[by].map(since)
    old = tx[(day >= begin) & (day < start - YEAR)].groupby(by)["amount"].sum()
    now = tx[(day >= begin + YEAR) & (day < start)].groupby(by)["amount"].sum()
    enough = (start - YEAR - since.reindex(old.index)).dt.days >= 7 * MIN_WEEKS
    return (now.reindex(old.index).fillna(0) / old.where((old > 0) & enough) - 1).rename("earlier_change")


def names(tx: pd.DataFrame) -> pd.Series:
    """Her ürün kodunun en sık geçen açıklaması."""
    s = tx[tx["line_type"] == "sale"].dropna(subset="description")
    return s.groupby("stock_code")["description"].agg(lambda d: d.value_counts().index[0]).str.strip().str.capitalize()
