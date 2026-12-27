"""Panele Sor'un yedi aracı. Hepsi salt okunur ve panelin kullandığı src/panel.py fonksiyonlarını, aynı özet dosyalarıyla çalıştırır.

Her araç şunu döndürür: sonuc (modelin göreceği hazır biçimli metinler), kullanilan (araç, dönem, ülke), page ve state (panelde aynı seçimlerle açmak için), chart.
"""
import pandas as pd

import ui
from src.ask import Ambiguous, BadArgs, asked, check_args
from ui import pn

ALL, WHOLE = "Bütün ülkeler", "Hepsi"
SEGMENTS = list(ui.MEANING)
LANDS = [ALL, *sorted(pn.COUNTRIES.values())]
SORTS = {"geride kalan": "Geride kalan", "öne geçen": "Öne geçen", "en çok satan": "En çok satan"}
EXPECTED = "Beklenti: karşılaştırma dönemindeki ciro x toplam cironun değişimi."

COUNTRY = {"type": "string", "enum": LANDS, "description": "Varsayılan: Bütün ülkeler"}
PERIOD = {
    "donem": {"type": "string", "enum": pn.PRESETS[:-1], "description": "Hazır dönem. Varsayılan: Son 12 ay (10 Aralık 2010 - 9 Aralık 2011). Belirli bir ay veya tarih sorulduysa bunu boş bırak, baslangic ve bitis yaz."},
    "baslangic": {"type": "string", "description": "Özel aralığın ilk günü, YYYY-AA-GG. Örnek: Kasım 2011 için 2011-11-01"},
    "bitis": {"type": "string", "description": "Özel aralığın son günü, YYYY-AA-GG. Örnek: Kasım 2011 için 2011-11-30"},
    "karsilastirma": {"type": "string", "enum": [pn.LAST_YEAR, pn.PREVIOUS], "description": "Varsayılan: Geçen yıl"},
}


def _schema(properties: dict, required: tuple = ()) -> dict:
    return {"type": "object", "properties": properties, "required": list(required)}


def _trials() -> pd.DataFrame:
    return ui.table("trials").set_index("trial")


def declarations() -> list[dict]:
    number = lambda text, low, high, kind="number": {"type": kind, "minimum": low, "maximum": high, "description": text}  # noqa: E731
    return [
        {"name": "ciro_ozeti", "description": "Bir dönemin net cirosu, sipariş sayısı, sepet ortalaması, iptal oranı ve değişimleri. Ülke seçilirse o ülkenin beklentiye farkı ve düşüşün tek müşteriden gelip gelmediği de gelir. Tek ürün için urun_ayrintisi kullan.",
         "parameters": _schema({**PERIOD, "ulke": COUNTRY})},
        {"name": "urun_ayrintisi", "description": "Tek bir ürünün cirosu, sipariş sayısı, iptal oranı, beklentiye farkı, cirodaki payı ve ne zamandır geçen yılın altında olduğu. Ad tam yazılmasa da bulur.",
         "parameters": _schema({"urun": {"type": "string", "description": "Ürünün adı veya kodu, kullanıcının yazdığı gibi"}, **PERIOD, "ulke": COUNTRY}, ("urun",))},
        {"name": "siralama", "description": "Ülkeleri veya ürünleri sıralar: beklentinin gerisinde kalanlar, öne geçenler ya da en çok satanlar. Ürünler tek bir ülke için de sıralanabilir.",
         "parameters": _schema({"tur": {"type": "string", "enum": ["ülke", "ürün"]}, "sira": {"type": "string", "enum": list(SORTS)}, **PERIOD, "ulke": {**COUNTRY, "description": "Yalnızca ürün sıralamasında kullanılır. Varsayılan: Bütün ülkeler"},
                                "adet": number("Kaç satır. Varsayılan 5", 1, 10, "integer")}, ("tur", "sira"))},
        {"name": "tahmin", "description": "Gelecek 6 haftanın (9 Aralık 2011 - 19 Ocak 2012) ciro tahmini: toplam, beklenen aralık, hafta hafta tutarlar, geçmişte ne kadar tuttuğu. Yalnızca toplam ciro için vardır; ülke veya ürün tahmini yoktur.",
         "parameters": _schema({})},
        {"name": "gecmis_deneme", "description": "Aynı tahmin yöntemi geçmişteki 8 dönemden birinde ne dedi, gerçekte ne oldu? Dönemler: " + "; ".join(f"{k} = {ui.day(t.start)} - {ui.day(t.end)}" for k, t in _trials().iterrows()),
         "parameters": _schema({"donem_no": number("Dönem numarası", 1, len(_trials()), "integer")}, ("donem_no",))},
        {"name": "segment", "description": "Müşteri segmentleri, son 12 ay: müşteri sayısı, ciro, paylar, geçen yıla göre değişim, kaybedilenler, öneri. " + " ".join(f"{k}: {v}" for k, v in ui.MEANING.items()),
         "parameters": _schema({"segment": {"type": "string", "enum": [WHOLE, *SEGMENTS], "description": "Varsayılan: Hepsi (segmentlerin karşılaştırması)"}, "ulke": COUNTRY})},
        {"name": "kampanya_hesabi", "description": "Bir segmente indirimli geri kazanma kampanyasının ek cirosu, net kazancı ve başabaş oranı. Kullanıcının söylediği her girdiyi yaz (indirimsiz = 0, yarı yarıya = 50, yüzde beşi = 5), söylemediğini boş bırak.",
         "parameters": _schema({
             "segment": {"type": "string", "enum": [k for k in SEGMENTS if k != "Net cirosu sıfır veya eksi"], "description": "Varsayılan: Riskteki değerliler"}, "ulke": COUNTRY,
             "musteri": number("Ulaşılacak müşteri sayısı", 1, 100_000, "integer"), "sepet": number("Sepet tutarı, sterlin", 1, 100_000), "kendiliginden_donen": number("Kampanya olmadan da dönecek olanlar, yüzde", 0, 100),
             "ek_oran": number("Yalnızca kampanya sayesinde dönenler, yüzde", 0, 100), "marj": number("Brüt kâr marjı, yüzde", 0, 100), "indirim": number("İndirim, yüzde", 0, 100), "iletisim": number("Kişi başı iletişim maliyeti, sterlin", 0, 1000)})},
    ]


# --- ortak -----------------------------------------------------------------------------
def _signed(x: float) -> str:
    return ui.plus(ui.pct(x), x)


def _both(x: float) -> str:
    """Tam ve yuvarlak tutar; model hangisini yazarsa yazsın kaynakta bulunur."""
    return ui.gbp(x) if abs(x) < 10_000 else f"{ui.gbp(x)} ({ui.big(x)})"


def _money_gap(x: float) -> str:
    return ui.plus(ui.gbp(x), x) if abs(x) < 10_000 else f"{ui.plus(ui.gbp(x), x)} ({ui.plus(ui.big(x), x)})"


def _land(a: dict) -> str | None:
    return None if a.get("ulke", ALL) == ALL else a["ulke"]


def _period(a: dict) -> dict:
    """Dönem girdilerini panelin dönemine çevirir. Tarihler haftaya yuvarlanır: günlerinin çoğu aralıkta olan haftalar girer."""
    preset, custom, note = a.get("donem", pn.YEAR_12M), None, None
    if a.get("baslangic") or a.get("bitis"):
        try:
            first, last = (pd.to_datetime(a[k], format="%Y-%m-%d") for k in ("baslangic", "bitis"))
        except (KeyError, ValueError):
            raise BadArgs("baslangic ve bitis birlikte ve YYYY-AA-GG biçiminde olmalı.") from None
        mondays = pd.date_range(pn.FULL[0], pn.FULL[1], freq="7D")
        inside = [d for d in mondays if first <= d + 3 * pn.DAY <= last]
        if not inside:
            raise BadArgs(f"Bu aralıkta tam hafta yok. Veri {ui.day(pn.FULL[0])} - {ui.day(pn.FULL[1])} arasındaki tam haftaları kapsıyor.")
        preset, custom = pn.CUSTOM, (inside[0], inside[-1])
        note = "Dönem tam haftalara yuvarlandı; istenen tarihlerle birebir aynı değil."
    now, mode = pn.period(preset, custom), a.get("karsilastirma", pn.LAST_YEAR)
    old = pn.comparison(*now, mode)
    return {"now": now, "old": old, "note": note, "text": f"{ui.day(now[0])} - {ui.day(now[1])}", "name": ("" if custom else preset + ": ") + f"{ui.day(now[0])} - {ui.day(now[1])}", "old_text": f"{ui.day(old[0])} - {ui.day(old[1])}" if old else None,
            "versus": "geçen yıla göre" if mode == pn.LAST_YEAR else "önceki döneme göre",
            "state": {"preset": preset, "compare": mode, "product": None, "trail": [], **({"custom": custom} if custom else {})}}


def _pack(tool: str, used: list, sonuc: dict, page: str, state: dict, chart: dict) -> dict:
    return {"arac": tool, "sonuc": {k: v for k, v in sonuc.items() if v is not None}, "kullanilan": ", ".join([tool, *(str(x) for x in used if x)]), "ayrinti": ", ".join(str(x) for x in used if x), "page": page, "state": state, "chart": chart}


# --- araçlar ------------------------------------------------------------------------------
def ciro_ozeti(a: dict) -> dict:
    p, land, wc = _period(a), _land(a), ui.sales("country")
    x = wc[wc.country == land] if land else wc
    m, b = pn.measures(pn.between(x, p["now"])), pn.measures(pn.between(x, p["old"])) if p["old"] else None

    def change(k: str) -> str | None:
        return f", {p['versus']} {_signed(m[k] / b[k] - 1)}" if b and m[k] is not None and b[k] and b[k] > 0 else ""
    out = {"donem": p["name"], "ulke": land or ALL, "karsilastirma_donemi": p["old_text"] or "yok: o tarihlerde veri bulunmuyor", "net_ciro": _both(m["net"]) + change("net")}
    if b:
        out |= {"karsilastirma_net_ciro": _both(b["net"]), "net_ciro_farki": _money_gap(m["net"] - b["net"])}
    out |= {"siparis": ui.num(m["orders"]) + change("orders"), "sepet_ortalamasi": (ui.gbp(m["basket"]) + change("basket")) if m["basket"] else None,
            "iptal_orani": ui.pct(m["cancel_rate"]) + (f", karşılaştırma döneminde {ui.pct(b['cancel_rate'])}" if b and b["cancel_rate"] is not None else "") if m["cancel_rate"] is not None else None}
    w = pn.weekly(x, *p["now"])
    if len(w.net.dropna()):
        out["en_yuksek_hafta"] = f"{ui.day(w.net.idxmax())} haftası: {_both(w.net.max())}"
    if land and p["old"]:
        r = pn.ranking(wc, "country", p["now"], p["old"], pn.growth(wc, p["now"], p["old"]))
        if land in r.index and r.enough[land]:
            r = r.loc[land]
            out |= {"beklenti": f"{_both(r.expected)}. {EXPECTED}", "beklentiye_fark": f"{_money_gap(r.gap)}, {_signed(r.gap / r.expected)}"}
        f = ui.table("facts").query("kind == 'country' and key == @land")
        if len(f):
            f = f.iloc[0]
            out["tek_musteri_etkisi"] = (f"Son 12 tam haftada ({ui.day(ui.summary()['alarm_start'])} - {ui.day(ui.summary()['alarm_end'])}) bu ülkedeki {'düşüşün' if f.gap < 0 else 'artışın'} {ui.pct(f.top1_share)} kadarı tek bir müşteriden geliyor"
                                         + ("; yani değişim büyük ölçüde tek müşteriye bağlı." if f.single_customer else "; yani tek müşteriye bağlı değil."))
    out["uyari"] = p["note"]
    mode = a.get("karsilastirma", pn.LAST_YEAR)
    line, why = pn.line(x, p["now"], mode, False), None
    if b and (g := pn.widest_week(line, m["net"], b["net"])):
        where = f"{ui.day(g['week'])} haftasında ciro {ui.gbp(g['now'])}, karşılaştırma haftasında {ui.gbp(g['before'])}"
        share = f" Toplam ciro farkının {ui.pct(g['share'])} kadarı bu tek haftadan geliyor." if g["share"] else ""
        out["en_buyuk_haftalik_fark"] = f"{where}. Fark {_money_gap(g['gap'])}.{share} Bu, nedeni değil, farkın nereden geldiğini gösterir."
        if g["share"] and g["share"] > .25:
            why = {"text": f"Toplam farkın {ui.pct(g['share'])} kadarı tek haftadan geliyor: {where} idi.", "mark": ui.pct(g["share"])}
    result = _pack("Ciro özeti", [p["text"], land or ALL, f"karşılaştırma {p['old_text']}" if p["old"] else None], out, "genel", {**p["state"], "country": land or ALL},
                 {"kind": "line", "title": "Haftalık net ciro", "x": list(w.index), "now": w.net, "before": line["before"], "before_name": mode})
    return result | {"neden": why, "baska_donem": [] if (p["now"], mode) == (pn.period(pn.QUARTER), pn.LAST_YEAR) else ["tek_musteri_etkisi"]}


def urun_ayrintisi(a: dict) -> dict:
    p, land, names = _period(a), _land(a), ui.product_names()
    codes = pn.find_products(a["urun"], names)
    if not codes:
        raise BadArgs(f"\"{a['urun']}\" adına uyan ürün yok. Ürün adları İngilizce. Kullanıcıya bu adla ürün bulunamadığını söyle, başka ürün deneme.")
    if len(codes) > 1:
        total = ui.sales("product").groupby("product", observed=True).net.sum()
        raise Ambiguous(a["urun"], [(c, names[c]) for c in sorted(codes, key=lambda c: -total.get(c, 0))])
    code = codes[0]
    d = pn.product_detail(ui.sales("country"), ui.sales("product"), ui.first_sales(), code, land, p["now"], a.get("karsilastirma", pn.LAST_YEAR))
    m, b, r, x = d["now"], d["before"], d["row"], d["line"]
    change = lambda k: f", {p['versus']} {_signed(m[k] / b[k] - 1)}" if b and b[k] and b[k] > 0 and m[k] is not None and not d["late"] else ""  # noqa: E731
    out = {"urun": f"{names[code]} (kod {code})", "donem": p["name"], "ulke": land or ALL, "karsilastirma_donemi": p["old_text"] or "yok: o tarihlerde veri bulunmuyor"}
    if not m["orders"] and not (b and b["orders"]):
        out["satis"] = "Bu dönemde ve karşılaştırma döneminde satışı yok."
    else:
        out |= {"net_ciro": _both(m["net"]) + change("net"), "karsilastirma_net_ciro": _both(b["net"]) + (" (eksik: ürün bu dönemin içinde satışa başladı)" if d["late"] else "") if b and b["orders"] else None, "siparis": f"{ui.num(m['orders'])} (bu ürünü içeren sipariş)" + change("orders"),
                "siparis_basina": ui.gbp(m["basket"]) + change("basket") if m["basket"] else None, "iptal_orani": ui.pct(m["cancel_rate"]) if m["cancel_rate"] is not None else None, "cirodaki_payi": ui.pct(d["share"]) if d["share"] is not None else None}
        if d["growth"] and b["orders"] and pd.notna(r.expected) and not d["late"]:
            out |= {"beklenti": f"{_both(r.expected)}. {EXPECTED}", "beklentiye_fark": _money_gap(r.gap) + (f", {_signed(r.gap / r.expected)}" if r.enough else "")}
        if b and not b["orders"]:
            out["satisa_baslama"] = f"Karşılaştırma döneminde satışı yok; veride ilk satışı {ui.day(d['first_sale'])}. Değişim ve beklenti hesaplanamaz."
        elif d["late"]:
            out["satisa_baslama"] = f"{ui.day(d['first_sale'])}. Karşılaştırma dönemi içinde satışa başladığı için değişim ve beklenti gösterilmiyor."
        if x["since"] is not None:
            out["ne_zamandir_geride"] = f"4 haftalık toplam {ui.day(x['since'])} haftasından beri geçen yılın altında." if x["since"] > x["weeks"].index[3] else "4 haftalık toplam, son 52 hafta boyunca geçen yılın altında."
    out["uyari"] = " ".join(t for t in (p["note"], "Stok ve fiyat bilgisi veride yok.") if t)
    return _pack("Ürün ayrıntısı: " + names[code], [p["text"], land or ALL, f"karşılaştırma {p['old_text']}" if p["old"] else None], out, "genel", {**p["state"], "country": land or ALL, "product": code},
                 {"kind": "line", "title": "Haftalık net ciro", "x": list(x["weeks"].index), "now": x["weeks"].net, "before": x["before"], "before_name": pn.LAST_YEAR})


def siralama(a: dict) -> dict:
    p, product, land = _period(a), a["tur"] == "ürün", _land(a)
    if land and not product:
        raise BadArgs("Ülke sıralamasında ulke girdisi kullanılmaz. O ülkenin durumu için ciro_ozeti, ürünleri için tur=ürün kullan.")
    if not p["old"] and a["sira"] != "en çok satan":
        raise BadArgs("Bu dönemin öncesi veride yok, beklenti hesaplanamıyor. Yalnızca en çok satan sıralanabilir.")
    x, by, names = ui.sales("product" if product else "country"), a["tur"], ui.product_names()
    x = x[x.country == land] if land else x
    whole = ui.sales("country")
    whole = whole[whole.country == land] if land else whole
    t = pn.ranking(x, "product" if product else "country", p["now"], p["old"], pn.growth(whole, p["now"], p["old"]))
    late = pn.started_late(ui.first_sales().reindex(t.index), p["old"]) if product else pd.Series(False, index=t.index)
    sort = {"geride kalan": ("gap", True), "öne geçen": ("gap", False), "en çok satan": ("net", False)}[a["sira"]]
    t = t[t.gap < 0] if a["sira"] == "geride kalan" else t[t.gap > 0] if a["sira"] == "öne geçen" else t[t.net > 0]
    t = t.sort_values(sort[0], ascending=sort[1]).head(a.get("adet", 5))
    if t.empty:
        raise BadArgs("Bu seçimde listelenecek satır yok.")
    label = (lambda k: names.get(k, k)) if product else str
    rows = []
    for i, (k, r) in enumerate(t.iterrows(), 1):
        gap = f"{_money_gap(r.gap)}" + (" (karşılaştırma döneminde satışa yeni başladı, beklentisi eksik)" if late[k] else f", {_signed(r.gap / r.expected)}" if r.enough else "") if p["old"] else None
        rows.append({"sira": str(i), "ad": label(k), "ciro": _both(r.net), **({"beklentiye_fark": gap} if gap else {})})
    out = {"donem": p["name"], "karsilastirma_donemi": p["old_text"], "ulke": (land or ALL) if product else None, "siralama": f"{by}, {a['sira']}, {len(rows)} satır", "satirlar": rows, "aciklama": EXPECTED if p["old"] else None, "uyari": p["note"]}
    state = {**p["state"], "country": land or ALL, f"sort_{'product' if product else 'country'}": SORTS[a["sira"]]}
    values = t[sort[0]]
    return _pack(f"{'Ürün' if product else 'Ülke'} sıralaması ({a['sira']})", [p["text"], (land or ALL) if product else None], out, "genel", state,
                 {"kind": "bars", "title": "Beklentiye fark" if sort[0] == "gap" else "Net ciro", "names": [label(k) for k in t.index], "values": list(values.abs()), "labels": [ui.plus(ui.big(v), v) if sort[0] == "gap" else ui.big(v) for v in values],
                  "warn": a["sira"] == "geride kalan"})


def tahmin(a: dict) -> dict:
    s, w = ui.summary(), ui.table("forecast_weeks")
    out = {"donem": f"{ui.day(s['forecast_start'])} - {ui.day(s['forecast_end'])}, 6 hafta", "kapsam": "Bütün ülkelerin toplam net cirosu; ülke veya ürün tahmini yok.", "toplam_tahmin": f"{_both(s['forecast'])}, geçen yılın aynı günlerine göre {_signed(s['forecast_change'])}",
           "beklenen_aralik": f"{ui.big(s['low'])} - {ui.big(s['high'])}. Gerçek sonuç kabaca 10 seferin 8'inde bu aralığa düşer.", "gecen_yil_ayni_gunler": _both(s["forecast_last_year"]),
           "haftalar": [{"hafta": f"{ui.day(x.start)} - {ui.day(x.end)}", "tahmin": _both(x.main)} for x in w.itertuples()],
           "gecmiste_tutma": f"{s['trial_periods']} geçmiş denemenin {s['trials_within_10']} tanesinde toplam %10'dan az saptı.",
           "uyari": f"23 Aralık 2011 tahmini ({_both(s['dec23'])}) yüksek olabilir: o gün önceki iki yılda ciro {ui.gbp(s['dec23_past'][0])} ve {ui.gbp(s['dec23_past'][1])} oldu. Tahmin kampanya, fiyat ve stok değişikliğini bilmez."}
    result = _pack("Gelecek 6 hafta tahmini", [out["donem"].removesuffix(", 6 hafta"), ALL], out, "tahmin", {"view": "Gelecek 6 hafta"},
                 {"kind": "bars", "title": "Haftalık tahmin", "names": [ui.span(x.start, x.end) for x in w.itertuples()], "values": list(w.main), "labels": [ui.big(v) for v in w.main], "warn": False})
    past = [ui.gbp(v) for v in s["dec23_past"]]
    result["hafta_hafta"] = [{"ilk": pd.Timestamp(x.start).date(), "son": pd.Timestamp(x.end).date(), "metin": f"{ui.day(x.start)} - {ui.day(x.end)} haftası için tahmin {ui.big(x.main)}."} for x in w.itertuples()]
    result["toplam_metin"] = f"6 haftanın toplam tahmini {ui.big(s['forecast'])}, beklenen aralık {ui.big(s['low'])} - {ui.big(s['high'])}."
    result["gun_uyarisi"] = (pd.Timestamp(2011, 12, 23).date(), f"23 Aralık 2011 günü için tahmin yüksek olabilir: önceki iki yılda o gün ciro {past[0]} ve {past[1]} oldu.")
    return result


def gecmis_deneme(a: dict) -> dict:
    k = a["donem_no"]
    t = _trials().loc[k]
    r = pn.verdict(t.forecast, t.low, t.high, t.actual)
    out = {"donem": f"{ui.day(t.start)} - {ui.day(t.end)}", "o_gunku_tahmin": _both(t.forecast), "beklenen_aralik": f"{ui.big(t.low)} - {ui.big(t.high)}", "gerceklesen": _both(t.actual),
           "sapma": f"{_signed(r['error'])}, hesap, gerçekleşenden {'fazla' if r['error'] > 0 else 'az'} tahmin etti", "aralik_sonucu": f"Gerçek sonuç beklenen aralığın {'içinde' if r['inside'] else 'dışında'} kaldı."}
    return _pack("Geçmiş deneme", [out["donem"], ALL], out, "tahmin", {"view": "Geçmişte dene", "trial": k, "trial_open": None},
                 {"kind": "bars", "title": "6 haftalık toplam", "names": ["Tahmin", "Gerçekleşen"], "values": [t.forecast, t.actual], "labels": [ui.big(t.forecast), ui.big(t.actual)], "warn": False})


def _customers(land: str | None) -> tuple:
    old, now = (pn.segment_year(ui.by_country("segments", land), y, SEGMENTS) for y in (1, 2))
    if not now.customers.sum():
        raise BadArgs(f"{land}: son 12 ayda müşteri numarası bilinen sipariş yok.")
    return old, now, f"{land} için yalnızca {ui.num(now.customers.sum())} müşteri var; oranlar yanıltıcı olabilir." if land and now.customers.sum() < 30 else None


def segment(a: dict) -> dict:
    land, k = _land(a), a.get("segment", WHOLE)
    old, now, warn = _customers(land)
    when = f"{ui.day(pn.CUTS[1])} - {ui.day(pn.LAST)}"
    change = lambda new, before: f", geçen yıla göre {_signed(new / before - 1)}" if before > 0 else ""  # noqa: E731
    state = {"country": land or ALL, "customer_view": "Kim önemli?", **({"segment": k} if k != WHOLE else {})}
    chart = {"kind": "bars", "title": "Net ciro", "names": list(now.index[:-1]), "values": list(now.revenue[:-1].clip(lower=0)), "labels": [ui.big(v) for v in now.revenue[:-1]], "warn": False}
    base = {"donem": f"{pn.YEAR_12M}: {when}", "ulke": land or ALL, "kapsam": "Yalnızca müşteri numarası bilinen siparişler."}
    if k == WHOLE:
        out = base | {"toplam_musteri": ui.num(now.customers.sum()) + change(now.customers.sum(), old.customers.sum()),
                      "segmentler": [{"ad": n, "musteri": ui.num(x.customers) + change(x.customers, old.customers[n]), "musteri_payi": ui.pct(x.customer_share), "net_ciro": _both(x.revenue) + change(x.revenue, old.revenue[n]), "ciro_payi": ui.pct(x.revenue_share)} for n, x in now.iterrows()]}
        return _pack("Segmentler", [when, land or ALL], out | {"uyari": warn}, "musteriler", state, chart)
    x, b, tip = now.loc[k], old.loc[k], ui.ADVICE[k]
    moves = ui.by_country("transitions", land)
    moves = moves[moves["from"] == k]
    natural = ui.by_country("natural_return", land).set_index("segment").reindex(SEGMENTS).loc[k]
    out = base | {"segment": f"{k}: {ui.MEANING[k]}", "musteri": ui.num(x.customers) + change(x.customers, b.customers), "musteri_payi": ui.pct(x.customer_share), "net_ciro": _both(x.revenue) + change(x.revenue, b.revenue), "ciro_payi": ui.pct(x.revenue_share),
                  "gecen_yil": f"{ui.num(b.customers)} müşteri, {_both(b.revenue)}", "ortanca_sepet": ui.gbp(x.median_basket) if pd.notna(x.median_basket) else None,
                  "gecen_yilkilere_ne_oldu": f"Geçen yıl bu segmentteki {ui.num(moves.customers.sum())} müşterinin {ui.num(moves.customers[moves.to == k].sum())} tanesi aynı segmentte kaldı, {ui.num(moves.lost.sum())} tanesi son 12 ayda hiç sipariş vermedi." if len(moves) else None,
                  "kendiliginden_donen": f"Geçen yıl {ui.num(natural.customers)} müşterinin {ui.num(natural.returned)} tanesi ({ui.pct(natural.rate)}) sonraki 60 günde kampanya olmadan döndü." if pd.notna(natural.customers) and natural.customers else None,
                  "oneri": f"{tip[0]}. {tip[1]}: \"{tip[2]}\". Bu öneri veriden çıkan bir sonuç değil.", "uyari": warn}
    return _pack("Segment: " + k, [when, land or ALL], out, "musteriler", state, chart | {"mark": k})


INPUTS = {"musteri": "customers", "sepet": "basket", "kendiliginden_donen": "natural", "ek_oran": "extra", "marj": "margin", "indirim": "discount", "iletisim": "contact"}
NAMES = {"customers": "müşteri sayısı", "basket": "sepet", "natural": "kendiliğinden dönen", "extra": "ek geri gelen", "margin": "brüt kâr marjı", "discount": "indirim", "contact": "kişi başı iletişim"}


def kampanya_hesabi(a: dict) -> dict:
    land, k = _land(a), a.get("segment", "Riskteki değerliler")
    _, now, warn = _customers(land)
    if not now.customers[k]:
        raise BadArgs(f"{land or ALL}: {k} segmentinde müşteri yok.")
    rate, rate_all = (ui.by_country("natural_return", c).set_index("segment").rate.reindex(SEGMENTS)[k] for c in (land, None))
    data = pn.campaign_start(now.loc[k], rate, rate_all)
    given = {INPUTS[n]: v for n, v in a.items() if n in INPUTS}
    v = {**data, **ui.ASSUMED, **given}
    if v["extra"] + v["natural"] > 100:
        raise BadArgs("Ek oran ile kendiliğinden dönenlerin toplamı 100'ü geçemez.")
    r = pn.campaign(v["customers"], v["extra"] / 100, v["natural"] / 100, v["basket"], v["margin"] / 100, v["discount"] / 100, v["contact"])
    exact = lambda c: f"£{c:.2f}".replace(".", ",").removesuffix(",00")  # noqa: E731
    show = {n: ui.num(v[n]) if n == "customers" else exact(v[n]) if n in ("basket", "contact") else ui.pct(v[n] / 100).replace(",0", "") for n in v}
    reach, net = r["break_even"], round(r["net"], 2)
    reason = {"given": f"zaten dönecek {ui.num(v['customers'] * v['natural'] / 100)} müşteriye verilen indirim ({ui.gbp(r['given'])})", "contact": f"iletişim maliyeti ({ui.gbp(r['contact'])})", "margin": f"indirimin marjı aşması ({ui.gbp(-r['gain'])})", "none": "yok"}[pn.main_reason(r)]
    assumed = [n for n in ui.ASSUMED if n not in given]
    out = {"segment": k, "ulke": land or ALL, "sonuc": "zarar" if net < 0 else "kâr" if net > 0 else "başa baş", "net_kazanc": ui.gbp(r["net"]), "ek_ciro": ui.gbp(r["extra_revenue"]), "ek_siparislerin_kari": ui.gbp(r["gain"]),
           "en_buyuk_gider": reason, "iletisim_maliyeti_toplam": ui.gbp(r["contact"]),
           "basabas": "Başabaş noktası yok: indirim marja eşit veya daha büyük." if reach is None else f"Başabaş için ek geri gelen oranı {ui.pct(reach)} olmalı" + (", ama bu orana ulaşılamaz." if 100 * reach > 100 - v["natural"] else "."),
           "kullanicinin_verdigi": {NAMES[n]: show[n] for n in given} or None, "veriden_gelen": {NAMES[n]: show[n] for n in data if n not in given} or None,
           "varsayim_veriden_gelmez": {NAMES[n]: show[n] for n in assumed} or None, "uyari": warn}
    result = _pack(f"Kampanya hesabı: {k}, indirim {show['discount']}", ["10 Aralık 2010 - 9 Aralık 2011 müşterileri", land or ALL], out, "musteriler",
                   {"country": land or ALL, "customer_view": "Geri kazanırsam ne olur?", "wb_segment": k, "wb_for": (land, k), "wb_guess": None, "wb_open": {"guess": None, "net": r["net"]}, "wb_customers": int(v["customers"]), "wb_basket": max(round(v["basket"]), 1),
                    **{"wb_" + n: float(v[n]) for n in ("natural", "extra", "margin", "discount", "contact")}},
                   {"kind": "rows", "title": "Hesap", "rows": [("Ek siparişlerin kârı", ui.gbp(r["gain"])), ("Kendiliğinden döneceklere indirim", ui.gbp(-r["given"])), ("İletişim maliyeti", ui.gbp(-r["contact"])), ("Net kazanç", ui.gbp(r["net"]))]})
    start = {**data, **ui.ASSUMED}
    rows = {n: (v[c], start[c], c in data, show[c]) for n, c in INPUTS.items()}
    rows = {"segment": (k, "Riskteki değerliler", False, k), "ulke": (land or ALL, ALL, False, land or ALL), **rows}
    result["girdiler"] = [{"girdi": n, "ad": asked.NAMES[n], "deger": rows[n][0], "varsayilan": rows[n][1], "veri": rows[n][2], "goster": rows[n][3]} for n in asked.NAMES]
    return result


TOOLS = {f.__name__: f for f in (ciro_ozeti, urun_ayrintisi, siralama, tahmin, gecmis_deneme, segment, kampanya_hesabi)}


def run(name: str, args: dict) -> dict:
    """Tek giriş kapısı: yalnızca listedeki araçlar, yalnızca şemaya uyan girdiler."""
    found = {d["name"]: d for d in declarations()}.get(name)
    if not found:
        raise BadArgs("Böyle bir araç yok.")
    return TOOLS[name](check_args(args, found["parameters"]))


def plain(sonuc: dict) -> list[tuple[str, str]]:
    """Araç sonucunun düz metni: doğrulanamayan cevabın yerine bu gösterilir."""
    title = lambda k: LABELS.get(k, k.replace("_", " ").capitalize())  # noqa: E731
    out = []
    for k, v in sonuc.items():
        if isinstance(v, dict):
            out.append((title(k), ", ".join(f"{a} {b}" for a, b in v.items())))
        elif isinstance(v, list):
            out += [(next(iter(x[n] for n in ("ad", "hafta") if n in x)), "; ".join(str(w) for n, w in x.items() if n not in ("ad", "hafta", "sira"))) for x in v]
        else:
            out.append((title(k), str(v)))
    return out


LABELS = {
    "urun": "Ürün", "siparis_basina": "Sipariş başına", "cirodaki_payi": "Cirodaki payı", "satis": "Satış", "satisa_baslama": "Satışa başlama", "ne_zamandir_geride": "Ne zamandır geride?",
    "donem": "Dönem", "ulke": "Ülke", "karsilastirma_donemi": "Karşılaştırma dönemi", "net_ciro": "Net ciro", "karsilastirma_net_ciro": "Karşılaştırma dönemi cirosu", "net_ciro_farki": "Ciro farkı", "siparis": "Sipariş", "sepet_ortalamasi": "Sepet ortalaması",
    "iptal_orani": "İptal oranı", "en_yuksek_hafta": "En yüksek hafta", "en_buyuk_haftalik_fark": "En büyük haftalık fark", "beklentiye_fark": "Beklentiye fark", "tek_musteri_etkisi": "Tek müşteri etkisi", "uyari": "Uyarı", "siralama": "Sıralama", "aciklama": "Açıklama", "toplam_tahmin": "Toplam tahmin",
    "beklenen_aralik": "Beklenen aralık", "gecen_yil_ayni_gunler": "Geçen yıl aynı günler", "gecmiste_tutma": "Geçmişte tutma", "o_gunku_tahmin": "O günkü tahmin", "gerceklesen": "Gerçekleşen", "aralik_sonucu": "Aralık sonucu", "toplam_musteri": "Toplam müşteri",
    "musteri": "Müşteri", "musteri_payi": "Müşteri payı", "ciro_payi": "Ciro payı", "gecen_yil": "Geçen yıl", "gecen_yilkilere_ne_oldu": "Geçen yılkilere ne oldu?", "kendiliginden_donen": "Kendiliğinden dönen", "oneri": "Öneri", "sonuc": "Sonuç", "net_kazanc": "Net kazanç",
    "ek_siparislerin_kari": "Ek siparişlerin kârı", "en_buyuk_gider": "En büyük gider", "iletisim_maliyeti_toplam": "Toplam iletişim maliyeti", "basabas": "Başabaş", "kullanicinin_verdigi": "Sizin girdiniz", "varsayim_veriden_gelmez": "Varsayım, veriden gelmez",
}
