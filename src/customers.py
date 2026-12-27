"""RFM segmentleri, segment geçişleri, cohort ve ciro yoğunlaşması.

Girdi her yerde data.customer_rows çıktısıdır. Sipariş = satış faturası; net ciro = satış + iptal + indirim.
"""
import numpy as np
import pandas as pd

WINDOWS = {  # iki eşit, 365 günlük pencere
    1: (pd.Timestamp("2009-12-10"), pd.Timestamp("2010-12-09")),
    2: (pd.Timestamp("2010-12-10"), pd.Timestamp("2011-12-09")),
}
CHAMPION, LOYAL, GROWING, ONCE, AT_RISK, SLEEPING, NEGATIVE = SEGMENTS = [
    "Şampiyonlar", "Sadıklar", "Gelişenler", "Tek siparişliler", "Riskteki değerliler", "Uykudakiler", "Net cirosu sıfır veya eksi",
]
ABSENT, NEW = "2. yılda yok", "Yeni gelen"


def window(rows: pd.DataFrame, start, end) -> pd.DataFrame:
    return rows[rows["day"].between(start, end)]


def rfm(rows: pd.DataFrame, end: pd.Timestamp) -> pd.DataFrame:
    """Pencere içinde hareketi olan her müşteri için recency (gün), sipariş sayısı ve net ciro."""
    sale = rows[rows["line_type"] == "sale"].groupby("customer_id")
    out = pd.DataFrame({"revenue": rows.groupby("customer_id")["amount"].sum()})
    out["orders"] = sale["invoice"].nunique().reindex(out.index, fill_value=0)
    out["recency"] = (end - sale["day"].max()).dt.days.reindex(out.index)
    return out


def active(table: pd.DataFrame) -> pd.Series:
    """Puanlanan müşteriler: en az bir sipariş ve kuruşa yuvarlanınca artı net ciro."""
    return (table["orders"] > 0) & (table["revenue"].round(2) > 0)


def thresholds(table: pd.DataFrame) -> dict[str, np.ndarray]:
    """R, F, M için %20, %40, %60 ve %80 sınırları. Yalnızca ilk pencereyle çağrılır."""
    t = table[active(table)]
    return {c: t[c].quantile([.2, .4, .6, .8]).to_numpy() for c in ("recency", "orders", "revenue")}


def add_segments(table: pd.DataFrame, cuts: dict[str, np.ndarray]) -> pd.DataFrame:
    """1-5 puan ve tek segment. Kurallar sırayla bakılır, ilk uyan geçerlidir."""
    ok = active(table)
    out = table.copy()
    # Sınırın üstündeki değer bir üst puanı alır; recency'de az gün iyi olduğu için ters çevrilir.
    out["R"] = 5 - np.searchsorted(cuts["recency"], table["recency"].fillna(np.inf), side="left")
    out["F"] = 1 + np.searchsorted(cuts["orders"], table["orders"], side="left")
    out["M"] = 1 + np.searchsorted(cuts["revenue"], table["revenue"], side="left")
    valuable = (out["F"] >= 4) | (out["M"] >= 4)
    rules = [
        (NEGATIVE, ~ok),
        (AT_RISK, (out["R"] <= 2) & valuable),
        (SLEEPING, out["R"] <= 2),
        (ONCE, out["orders"] == 1),
        (CHAMPION, (out["R"] >= 4) & (out["F"] >= 4) & (out["M"] >= 4)),
        (LOYAL, valuable),
    ]
    out["segment"] = np.select([r for _, r in rules], [s for s, _ in rules], default=GROWING)
    out[["R", "F", "M"]] = out[["R", "F", "M"]].astype("Int64").where(ok, pd.NA)
    return out


def segment_table(rows: pd.DataFrame, table: pd.DataFrame) -> pd.DataFrame:
    """Segment başına müşteri, net ciro, pay ve medyan sepet (sipariş başına satış tutarı, iptal düşülmeden)."""
    g = table.groupby("segment")
    out = pd.DataFrame({"customers": g.size(), "orders": g["orders"].sum(), "revenue": g["revenue"].sum()}).reindex(SEGMENTS, fill_value=0)
    out["customer_share"], out["revenue_share"] = out["customers"] / out["customers"].sum(), out["revenue"] / out["revenue"].sum()
    basket = rows[rows["line_type"] == "sale"].groupby(["customer_id", "invoice"])["amount"].sum().reset_index()
    out["median_basket"] = basket.groupby(basket["customer_id"].map(table["segment"]))["amount"].median().reindex(SEGMENTS)
    return out


def transitions(first: pd.DataFrame, second: pd.DataFrame) -> pd.DataFrame:
    """İki yılın segmentleri. İki tablodaki herkes içindedir, bu yüzden satır ve sütun toplamları segment sayılarına eşittir.

    lost: 1. yılda sipariş verip 2. yılda vermeyen. 2. yılda yalnızca iadesi olan da kayıptır, ama hareketi olduğu için
    tabloda kendi segmentinde görünür; bu yüzden 'lost' sayısı 'ABSENT' sütunundan farklıdır.
    """
    out = first[["segment", "orders", "revenue"]].join(second[["segment", "orders", "revenue"]], how="outer", suffixes=("_1", "_2"))
    out["from"], out["to"] = out["segment_1"].fillna(NEW), out["segment_2"].fillna(ABSENT)
    out["lost"] = (out["orders_1"].fillna(0) > 0) & (out["orders_2"].fillna(0) == 0)
    return out


def concentration(table: pd.DataFrame, shares=(.01, .10, .20)) -> pd.DataFrame:
    """En büyük %x müşterinin net cirodaki payı (müşteri sayısı yukarı yuvarlanır)."""
    r = table["revenue"].sort_values(ascending=False)
    counts = [int(np.ceil(round(s * len(r), 9))) for s in shares]
    return pd.DataFrame({"share": shares, "customers": counts, "revenue": [r.iloc[:k].sum() for k in counts],
                         "revenue_share": [r.iloc[:k].sum() / r.sum() for k in counts]})


def cohorts(rows: pd.DataFrame) -> pd.DataFrame:
    """İlk sipariş ayı x geçen ay: aktif müşteri, oran ve net ciro. Hiç siparişi olmayan müşteri dışarıda kalır."""
    sale = rows[rows["line_type"] == "sale"]
    first = sale.groupby("customer_id")["day"].min().dt.to_period("M")
    r = rows[rows["customer_id"].isin(first.index)]
    month = r["day"].dt.to_period("M")
    cohort = r["customer_id"].map(first)
    r = r.assign(month=month, cohort=cohort, age=(month.dt.year - cohort.dt.year) * 12 + month.dt.month - cohort.dt.month)
    last = rows["day"].max().to_period("M")
    index = pd.MultiIndex.from_tuples([(c, k) for c in sorted(first.unique()) for k in range((last - c).n + 1)], names=["cohort", "age"])
    out = pd.DataFrame({"active": r[r["line_type"] == "sale"].groupby(["cohort", "age"])["customer_id"].nunique(),
                        "revenue": r.groupby(["cohort", "age"])["amount"].sum()})
    out = out.reindex(index).fillna(0)  # yalnızca iade olan ayda aktif müşteri 0'dır
    # Veri başlamadan önceki alışın iadesi, müşterinin buradaki ilk siparişinden önceki bir aya düşebilir.
    out.attrs = {"before_first_order": float(r.loc[r["age"] < 0, "amount"].sum()),
                 "never_ordered": float(rows.loc[~rows["customer_id"].isin(first.index), "amount"].sum())}
    out["size"] = out.index.get_level_values("cohort").map(first.value_counts())
    out["retention"] = out["active"] / out["size"]
    out["month"] = [c + k for c, k in out.index]
    return out


def second_order_within(rows: pd.DataFrame, start, end, days: int = 365) -> tuple[float, int]:
    """İlk siparişi [start, end] arasında olanlardan, izleyen günlerde başka bir gün yeniden sipariş verenlerin oranı."""
    sale = rows[rows["line_type"] == "sale"]
    first = sale.groupby("customer_id")["day"].min()
    first = first[first.between(start, end)]
    if pd.Timestamp(end) + pd.Timedelta(days=days) > rows["day"].max():
        raise ValueError("Bazı müşteriler bu süre boyunca gözlenmedi.")
    gap = (sale["day"] - sale["customer_id"].map(first)).dt.days
    return sale.loc[gap.between(1, days), "customer_id"].nunique() / len(first), len(first)


def natural_return(rows: pd.DataFrame, first: pd.DataFrame, second: pd.DataFrame, end: pd.Timestamp, days: int = 60) -> pd.DataFrame:
    """Kampanya olmadan dönenler: end gününde segmentte olanların kaçı izleyen günlerde (end hariç) sipariş verdi.

    mean_basket: ikinci pencerenin sipariş başına ortalama satış tutarı (segment_table'daki medyanın yanına).
    """
    if end + pd.Timedelta(days=days) > WINDOWS[2][1]:
        raise ValueError("Bazı müşteriler bu süre boyunca gözlenmedi.")
    sale = rows[rows["line_type"] == "sale"]
    back = sale.loc[sale["day"].between(end + pd.Timedelta(days=1), end + pd.Timedelta(days=days)), "customer_id"].unique()
    out = pd.DataFrame({"customers": first.groupby("segment").size(), "returned": first[first.index.isin(back)].groupby("segment").size()}).reindex(SEGMENTS).fillna(0).astype(int)
    out["rate"] = out["returned"] / out["customers"]
    basket = window(sale, *WINDOWS[2]).groupby(["customer_id", "invoice"])["amount"].sum().reset_index()
    out["mean_basket"] = basket.groupby(basket["customer_id"].map(second["segment"]))["amount"].mean().reindex(SEGMENTS)
    return out.rename_axis("segment")


def home_country(rows: pd.DataFrame) -> pd.Series:
    """Her müşteri için tek ülke: bütün veride en çok satış tutarının olduğu ülke. Böylece ülke toplamları genel toplamla tutar."""
    x = rows.assign(sale=rows["amount"].where(rows["line_type"] == "sale", 0.0), size=rows["amount"].abs())
    x = x.groupby(["customer_id", "country"], observed=True)[["sale", "size"]].sum().reset_index()
    x = x.sort_values(["customer_id", "sale", "size", "country"], ascending=[True, False, False, True])
    return x.drop_duplicates("customer_id").set_index("customer_id")["country"].astype(str)


def by_country(rows: pd.DataFrame, tables: dict[int, pd.DataFrame], trans: pd.DataFrame, home: pd.Series) -> dict[str, pd.DataFrame]:
    """Segment, geçiş ve kendiliğinden dönüş tabloları ülke ülke. Segment, müşterinin bütün alışverişinden gelir; ülkeye göre yeniden hesaplanmaz."""
    win = {w: window(rows, *b) for w, b in WINDOWS.items()}
    parts = {"segments": [], "natural_return": [], "totals": []}
    for land in sorted(home.unique()):
        ids = home.index[home == land]
        t = {w: tables[w][tables[w].index.isin(ids)] for w in tables}
        for w, table in t.items():
            if len(table):
                s = segment_table(win[w][win[w]["customer_id"].isin(ids)], table).reset_index()
                parts["segments"].append(s[s["customers"] > 0].assign(year=w, country=land))
                parts["totals"].append(pd.DataFrame({"country": [land], "year": w, "customers": len(table), "revenue": table["revenue"].sum(), "largest": table["revenue"].max()}))
        nat = natural_return(rows[rows["customer_id"].isin(ids)], t[1], t[2], WINDOWS[1][1]).reset_index()
        parts["natural_return"].append(nat[(nat["customers"] > 0) | nat["mean_basket"].notna()].assign(country=land))
    out = {k: pd.concat(v, ignore_index=True) for k, v in parts.items()}
    out["segments"] = out["segments"].drop(columns=["orders", "customer_share", "revenue_share"])
    x = trans.assign(country=trans.index.map(home))
    out["transitions"] = x.groupby(["country", "from", "to"]).agg(customers=("to", "size"), lost=("lost", "sum")).reset_index()
    return out


def winback(rows: pd.DataFrame, tables: dict[int, pd.DataFrame], cuts: dict[str, np.ndarray], end: pd.Timestamp) -> pd.DataFrame:
    """Pencerelerden birinde M = 5 olup son siparişi R <= 2 sınırından eski müşteriler."""
    sale = rows[rows["line_type"] == "sale"]
    last = sale.groupby("customer_id")["day"].max()
    limit, long = cuts["recency"][2], cuts["recency"][3]
    best = pd.DataFrame({w: t["revenue"].where(t["M"] == 5) for w, t in tables.items()})
    keep = best.index[best.notna().any(axis=1)].intersection(last.index[(end - last).dt.days > limit])
    orders = sale.groupby(["customer_id", "invoice"])["amount"].sum().reset_index()
    out = pd.DataFrame({
        "country": sale.groupby("customer_id")["country"].agg(lambda s: s.mode().iloc[0]), "last_order": last, "days_since": (end - last).dt.days,
        "best_year_revenue": best.max(axis=1), "total_revenue": rows.groupby("customer_id")["amount"].sum(),
        "orders": orders.groupby("customer_id").size(), "median_basket": orders.groupby("customer_id")["amount"].median(),
    }).loc[keep]
    out.insert(3, "priority", np.where(out["days_since"] > long, 1, 2))  # 1: R = 1, uzun süredir yok; 2: R = 2, yeni uzaklaşıyor
    return out.sort_values(["priority", "best_year_revenue"], ascending=[True, False]).rename_axis("customer_id").reset_index()
