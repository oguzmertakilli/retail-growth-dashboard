"""Yükleme, temizlik ve günlük seri. Kuralların gerekçesi: data/reports/veri_kararlari.md"""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from src.config import (
    CALENDAR_END, EASTER_SUNDAYS, EXCEPTIONS, NON_PRODUCT, PARTIAL_DAYS, RAW_COLUMNS, RAW_XLSX, UK_HOLIDAYS,
)

COLUMNS = dict(zip(RAW_COLUMNS, [
    "invoice", "stock_code", "description", "quantity", "invoice_date", "price", "customer_id", "country",
]))
LINE_TYPES = {
    "Kargo / taşıma / paketleme": "shipping",
    "Platform, banka ve komisyon gideri": "expense",
    "Şüpheli alacak düzeltmesi": "expense",
    "Manuel kayıt ve düzeltme": "manual",
    "İndirim": "discount",
    "Numune ve test": "sample",
    "Hediye çeki": "gift",
}
KEPT = ["sale", "cancel", "discount"]  # net ciroyu oluşturan satır türleri


# --- okuma ---------------------------------------------------------------------
def _read_sheet(path: Path, sheet: str) -> pd.DataFrame:
    # Yalnızca boş hücre eksik sayılır; "NA" gibi metinler olduğu gibi kalır.
    return pd.read_excel(path, sheet_name=sheet, keep_default_na=False, na_values=[""])


def read_raw(path: Path = RAW_XLSX) -> dict[str, pd.DataFrame]:
    """Excel'deki tüm sayfaları, hiçbir satıra dokunmadan ve paralel okur."""
    with pd.ExcelFile(path) as xls:
        sheets = xls.sheet_names
    with ProcessPoolExecutor(max_workers=min(len(sheets), 2)) as pool:
        frames = pool.map(_read_sheet, [path] * len(sheets), sheets)
        return dict(zip(sheets, frames))


# --- temizlik ------------------------------------------------------------------
def standardize(raw: pd.DataFrame) -> pd.DataFrame:
    """Sütun adları, tipler ve yardımcı sütunlar. Satır silmez."""
    df = raw.rename(columns=COLUMNS)
    df["invoice"] = df["invoice"].astype(str).str.strip()
    df["stock_code"] = df["stock_code"].astype(str).str.strip().str.upper()
    df["description"] = df["description"].where(df["description"].isna(), df["description"].astype(str)).astype("string")
    df["customer_id"] = df["customer_id"].astype("Int64")
    df["amount"] = df["quantity"] * df["price"]
    df["day"] = df["invoice_date"].dt.normalize()
    df["is_cancel"] = df["invoice"].str.startswith("C")
    return df


def combine_sheets(first: pd.DataFrame, second: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Çakışan dönemi bir kez sayar. (birleşik veri, atılan satırlar) döner."""
    start, end = second["invoice_date"].min(), first["invoice_date"].max()
    a, b = first[first["invoice_date"] >= start], second[second["invoice_date"] <= end]
    cols = list(COLUMNS.values())
    ca, cb = (x[cols].astype("string").fillna("<boş>").value_counts() for x in (a, b))
    if ca.sub(cb, fill_value=0).abs().sum():
        raise ValueError("Çakışan dönem iki sayfada aynı değil; tek sayım kuralı uygulanamaz.")
    return pd.concat([first[first["invoice_date"] < start], second], ignore_index=True), a


def apply_exceptions(df: pd.DataFrame, exceptions=EXCEPTIONS) -> pd.DataFrame:
    """config'deki istisnaları uygular. Tek satır bulamazsa veya tutar değişirse durur."""
    df = df.copy()
    for e in exceptions:
        hit = df.index[(df["invoice"] == e["invoice"]) & (df["stock_code"] == e["stock_code"])]
        if len(hit) != 1:
            raise ValueError(f"İstisna {e['invoice']}: 1 satır bekleniyordu, {len(hit)} bulundu.")
        before = df.at[hit[0], "amount"]
        for col, value in e["set"].items():
            df.at[hit[0], col] = value
        after = df.at[hit[0], "quantity"] * df.at[hit[0], "price"]
        if abs(after - before) > 0.005:
            raise ValueError(f"İstisna {e['invoice']} tutarı değiştiriyor: {before} -> {after}")
    return df


def classify(df: pd.DataFrame) -> pd.DataFrame:
    """Her satıra tek bir line_type verir. Sıfır fiyat her şeyden önce gelir."""
    code_type = {c: LINE_TYPES[g] for g, codes in NON_PRODUCT.items() for c in codes}
    kind = df["stock_code"].map(code_type)
    kind = kind.mask(df["stock_code"].str.startswith("GIFT"), "gift")
    kind = kind.fillna(df["is_cancel"].map({True: "cancel", False: "sale"}))
    df = df.assign(line_type=kind.mask(df["price"] == 0, "zero_price"))
    sale, cancel = (df.loc[df["line_type"] == t, "amount"] for t in ("sale", "cancel"))
    if (sale <= 0).any() or (cancel >= 0).any():
        raise ValueError("Satışta negatif ya da iptalde pozitif tutar var; kural eksik.")
    return df


def flag_reversals(df: pd.DataFrame) -> pd.DataFrame:
    """Aynı gün geri alınan siparişler.

    Aynı müşteri, ürün, miktar, fiyat ve gün; iptal satıştan sonra. Bire bir eşleşir.
    İptal satıştan önceyse fatura düzeltmesidir (iptal + yeniden kesim) ve satış gerçektir.
    """
    keys = ["customer_id", "stock_code", "units", "price", "day"]
    base = df[df["customer_id"].notna()].assign(units=lambda x: x["quantity"].abs())
    sales, cancels = (base[base["line_type"] == t] for t in ("sale", "cancel"))
    cancels = cancels.merge(sales[keys].drop_duplicates(), on=keys, how="inner").sort_values("invoice_date", kind="stable")
    open_sales = {k: g.sort_values("invoice_date", kind="stable") for k, g in
                  sales.reset_index().merge(cancels[keys].drop_duplicates(), on=keys).groupby(keys)}
    row_of = df[df["line_type"] == "cancel"].reset_index().groupby(keys[:2] + ["quantity", "price", "invoice", "invoice_date"])["index"].apply(list)
    hits, used = [], set()
    for c in cancels.itertuples():
        g = open_sales[(c.customer_id, c.stock_code, c.units, c.price, c.day)]
        free = g[(g["invoice_date"] <= c.invoice_date) & ~g["index"].isin(used)]
        if len(free):
            sale_row = free["index"].iloc[-1]
            used.add(sale_row)
            hits += [sale_row, row_of[(c.customer_id, c.stock_code, c.quantity, c.price, c.invoice, c.invoice_date)].pop()]
    return df.assign(is_reversal=df.index.isin(hits))


def clean(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Birleşik veriyi sınıflar. (temiz satırlar, bütün satırlar) döner; hiçbir satır izsiz kaybolmaz."""
    everything = flag_reversals(classify(apply_exceptions(df)))
    return everything[everything["line_type"].isin(KEPT)].reset_index(drop=True), everything


def customer_rows(tx: pd.DataFrame) -> pd.DataFrame:
    """RFM ve cohort girdisi: müşterisi belli, aynı gün geri alınmamış satış, iptal ve indirimler."""
    return tx[tx["customer_id"].notna() & ~tx["is_reversal"] & tx["line_type"].isin(KEPT)]


# --- günlük seri ---------------------------------------------------------------
def calendar(start, end) -> pd.DataFrame:
    """Satışa bakmadan, yalnızca takvimden kapalı günleri işaretler; gelecek için de kurulabilir."""
    days = pd.date_range(start, end, name="date")
    if days[-1] > pd.Timestamp(CALENDAR_END):
        raise ValueError(f"Tatil listesi {CALENDAR_END} tarihinde bitiyor.")
    reason = pd.Series("", index=days)
    reason[days.day_of_week == 5] = "cumartesi"
    md = days.month * 100 + days.day
    reason[(md >= 1224) | (md <= 103)] = "yılbaşı kapanışı"
    reason[days.isin(pd.to_datetime(EASTER_SUNDAYS))] = "Paskalya pazarı"
    reason[days.isin(pd.to_datetime(UK_HOLIDAYS))] = "resmi tatil"
    return pd.DataFrame({"is_closed": reason != "", "closed_reason": reason})


def daily_series(everything: pd.DataFrame) -> pd.DataFrame:
    """Günlük tablo. İptal, satış gününe değil iptal faturasının gününe yazılır.

    net_revenue = gross_sales + cancellations + discounts. Aynı gün geri alınan siparişler
    gross_sales ve cancellations dışındadır; birbirini sıfırladıkları için neti etkilemez.
    """
    days = calendar(everything["day"].min(), everything["day"].max())
    normal = everything[~everything["is_reversal"]]
    sale = normal["line_type"] == "sale"

    def total(mask, frame=normal):
        return frame[mask].groupby("day")["amount"].sum().reindex(days.index, fill_value=0.0)

    out = pd.DataFrame({
        "gross_sales": total(sale),
        "cancellations": total(normal["line_type"] == "cancel"),
        "discounts": total(normal["line_type"] == "discount"),
        "reversed_sales": total(everything["is_reversal"] & (everything["line_type"] == "sale"), everything),
        "shipping": total(normal["line_type"] == "shipping"),
        "orders": normal[sale].groupby("day")["invoice"].nunique().reindex(days.index, fill_value=0),
    })
    out.insert(3, "net_revenue", out["gross_sales"] + out["cancellations"] + out["discounts"])
    out = out.join(days)
    out["is_partial_day"] = out.index.isin(pd.to_datetime(list(PARTIAL_DAYS)))
    return out


def forecast_series(daily: pd.DataFrame) -> pd.DataFrame:
    """Tahmin girdisi: yarım günler hariç."""
    return daily[~daily["is_partial_day"]]
