"""Yollar ve sabitler."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_XLSX = ROOT / "data" / "raw" / "online_retail_II.xlsx"
PROCESSED_DIR = ROOT / "data" / "processed"
REPORTS_DIR = ROOT / "data" / "reports"

RAW_COLUMNS = [
    "Invoice", "StockCode", "Description", "Quantity",
    "InvoiceDate", "Price", "Customer ID", "Country",
]

# --- Temizlik kuralları (gerekçeler: data/reports/veri_kararlari.md) -------------------

# Ürün olmayan kodlar. Ayrıca GIFT ile başlayan bütün kodlar hediye çekidir.
NON_PRODUCT = {
    "Kargo / taşıma / paketleme": ["POST", "DOT", "C2", "C3", "23444", "23574"],
    "Platform, banka ve komisyon gideri": ["AMAZONFEE", "BANK CHARGES", "CRUK"],
    "Şüpheli alacak düzeltmesi": ["B"],
    "Manuel kayıt ve düzeltme": ["M", "ADJUST", "ADJUST2"],
    "İndirim": ["D"],
    "Numune ve test": ["S", "TEST001", "TEST002"],
    "Hediye çeki": ["22016"],
}

# Tek satırlık istisnalar. Kural değil, gerekçesi yazılı elle düzeltmedir.
EXCEPTIONS = [
    {
        "invoice": "C556445",
        "stock_code": "M",
        "set": {"stock_code": "22502", "quantity": -60, "price": 649.50},
        "reason": (
            "10.06.2011: aynı müşteriye 60 adet x £649,50 = £38.970 tutarında fatura girilmiş, "
            "3 dakika sonra aynı tutar manuel kodla (M) iptal edilmiş, ardından 1 adet x £649,50 olarak "
            "yeniden kesilmiş. Manuel kayıtlar çıkarılınca iptal kaybolur ve hiç olmamış "
            "£38.970'lik satış ciroda kalırdı. İptal, ait olduğu ürüne bağlandı; tutarı değişmedi."
        ),
    },
]

# Yarım gün: son kayıt 12:50'de, tahmin serisine girmez.
PARTIAL_DAYS = {"2011-12-09": "Veri 12:50'de bitiyor"}

# İngiltere resmi tatilleri; tahmin ufkunu da kapsar (Ocak 2012 sonuna kadar).
UK_HOLIDAYS = [
    "2009-12-25", "2009-12-28", "2010-01-01", "2010-04-02", "2010-04-05", "2010-05-03",
    "2010-05-31", "2010-08-30", "2010-12-27", "2010-12-28", "2011-01-03", "2011-04-22",
    "2011-04-25", "2011-04-29", "2011-05-02", "2011-05-30", "2011-08-29",
    "2011-12-26", "2011-12-27", "2012-01-02",
]
EASTER_SUNDAYS = ["2010-04-04", "2011-04-24"]
CALENDAR_END = "2012-01-31"  # tatil listesinin geçerli olduğu son gün

# --- Walk-forward (Aşama 3) ----------------------------------------------------
HORIZON = 42
# Fold 1, asıl tahmin döneminin (9 Aralık 2011 - 19 Ocak 2012) geçen yılki karşılığıdır.
# 20 Ocak - 17 Şubat 2011 hiçbir fold'un testinde yer almaz.
FOLD_STARTS = [
    "2010-12-09", "2011-02-18", "2011-04-01", "2011-05-13",
    "2011-06-24", "2011-08-05", "2011-09-16", "2011-10-28",
]
