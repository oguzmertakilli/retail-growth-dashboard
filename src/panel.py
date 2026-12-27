"""Panelin filtreli hesapları. Yalnızca app/data/ içindeki haftalık özetlerle çalışır; ham veri okumaz, model eğitmez.

Zaman birimi "parça"dır: pazartesi başlayan hafta. "Son 12 ay" penceresi hafta ortasında başladığı için 10 Aralık haftaları
iki parçaya bölünür; böylece pencere toplamları raporlarla kuruşu kuruşuna tutar.
Sipariş sayısı haftalar ve ülkeler arasında toplanabilir (her fatura tek gün ve tek ülkeye aittir), ürünler arasında toplanamaz.
"""
import difflib
import re

import pandas as pd

DAY, WEEK = pd.Timedelta(days=1), pd.Timedelta(days=7)
YEAR = 52 * WEEK
FIRST, LAST = pd.Timestamp("2009-12-01"), pd.Timestamp("2011-12-09")
CUTS = pd.to_datetime(["2009-12-10", "2010-12-10"])  # iki eşit 12 aylık pencerenin başlangıcı
FULL = (pd.Timestamp("2009-12-07"), pd.Timestamp("2011-12-04"))  # ilk ve son tam haftanın sınırı
YEAR_12M, HALF, QUARTER, MONTH, ALL, CUSTOM = "Son 12 ay", "Son 26 hafta", "Son 12 hafta", "Son 4 hafta", "Bütün veri", "Özel aralık"
PRESETS = [YEAR_12M, HALF, QUARTER, MONTH, ALL, CUSTOM]
LAST_YEAR, PREVIOUS = "Geçen yıl", "Önceki dönem"
MIN_BASE = {"country": 5_000, "product": 1_000}  # src/products.py sınırlarıyla aynı
NEAR = .05
MONEY = ["gross", "cancel", "discount"]

COUNTRIES = {
    "United Kingdom": "Birleşik Krallık", "EIRE": "İrlanda", "Netherlands": "Hollanda", "Germany": "Almanya", "France": "Fransa", "Australia": "Avustralya",
    "Switzerland": "İsviçre", "Spain": "İspanya", "Sweden": "İsveç", "Channel Islands": "Manş Adaları", "Portugal": "Portekiz", "Italy": "İtalya",
    "Norway": "Norveç", "Belgium": "Belçika", "Denmark": "Danimarka", "Greece": "Yunanistan", "Austria": "Avusturya", "Japan": "Japonya", "Finland": "Finlandiya",
    "Bahrain": "Bahreyn", "Bermuda": "Bermuda", "Brazil": "Brezilya", "Canada": "Kanada", "Cyprus": "Kıbrıs", "Czech Republic": "Çekya", "European Community": "Avrupa Topluluğu",
    "Hong Kong": "Hong Kong", "Iceland": "İzlanda", "Israel": "İsrail", "Korea": "Kore", "Lebanon": "Lübnan", "Lithuania": "Litvanya", "Malta": "Malta", "Nigeria": "Nijerya",
    "Poland": "Polonya", "RSA": "Güney Afrika", "Saudi Arabia": "Suudi Arabistan", "Singapore": "Singapur", "Thailand": "Tayland", "USA": "ABD",
    "United Arab Emirates": "Birleşik Arap Emirlikleri", "Unspecified": "Belirtilmemiş", "West Indies": "Batı Hint Adaları",
}


# --- dönemler --------------------------------------------------------------------
def pieces() -> pd.DataFrame:
    """Bütün parçalar: index sırası, start, end, week (haftanın pazartesisi)."""
    mondays = pd.date_range(FIRST - DAY * FIRST.day_of_week, LAST, freq="7D")
    start = pd.DatetimeIndex(sorted({FIRST, *mondays[1:], *CUTS}))
    out = pd.DataFrame({"start": start, "end": [*(start[1:] - DAY), LAST]})
    return out.assign(week=out.start - pd.to_timedelta(out.start.dt.day_of_week, unit="D"))


def period(preset: str, custom: tuple | None = None) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Seçilen dönemin ilk ve son günü. custom: ilk ve son haftanın pazartesisi."""
    if preset == YEAR_12M:
        return CUTS[1], LAST
    if preset == ALL:
        return FIRST, LAST
    if preset == CUSTOM:
        return pd.Timestamp(custom[0]), pd.Timestamp(custom[1]) + WEEK - DAY
    return FULL[1] + DAY - {HALF: 26, QUARTER: 12, MONTH: 4}[preset] * WEEK, FULL[1]


def shift(a: pd.Timestamp, b: pd.Timestamp, mode: str) -> pd.Timedelta:
    """Haftalık çizgide karşılaştırma haftasına uzaklık (her zaman tam hafta)."""
    return YEAR if mode == LAST_YEAR else -(-(b - a + DAY) // WEEK) * WEEK if (a, b) != (CUTS[1], LAST) else YEAR


def comparison(a: pd.Timestamp, b: pd.Timestamp, mode: str) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    """Karşılaştırma dönemi; verinin başlangıcından önceye düşüyorsa None."""
    if (a, b) == (CUTS[1], LAST):
        return CUTS[0], CUTS[1] - DAY
    k = shift(a, b, mode)
    return (a - k, b - k) if a - k >= FULL[0] else None


def between(frame: pd.DataFrame, span: tuple | None) -> pd.DataFrame:
    p = pieces()
    if span is None:
        return frame.iloc[:0]
    a, b = span
    if a not in set(p.start) or b not in set(p.end):
        raise ValueError(f"Dönem parça sınırına denk gelmiyor: {a:%Y-%m-%d} - {b:%Y-%m-%d}")
    return frame[frame.piece.isin(p.index[(p.start >= a) & (p.end <= b)])]


# --- özet dosyaları --------------------------------------------------------------
def aggregate(tx: pd.DataFrame, product: bool) -> pd.DataFrame:
    """Temiz satırlardan parça x ülke (x ürün) tablosu. Tutarlar sterlinin binde biri, tam sayı.

    Aynı gün geri alınan siparişler brüt satış, iptal ve sipariş sayısına girmez; netleri sıfırdır (src/data.py ile aynı kural).
    """
    p = pieces()
    x = tx[~tx.is_reversal]
    x = x.assign(piece=p.start.searchsorted(x.day, side="right") - 1, country=x.country.map(COUNTRIES), mils=(x.amount * 1000).round().astype("int64"))
    if x.country.isna().any():
        raise ValueError("Türkçe adı olmayan ülke var.")
    keys = ["piece", "country"] + ["product"] * product
    if product:
        x = x[x.line_type != "discount"].rename(columns={"stock_code": "product"})
    out = x.pivot_table(index=keys, columns="line_type", values="mils", aggfunc="sum", fill_value=0, observed=True)
    out = out.rename(columns={"sale": "gross"}).reindex(columns=MONEY[:2] if product else MONEY, fill_value=0)
    out["orders"] = x[x.line_type == "sale"].groupby(keys)["invoice"].nunique().reindex(out.index, fill_value=0)
    return out.rename_axis(columns=None).reset_index()


def restore(frame: pd.DataFrame) -> pd.DataFrame:
    """Dosyadan okunan tam sayıları sterline çevirir, net ciroyu ekler."""
    cols = [c for c in MONEY if c in frame]
    return frame.assign(net=frame[cols].sum(axis=1) / 1000, **{c: frame[c] / 1000 for c in cols})


# --- ölçüler ---------------------------------------------------------------------
def measures(x: pd.DataFrame) -> dict:
    """Ciro, sipariş, sepet ortalaması (brüt satış / sipariş) ve iptal oranı (iptal / brüt satış). Hesaplanamayan None olur."""
    gross, orders = x.gross.sum(), int(x.orders.sum())
    return {"net": x.net.sum(), "orders": orders, "basket": gross / orders if orders else None, "cancel_rate": -x.cancel.sum() / gross if gross > 0 else None}


def weekly(x: pd.DataFrame, a: pd.Timestamp, b: pd.Timestamp) -> pd.DataFrame:
    """a-b içindeki tam haftalar; satışı olmayan hafta sıfırdır. Verinin dışındaki haftalar boş kalır."""
    first = max(a, a + WEEK - DAY - pd.Timedelta(days=(a + WEEK - DAY).day_of_week))
    weeks = pd.date_range(first, b - 6 * DAY, freq="7D", name="week")
    out = x.assign(week=pieces().week.reindex(x.piece).to_numpy()).groupby("week")[["net", "gross", "cancel", "orders"]].sum().reindex(weeks, fill_value=0)
    out = out.astype(float)
    out.loc[(weeks < FULL[0]) | (weeks > FULL[1])] = float("nan")
    return out


def ranking(x: pd.DataFrame, by: str, now: tuple, old: tuple | None, growth: float | None) -> pd.DataFrame:
    """Ülke veya ürün sıralaması. Beklenti = karşılaştırma dönemi x toplam cironun değişimi (src/products.py ile aynı)."""
    def total(span):
        t = between(x, span).groupby(by, observed=True).net.sum()
        return t.set_axis(t.index.astype(object))  # boş sonuçta kategorik index aramada hata veriyor
    out = pd.DataFrame({"net": total(now), "before": total(old)}).fillna(0.0)
    out["expected"] = out.before * growth if growth else float("nan")
    out["gap"] = out.net - out.expected
    out["enough"] = out.expected >= MIN_BASE[by]  # altında yüzde gösterilmez: birkaç sipariş sonucu değiştirir
    return out.sort_values("net", ascending=False)


def growth(x: pd.DataFrame, now: tuple, old: tuple | None) -> float | None:
    before = between(x, old).net.sum() if old else 0
    return between(x, now).net.sum() / before if before > 0 else None


def watch(countries: pd.DataFrame | None, products: pd.DataFrame, count: int = 3) -> list[tuple[str, str]]:
    """Önce neye bakmalı: beklentiden %5'ten fazla geride kalan en büyük ülke, sonra sterlin olarak en büyük ürün kayıpları."""
    def behind(t):
        return t[t.enough & (t.gap < -NEAR * t.expected)].sort_values("gap")
    out = [("country", k) for k in behind(countries).index[:1]] if countries is not None else []
    return out + [("product", k) for k in behind(products).index[: count - len(out)]]


def started_late(first_sale: pd.Series, old: tuple | None) -> pd.Series:
    """Karşılaştırma döneminin içinde satışa başlayan ürünler: tabanları eksik, yüzde değişimleri yanıltıcıdır."""
    if old is None:
        return pd.Series(False, index=first_sale.index)
    grace = max(6 * DAY, (old[1] - old[0]) / 10)
    return (first_sale > max(old[0] + grace, FIRST + 30 * DAY)) & (first_sale <= old[1])


def line(x: pd.DataFrame, now: tuple, mode: str, item: bool) -> dict:
    """Haftalık çizgi ve karşılaştırması. Üründe en az 52 hafta gösterilir ve karşılaştırma her zaman geçen yıldır."""
    span = now if not item or (now[1] - now[0]).days >= 363 else (now[1] + DAY - YEAR, now[1])
    mode = LAST_YEAR if item else mode
    k, w = shift(*span, mode), weekly(x, *span)
    before = weekly(x, w.index[0] - k, w.index[-1] - k + 6 * DAY).net.set_axis(w.index)
    return {"span": span, "mode": mode, "weeks": w, "before": before, "since": behind_since(w.net, before) if item and before.notna().all() else None}


MIXED = .25  # net fark, haftalık hareketlerin toplamının bu kadarından küçükse artı ve eksiler birbirini götürüyor demektir


def widest_week(x: dict, now: float, before: float) -> dict | None:
    """Toplam farkla aynı yönde, farkı en çok açan tek hafta. x: line() sonucu; now ve before: iki dönemin cirosu.

    share, toplam farktaki paydır; fark %5'ten küçükse veya haftalar birbirini götürüyorsa yanıltır, None olur.
    """
    gap = (x["weeks"].net - x["before"]).dropna()
    total = now - before
    if gap.empty or not total or before <= 0:
        return None
    week = (gap if total > 0 else -gap).idxmax()
    if gap[week] * total <= 0:
        return None
    steady = abs(total) / before >= NEAR and abs(gap.sum()) / gap.abs().sum() >= MIXED and gap.sum() * total > 0 and gap[week] / total <= 1
    return {"week": week, "gap": gap[week], "now": x["weeks"].net[week], "before": x["before"][week], "share": gap[week] / total if steady else None}


def product_detail(countries: pd.DataFrame, products: pd.DataFrame, first_sale: pd.Series, code: str, land: str | None, now: tuple, mode: str) -> dict:
    """Tek ürünün dönem özeti: ölçüler, beklenti, payı, haftalık çizgi. Genel Bakış ve Panele Sor aynı sonucu buradan alır."""
    base, items = ((x[x.country == land] if land else x) for x in (countries, products))
    scope, old = items[items["product"] == code], comparison(*now, mode)
    g = growth(base, now, old)
    parent = between(base, now).net.sum()
    row = ranking(items, "product", now, old, g).reindex([code]).iloc[0]
    return {"old": old, "growth": g, "row": row, "late": bool(started_late(first_sale.reindex([code]), old).iloc[0]), "first_sale": first_sale.get(code),
            "now": measures(between(scope, now)), "before": measures(between(scope, old)) if old else None,
            "share": row.net / parent if parent > 0 and pd.notna(row.net) else None, "line": line(scope, now, mode, True)}


SAME = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.replace("İ", "i").replace("I", "i").lower().translate(SAME))


def find_products(text: str, names: dict[str, str]) -> list[str]:
    """Yazılan ada uyan ürün kodları. Kod veya tam ad tek sonuç verir; yoksa yazılan her kelimeyle başlayan kelimesi olan ürünler.

    Hiçbiri yoksa kelimeler tek tek en yakın yazılışa çevrilir (cakestnad -> cakestand). Tahmin yapılmaz: birden fazlaysa hepsi döner.
    """
    asked = _words(text)
    if not asked:
        return []
    codes = {c.lower(): c for c in names}
    if text.strip().lower() in codes:
        return [codes[text.strip().lower()]]
    split = {c: _words(n) for c, n in names.items()}
    if same := [c for c, w in split.items() if w == asked]:
        return same

    def match(words):
        glued = "".join(words)
        return [c for c, w in split.items() if all(any(x.startswith(a) for x in w) for a in words) or len(words) > 1 and glued in "".join(w)]
    if found := match(asked):
        return found
    known = sorted({x for w in split.values() for x in w if len(x) > 3})
    fixed = [(difflib.get_close_matches(a, known, 1, .8) or [a])[0] if len(a) > 3 and a not in known else a for a in asked]
    return match(fixed) if fixed != asked else []


# --- tahmin sayfası -----------------------------------------------------------------
def scenario(weeks: pd.Series, change: float = 0, campaign: float = 0, campaign_weeks: tuple = ()) -> pd.Series:
    """Haftalık tahmine varsayım uygular: önce genel değişim, sonra seçilen haftalarda kampanya etkisi. Oranlar 0.10 = %10."""
    return weeks * (1 + change) * (1 + campaign * weeks.index.isin(list(campaign_weeks)))


def verdict(forecast: float, low: float, high: float, actual: float, guess: float | None = None) -> dict:
    """Geçmiş denemenin sonucu. Hata = tahmin / gerçek - 1 (raporlarla aynı). closer: "guess", "forecast" veya "tie"."""
    out = {"error": forecast / actual - 1, "inside": low <= actual <= high, "guess_error": None, "closer": None}
    if guess is not None:
        a, b = abs(guess - actual), abs(forecast - actual)
        out |= {"guess_error": guess / actual - 1, "closer": "tie" if a == b else "guess" if a < b else "forecast"}
    return out


def campaign(customers: float, extra: float, natural: float, basket: float, margin: float, discount: float, contact: float) -> dict:
    """Geri kazanma kampanyası; oranlar 0.10 = %10, dönen herkes bir sipariş verir, sepet indirimden önceki tutardır.

    break_even: net kazancı sıfırlayan ek oran; indirim marja eşit veya büyükse yoktur (None).
    """
    gain = customers * extra * basket * (margin - discount)
    given = customers * natural * basket * discount  # zaten döneceklere verilen indirim
    cost = customers * contact
    need = (natural * basket * discount + contact) / (basket * (margin - discount)) if margin > discount else None
    return {"extra_revenue": customers * extra * basket, "gain": gain, "given": given, "contact": cost, "net": gain - given - cost, "break_even": need}


def segment_year(x: pd.DataFrame, year: int, order: list[str]) -> pd.DataFrame:
    """Bir yılın segment tablosu; ülkede olmayan segment sıfır müşteriyle görünür, paylar yeniden hesaplanır."""
    x = x[x.year == year].set_index("segment").reindex(order)
    x = x.assign(customers=x.customers.fillna(0).astype(int), revenue=x.revenue.fillna(0.0))
    total = x.revenue.sum()
    return x.assign(customer_share=x.customers / max(x.customers.sum(), 1), revenue_share=x.revenue / total if total > 0 else 0.0)


def campaign_start(segment: pd.Series, rate: float, rate_all: float) -> dict:
    """Kampanya hesabının veriden gelen başlangıç değerleri. rate: ülkede kendiliğinden dönen oran, geçen yıl kimse yoksa boştur ve bütün ülkelerinki kullanılır."""
    return {"customers": int(segment.customers), "basket": max(round(segment.median_basket), 1), "natural": round(100 * (rate if pd.notna(rate) else rate_all), 1)}


def main_reason(r: dict) -> str:
    """campaign sonucunun ana nedeni. Zararda en büyük gider, kazançta kârı en çok azaltan gider: "given", "contact", "margin" veya "none"."""
    costs = {"margin": max(-r["gain"], 0), "given": r["given"], "contact": r["contact"]}
    key = max(costs, key=costs.get)
    return key if costs[key] > 0 else "none"


def behind_since(now: pd.Series, before: pd.Series) -> pd.Timestamp | None:
    """4 haftalık toplamın, dönem sonuna kadar kesintisiz geçen yılın altında kaldığı ilk hafta."""
    low = (now.rolling(4).sum() - before.rolling(4).sum()) < 0
    if not len(low) or not low.iloc[-1]:
        return None
    above = low.index[~low]
    run = low.index[low.index > above[-1]] if len(above) else low.index
    return run[0]
