import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import filters
import ui
from ui import pn

filters.sidebar()
state = st.session_state
wc, wp, names = ui.sales("country"), ui.sales("product"), ui.product_names()
now, land, item = filters.span(), filters.country(), state.product
old = pn.comparison(*now, state.compare)
versus = "geçen yıla göre" if state.compare == pn.LAST_YEAR else "önceki döneme göre"
name = names.get(item)

in_land = lambda x: x[x.country == land] if land else x  # noqa: E731
base, items = in_land(wc), in_land(wp)                    # seçilen ülke
scope = items[items["product"] == item] if item else base  # ekranda ayrıntısı açık olan
growth = pn.growth(base, now, old)
detail = pn.product_detail(wc, wp, ui.first_sales(), item, land, now, state.compare) if item else None

# --- başlık ------------------------------------------------------------------------
where = " / ".join(x for x in (land, name) if x)
ui.overview_header(f"{ui.day(now[0])} - {ui.day(now[1])}" + ("" if land else ", bütün ülkeler"))
if where:
    with st.container(horizontal=True, vertical_alignment="center", key="crumb"):
        st.button("Geri", icon=":material/arrow_back:", on_click=filters.go_back, key="back")
        st.subheader(where, anchor=False, width="stretch")

s = ui.summary()
if not where and ui.link_row("forecast", f"Sonraki 6 hafta: {ui.big(s['forecast'])} ({ui.big(s['low'])} - {ui.big(s['high'])})", "Bütün ülkeler için tahmin, filtrelerden etkilenmez."):
    st.switch_page("views/tahmin.py")

# --- sayı kartları -------------------------------------------------------------------
m, before = (detail["now"], detail["before"]) if item else (pn.measures(pn.between(scope, now)), pn.measures(pn.between(scope, old)) if old else None)
trend = pn.weekly(scope, *now)
CARDS = [
    ("net", "Net ciro", ui.big, trend.net, "Satış eksi iptal ve indirim." + (" İndirimler ürüne bağlanamadığı için üründe düşülmez." if item else "")),
    ("orders", "Sipariş", ui.num, trend.orders, "Bu ürünü içeren sipariş sayısı." if item else "İptal edilmemiş fatura sayısı."),
    ("basket", "Sipariş başına" if item else "Sepet ortalaması", ui.gbp, trend.gross / trend.orders.where(trend.orders > 0), ("Bu ürünün brüt satışı / onu içeren sipariş." if item else "Brüt satış / sipariş.")),
    ("cancel_rate", "İptal oranı", ui.pct, -trend.cancel / trend.gross.where(trend.gross > 0), "İptal tutarı / brüt satış. İptal, satışın değil iptalin yapıldığı haftaya yazılır."),
]


def delta(key: str) -> tuple[str | None, str]:
    """Değişim metni ve rengi; taban yoksa veya çok küçükse gösterilmez."""
    a, b = m[key], before[key] if before else None
    if a is None or b is None or b <= 0 and key != "cancel_rate":
        return None, "off"
    if key == "cancel_rate":
        d = 100 * (a - b)
        text = f"{abs(d):.1f}".replace(".", ",")
        return ("+" if d > 0 else "-") * (text != "0,0") + text + " puan", "off" if text == "0,0" else "orange" if d > 0 else "primary"
    return ui.plus(ui.pct(a / b - 1), a / b - 1), "primary" if a >= b else "orange"


with st.container(key="cards"):
    for column, (key, title, form, series, tip) in zip(st.columns(4), CARDS):
        text, color = delta(key)
        exact = f" Tam değer: {ui.gbp(m[key])}." if key == "net" else ""
        column.metric(title, form(m[key]) if m[key] is not None else "-", text, delta_color=color, delta_description=versus if text else None, border=True,
                      help=tip + exact + " Çizgi: tam haftalar.", chart_data=series.dropna().tolist() if len(series.dropna()) > 1 else None)
if not old:
    st.caption("Bu dönemin öncesi veride yok; karşılaştırma ve beklenti gösterilmiyor.")


# --- haftalık çizgi -------------------------------------------------------------------
def weekly_box() -> None:
    x = detail["line"] if item else pn.line(scope, now, state.compare, False)
    line_span, mode, w, prev, since = x["span"], x["mode"], x["weeks"], x["before"], x["since"]
    current = "Seçilen dönem" if line_span == now else "Son 52 hafta"
    label = "Geçen yıl" if mode == pn.LAST_YEAR else "Önceki dönem"
    top = w.net.idxmax()
    text = f"En yüksek hafta {ui.day(top)}: {ui.big(w.net[top])}."
    if since is not None:
        text = f"4 haftalık toplam, {ui.day(since)} haftasından beri geçen yılın altında." if since > w.index[3] else "4 haftalık toplam, bütün bu süre boyunca geçen yılın altında."
    st.markdown("**Haftalık net ciro**", help="Pazartesi başlayan tam haftalar; yarım haftalar çizilmez. Satıcı yılbaşında kapalı olduğu için ciro sıfıra iner."
                + (" Ürün ayrıntısında çizgi en az 52 haftayı gösterir; seçilen dönem gölgelidir ve karşılaştırma her zaman geçen yıldır." if item else ""))
    st.caption(text)
    fig = go.Figure()
    dates = [f"{ui.day(d)} haftası" for d in w.index]
    for y, title, color, width in ((prev, label, ui.GRAY, 1.8), (w.net, current, ui.GREEN, 2.8)):
        if y.notna().any():
            fig.add_scatter(x=w.index, y=y, name=title, mode="lines" if len(w) > 14 else "lines+markers", line=dict(color=color, width=width), customdata=dates,
                            text=["" if pd.isna(v) else ui.gbp(v) for v in y], hovertemplate="%{customdata}<br>" + title + ": %{text}<extra></extra>")
    if line_span != now:
        fig.add_vrect(x0=now[0], x1=w.index[-1], fillcolor=ui.tint(ui.GREEN, .1), line_width=0, layer="below")
    step = max(1, round(len(w) / 7))
    ticks = list(w.index[::step])
    fig.update_xaxes(tickvals=ticks, ticktext=[f"{d.day} {ui.MONTHS[d.month - 1]}" + (f" {d.year % 100}" if len(w) > 60 else "") for d in ticks])
    ui.auto_money_axis(fig, pd.concat([w.net, prev]))
    ui.chart(fig, "weekly", 160)


# --- sıralamalar ------------------------------------------------------------------------
lands = pn.ranking(wc if not item else wp[wp["product"] == item], "country", now, old, pn.growth(wc, now, old))
goods = pn.ranking(items, "product", now, old, growth)
goods["late"] = pn.started_late(ui.first_sales().reindex(goods.index), old)
lands["late"] = False
SORTS = {"Geride kalan": ("gap", True), "Öne geçen": ("gap", False), "En çok satan": ("net", False)}


def ranking_box(kind: str, title: str, t: pd.DataFrame, label, default: str, count: int) -> None:
    tip = ("Beklenti: karşılaştırma dönemindeki ciro x " + ("bu ülkedeki" if land and kind == "product" else "toplam") + " cironun değişimi" + (f" ({ui.plus(ui.pct(growth - 1), growth - 1)})" if growth else "")
           + f". Yüzde, beklentisi {ui.gbp(pn.MIN_BASE[kind])} altında olanlarda gösterilmez; birkaç sipariş sonucu değiştirebilir." + (" \"Yeni\": karşılaştırma dönemi içinde satışa başladı, beklentisi eksik." if kind == "product" else "") + " Ayrıntı için satıra tıklayın.")
    with st.container(horizontal=True, vertical_alignment="center", key=f"head_{kind}"):
        st.markdown(f"**{title}**", help=tip, width="stretch")
        sort = st.segmented_control("Sıralama", list(SORTS), default=default, key=f"sort_{kind}", label_visibility="collapsed", required=True) if old else "En çok satan"
    by, up = SORTS[sort or default]
    t = t.sort_values(by, ascending=up)
    t = t[t.gap < 0] if sort == "Geride kalan" else t[t.gap > 0] if sort == "Öne geçen" else t[t.net > 0]
    if t.empty:
        st.caption("Bu seçimde listelenecek satır yok.")
        return
    more = state.get(f"more_{kind}", False)
    top = t[by].abs().max()
    ui.row_head(["Ülke" if kind == "country" else "Ürün", "Ciro", "Beklentiye fark" if old else ""])
    for key, x in t.head(20 if more else count).iterrows():
        gap = "" if not old else ui.plus(ui.big(x.gap), x.gap) + (" <i>yeni</i>" if x.late else f" <i>{ui.plus(ui.pct(x.gap / x.expected, 0), x.gap)}</i>" if x.enough else "")
        ui.row(f"{kind}_{key}", label(key), ui.big(x.net), gap, abs(x[by]) / top, ui.ORANGE if by == "gap" and x.gap < 0 else ui.GREEN, filters.open_detail, (kind, key))
    if len(t) > count:
        st.toggle(f"İlk {min(20, len(t))} satırı göster", key=f"more_{kind}")


# --- önce neye bakmalı --------------------------------------------------------------------
def watch_box() -> None:
    st.markdown("**Önce neye bakmalı?**", help="Beklentiden %5'ten fazla geride kalan en büyük ülke ve sterlin olarak en büyük ürün kayıpları. Seçilen filtrelere göre hesaplanır. "
                "Stok ve fiyat bilgisi veride yok; satışın düşmesi ürünün tükendiğini de gösterebilir.")
    todo = pn.watch(None if land else lands, goods) if old else []
    if not todo:
        st.caption("Bu seçimde karşılaştırma dönemi yok." if not old else "Beklentinin belirgin altında kalan yok.")
        return
    st.caption("Beklentinin en çok altında kalanlar. Ayrıntı için tıklayın.")
    for i, (kind, key) in enumerate(todo, 1):
        x = (lands if kind == "country" else goods).loc[key]
        action = "Büyük müşterileri arayın." if kind == "country" else "Stoku ve fiyatı kontrol edin."
        ui.todo_row(f"todo_{i}", key if kind == "country" else names[key], f"{ui.big(-x.gap)} geride ({ui.pct(x.gap / x.expected, 0)}). {action}", filters.open_detail, (kind, key))


# --- ayrıntı bilgileri ----------------------------------------------------------------------
def facts_box() -> None:
    kind, key = ("product", item) if item else ("country", land)
    parent = pn.between(wc, now).net.sum()
    g = growth if item else pn.growth(wc, now, old)
    x = detail["row"] if item else lands.reindex([key]).iloc[0]
    late = item and detail["late"]
    share = detail["share"] if item else x.net / parent if parent > 0 and pd.notna(x.net) else None
    st.markdown("**Ayrıntı**", help="Beklenti: karşılaştırma dönemindeki ciro x toplam cironun değişimi.")
    st.caption(f"Ürün kodu {item}" if item else "Seçilen ülkenin toplam içindeki yeri.")
    rows = [("Cirodaki payı", ui.pct(share) if share is not None else "-")]
    if g and pd.notna(x.expected):
        rows += [("Beklenti", ui.big(x.expected)), ("Gerçekleşen", ui.big(x.net)), ("Beklentiye fark", ui.plus(ui.big(x.gap), x.gap) + (f" ({ui.plus(ui.pct(x.gap / x.expected), x.gap)})" if x.enough and not late else ""))]
        if late:
            rows.append(("Satışa başlama (karşılaştırma eksik)", ui.day(ui.first_sales()[key])))
    f = ui.table("facts")
    f = f[(f.kind == kind) & (f.key == key)]
    if len(f) and not (item and land):
        one = f.iloc[0]
        rows.append(("Tek müşteri etkisi*", f"{'Var' if one.single_customer else 'Yok'} ({ui.pct(one.top1_share, 0)})"))
    ui.facts(rows)
    if len(rows) and rows[-1][0].endswith("*"):
        st.caption("*Son 12 tam hafta için hesaplandı, filtreden etkilenmez.")


# --- yerleşim ----------------------------------------------------------------------------------
left, right = st.columns([1.9, 1])
with left.container(border=True, height="stretch", key="box_weekly"):
    weekly_box()
with right.container(border=True, height="stretch", key="box_side"):
    if where:
        facts_box()
    else:
        watch_box()
if item:
    with st.container(border=True, key="box_country"):
        if land:
            st.markdown("**Ülkeler**")
            st.caption(f"Ülke filtresi {land} olduğu için ülke sıralaması gösterilmiyor.")
        else:
            ranking_box("country", "Bu ürünün ülkeleri", lands, str, "En çok satan", 6)
elif land:
    left, right = st.columns([1.9, 1])
    with left.container(border=True, height="stretch", key="box_product"):
        ranking_box("product", f"{land} ürünleri", goods, names.get, "Geride kalan", 6)
    with right.container(border=True, height="stretch", key="box_watch"):
        watch_box()
else:
    left, right = st.columns(2)
    with left.container(border=True, height="stretch", key="box_country"):
        ranking_box("country", "Ülkeler", lands, str, "En çok satan", 6)
    with right.container(border=True, height="stretch", key="box_product"):
        ranking_box("product", "Ürünler", goods, names.get, "Geride kalan", 6)
ui.footer()
