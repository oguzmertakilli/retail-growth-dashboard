import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import filters
import ui
from ui import pn

state = st.session_state
filters.init()
with st.sidebar:
    filters.country_box("Segment, müşterinin bütün alışverişinden gelir; ülkeye göre yeniden hesaplanmaz. Birden fazla ülkeden alan 12 müşteri bir kez, en çok alışveriş yaptığı ülkede sayılır ve cirosunun tamamı oraya yazılır. Bu yüzden ülkelerin toplamı bütün ülkelere eşittir.")
    st.caption("Genel Bakış ile ortak seçim. Orada ciro siparişin ülkesine yazılır ve müşteri numarası olmayan siparişleri de içerir; bu yüzden ülke ciroları aynı değildir.")
s, land = ui.summary(), filters.country()
ORDER = list(ui.table("segments").segment.unique())


old, now = (pn.segment_year(ui.by_country("segments", land), y, ORDER) for y in (1, 2))
moves, natural = ui.by_country("transitions", land), ui.by_country("natural_return", land).set_index("segment").reindex(ORDER)
WHO, BACK, REPEAT = "Kim önemli?", "Geri kazanırsam ne olur?", "Geri geliyorlar mı?"
CHAMPION, RISK, NEGATIVE = "Şampiyonlar", "Riskteki değerliler", "Net cirosu sıfır veya eksi"
ui.overview_header("Müşteri numarası bilinen siparişler, son 12 ay, " + (land or "bütün ülkeler"))
view = st.segmented_control("Görünüm", [WHO, BACK, REPEAT], default=WHO, key="customer_view", label_visibility="collapsed", required=True)


def few() -> None:
    """Az müşterili ülke uyarısı."""
    if now.customers.sum() < 30:
        ui.html(f'<div class="warnline"><b>{land}: {ui.num(now.customers.sum())} müşteri.</b> Az müşteri, oranlar yanıltıcı olabilir.</div>')


def signed(a: float, b: float) -> str:
    """b'nin a'ya göre değişimi; taban artı değilse yüzde anlamsızdır."""
    return ui.plus(ui.pct(b / a - 1), b / a - 1) if a > 0 else "hesaplanmaz"


# --- A) kim önemli? ----------------------------------------------------------------------
def pick(k: str) -> None:
    state.segment = k


def pick_from_chart() -> None:
    points = state.shares.selection.points
    if points:
        c = points[0]["customdata"]
        state.segment = c[0] if isinstance(c, list) else c


def share_chart() -> None:
    fig = go.Figure()
    for col, name, color in (("customer_share", "Müşteri payı", ui.GRAY), ("revenue_share", "Ciro payı", ui.GREEN)):
        fig.add_bar(y=ORDER, x=now[col], name=name, orientation="h", customdata=ORDER, marker=dict(color=color, cornerradius=3), text=[ui.pct(v, 0) if v >= 0 else "" for v in now[col]], textposition="outside", cliponaxis=False,
                    hovertext=[f"{k}<br>{name}: {ui.pct(v)}" for k, v in now[col].items()], hoverinfo="text", selected=dict(marker=dict(opacity=1)), unselected=dict(marker=dict(opacity=1)))
    i = ORDER.index(state.segment)
    fig.add_hrect(y0=i - .5, y1=i + .5, fillcolor=ui.tint(ui.GREEN, .1), line_width=0, layer="below")
    fig.update_layout(barmode="group", bargap=.3, bargroupgap=.05, clickmode="event+select")
    fig.update_yaxes(range=[len(ORDER) - .5, -.5], showgrid=False, tickvals=ORDER, ticktext=[k.replace("Riskteki değerliler", "Riskteki<br>değerliler").replace("Net cirosu sıfır veya eksi", "Net cirosu<br>sıfır veya eksi") for k in ORDER])
    fig.update_xaxes(visible=False, range=[min(now.revenue_share.min(), 0) - .02, now.revenue_share.max() * 1.15])
    ui.chart(fig, "shares", 285, on_select=pick_from_chart)


def who() -> None:
    state.setdefault("segment", CHAMPION)
    k = state.segment
    few()
    if land:
        t = ui.by_country("totals", land).query("year == 2").iloc[0]
        share = t.largest / t.revenue if t.revenue > 0 else None
        biggest = ("En büyük müşteri", ui.pct(share) if share is not None and share <= 1 else "-", "ülkenin ciro payı", "off", "Tek bir müşterinin bu ülkenin cirosundaki payı. Yüksekse ülkenin sonucu o müşteriye bağlıdır.")
    else:
        top = ui.table("concentration").query("year == 2").iloc[0]
        biggest = (f"En büyük {ui.num(top.customers)} müşteri", ui.pct(top.revenue_share), "ciro payı", "off", "Müşterilerin en büyük %1'i. Birkaç müşterinin gitmesi toplam ciroyu oynatır.")
    grew = now.customers.sum() - old.customers.sum()
    ui.cards("who", [
        ("Müşteri", ui.num(now.customers.sum()), f"{signed(old.customers.sum(), now.customers.sum())} geçen yıla göre" if old.customers.sum() else "geçen yıl yoktu", "primary" if grew > 0 else "orange" if grew < 0 else "off", "Bir önceki 12 ay: 10 Aralık 2009 - 9 Aralık 2010. Yılda en az bir hareketi olan müşteriler."),
        ("Şampiyon ciro payı", ui.pct(now.revenue_share[CHAMPION]), f"müşteri payı {ui.pct(now.customer_share[CHAMPION])}", "off", f"Müşteri numarası bilinen net ciro ({ui.gbp(now.revenue.sum())}) içindeki pay." + ("" if land else f" Toplam cironun {ui.pct(s['unnamed_share'])} kadarında müşteri numarası yok.")),
        ("Riskteki değerliler", ui.num(now.customers[RISK]), f"son 12 ayda {ui.big(now.revenue[RISK])}", "orange" if now.customers[RISK] else "off", "Sık alan veya çok harcayan, ama 66 günden uzun süredir sipariş vermeyen müşteriler."),
        biggest])
    left, right = st.columns([1.5, 1])
    with left:
        with st.container(border=True, key="box_shares"):
            st.markdown("**Müşteri payı ve ciro payı**", help="Her müşteri tek segmentte. Segment, son siparişin tarihine, sipariş sayısına ve net ciroya göre belirlenir; sınırlar iki yılda da aynı.")
            st.caption((f"Şampiyonlar müşterilerin {ui.pct(now.customer_share[CHAMPION], 0)} kadarı, cironun {ui.pct(now.revenue_share[CHAMPION], 0)} kadarı." if now.customers[CHAMPION] else "Bu ülkede Şampiyon yok.") + " Ayrıntı için çubuğa veya satıra tıklayın.")
            share_chart()
        with st.container(border=True, key="box_segments"):
            ui.row_head(["Segment", "Müşteri", "Net ciro"])
            for i, (name, x) in enumerate(now.iterrows()):
                ui.row(f"segment_{i}", name, ui.num(x.customers), ui.gbp(x.revenue), max(x.revenue, 0) / max(now.revenue.max(), 1), ui.GREEN, pick, (name,))
            ui.html(f'<div class="r p sum"><span class="n"><b>Toplam</b></span><span>{ui.num(now.customers.sum())}</span><span>{ui.gbp(now.revenue.sum())}</span></div>')
    with right.container(border=True, height="stretch", key="box_segment"):
        a, b, tip = old.loc[k], now.loc[k], ui.ADVICE[k]
        st.markdown(f"**{k}**", help="Parantez içi: bir önceki 12 aya göre değişim. Ortanca sepet: siparişlerin yarısı bundan küçük, yarısı büyük; iptaller düşülmeden.")
        st.caption(ui.MEANING[k])
        ui.facts([("Müşteri", f"{ui.num(b.customers)} ({signed(a.customers, b.customers)})"), ("Net ciro", f"{ui.gbp(b.revenue)} ({signed(a.revenue, b.revenue)})"), ("Ortanca sepet", ui.gbp(b.median_basket) if pd.notna(b.median_basket) else "-"),
                  ("Geçen yıl", f"{ui.num(a.customers)} müşteri, {ui.big(a.revenue)}")])
        ui.html(f'<p class="lead"><b>Öneri: {tip[0]}.</b> {tip[1]}: "{tip[2]}". Ölçü: {tip[3].lower()}.</p>')
        m = moves[(moves["from"] == k) & (moves.customers > 0)].sort_values("customers", ascending=False)
        total, stay = m.customers.sum(), m.customers[m.to == k].sum()
        ui.html('<p class="gap"></p>')
        st.markdown("**Ertesi yıl nereye gittiler?**", help="Geçen yılın sonunda bu segmentte olanların, son 12 ayın sonundaki yeri. \"Kaybedilen\" geçen yıl sipariş verip son 12 ayda hiç vermeyenlerdir; yalnızca iadesi olanlar da kayıptır, ama listede kendi segmentinde görünür.")
        st.caption(f"Geçen yılki {ui.num(total)} müşterinin {ui.num(stay)} tanesi aynı segmentte. Kaybedilen: {ui.num(m.lost.sum())}." if total else "Geçen yıl bu segmentte müşteri yoktu.")
        if total:
            ui.plain_rows(["Son 12 aydaki yeri", "Müşteri", "Payı"], [[{"2. yılda yok": "Hiç hareketi yok", k: k + " (aynı)"}.get(x.to, x.to), ui.num(x.customers), ui.pct(x.customers / total)] for x in m.itertuples()])
        st.caption("Öneri veriden çıkan sonuç değildir; etkisi, bir gruba hiçbir şey göndermeden karşılaştırılarak ölçülür.")


# --- B) geri kazanırsam ne olur? ------------------------------------------------------------
TARGETS = [k for k in ORDER if k != NEGATIVE and now.customers[k] > 0]
ASSUMED = {"wb_" + k: v for k, v in ui.ASSUMED.items()}
YES, NO = "Kazandırır", "Zarar ettirir"
HIDDEN = "Gizli"


def from_data() -> None:
    k = state.wb_segment
    start = pn.campaign_start(now.loc[k], natural.rate[k], ui.table("natural_return").set_index("segment").rate[k])
    state.wb_customers, state.wb_basket, state.wb_natural, state.wb_for = start["customers"], start["basket"], start["natural"], (land, k)
    ask_again()


def restart() -> None:
    state.update(ASSUMED)
    from_data()


def ask_again() -> None:
    state.wb_open = state.wb_guess = None


def result() -> dict:
    return pn.campaign(state.wb_customers, state.wb_extra / 100, state.wb_natural / 100, state.wb_basket, state.wb_margin / 100, state.wb_discount / 100, state.wb_contact)


def show() -> None:
    state.wb_open = {"guess": state.get("wb_guess"), "net": result()["net"]}


def point(x: float) -> str:
    """Yüzde olarak verilmiş sayı: 8.4 -> %8,4"""
    return ui.pct(x / 100)


def sentence(r: dict) -> str:
    """Sonucun tek cümlesi; zarar ve başabaş olmayan durum açıkça yazılır."""
    if round(r["net"], 2) < 0:
        text = '<b class="bad">Bu kampanya zarar ettirir.</b> '
    elif round(r["net"], 2) > 0:
        text = "<b>Bu kampanya kazandırır.</b> "
    else:
        text = "<b>Ne kazandırır ne kaybettirir.</b> "
    if r["break_even"] is None:
        return text + "Başabaş noktası yok: indirim marja eşit veya daha büyük, yani ek siparişler kâr bırakmıyor. Kaç kişi dönerse dönsün kampanya kâra geçmez."
    need, room = 100 * r["break_even"], 100 - state.wb_natural
    if need > room:
        return text + f"Başabaş için {point(need)} ek dönüş gerekiyor; kendiliğinden dönenler çıkınca geriye yalnızca {point(room)} kalıyor. Bu koşullarda başabaşa ulaşılamaz."
    return text + f"Başabaş için 100 müşteriden {need:.1f} tanesinin kampanya sayesinde dönmesi gerekiyor.".replace(".", ",", 1) + f" Varsayım: {point(state.wb_extra)}."


def reason(r: dict) -> str:
    """Kaybın veya kazancın ana nedeni, tek cümle."""
    back, more = ui.num(state.wb_customers * state.wb_natural / 100), ui.num(state.wb_customers * state.wb_extra / 100)
    cost = {"given": f"zaten dönecek {back} müşteriye verilen indirim ({ui.gbp(r['given'])})", "contact": f"{ui.num(state.wb_customers)} kişiye ulaşmanın maliyeti ({ui.gbp(r['contact'])})",
            "margin": f"indirimin marjı aşması: her ek sipariş zararına satılıyor ({ui.gbp(-r['gain'])})", "none": ""}[pn.main_reason(r)]
    if round(r["net"], 2) < 0:
        return f"Zararın en büyük nedeni, {cost}."
    if round(r["net"], 2) > 0:
        return f"Kazancın ana nedeni, kampanyanın geri getirdiği {more} ek müşterinin kârı ({ui.gbp(r['gain'])})" + (f"; bunu en çok azaltan, {cost}." if cost else ".")
    return "Ek siparişlerin kârı, giderlere eşit."


def curve(r: dict) -> None:
    room = 100 - state.wb_natural
    end = min(room, max(10, 2 * state.wb_extra, 1.5 * 100 * (r["break_even"] or 0)))
    x = [end * i / 40 for i in range(41)]
    f = lambda e: pn.campaign(state.wb_customers, e / 100, state.wb_natural / 100, state.wb_basket, state.wb_margin / 100, state.wb_discount / 100, state.wb_contact)["net"]  # noqa: E731
    y = pd.Series([f(e) for e in x])
    fig = go.Figure(go.Scatter(x=x, y=y, mode="lines", line=dict(color=ui.GREEN, width=2.8), name="Net kazanç", text=[f"Ek geri gelen {point(e)}<br>Net kazanç: {ui.gbp(v)}" for e, v in zip(x, y)], hovertemplate="%{text}<extra></extra>"))
    fig.add_scatter(x=[state.wb_extra], y=[r["net"]], mode="markers", marker=dict(size=12, color=ui.ORANGE, line=dict(color="white", width=2)), name="Varsayım", text=[f"Varsayım: {point(state.wb_extra)}<br>Net kazanç: {ui.gbp(r['net'])}"], hovertemplate="%{text}<extra></extra>")
    ui.auto_money_axis(fig, y)
    low, high = min(y.min(), 0), max(y.max(), 0)
    pad = max(high - low, 1) * .08
    fig.update_yaxes(range=[low - pad, high + pad])
    fig.add_hline(y=0, line=dict(color=ui.INK, width=1))
    step = next(k for k in (1, 2, 5, 10, 20, 25) if end / k <= 6)
    ticks = [step * i for i in range(int(end // step) + 1)]
    fig.update_xaxes(tickvals=ticks, ticktext=[f"%{t}" for t in ticks], range=[-end * .02, end * 1.03], title=dict(text="Kampanyanın ek geri getirdiği oran", font=dict(size=13)))
    ui.chart(fig, "curve", 200)


def winback() -> None:
    few()
    if state.get("wb_segment") not in TARGETS:
        state.wb_segment = RISK if RISK in TARGETS else TARGETS[0]
    if "wb_customers" not in state:
        restart()
    elif state.wb_for != (land, state.wb_segment):  # segment veya ülke değişti: veriden gelen başlangıç değerleri yenilenir
        from_data()
    state.wb_extra = min(state.wb_extra, 100 - state.wb_natural)
    k, opened = state.wb_segment, state.wb_open
    r = result() if opened else None
    ui.html('<span class="tag">Ek oran, marj, indirim ve iletişim maliyeti: senin varsayımın</span>')
    if opened:
        need = r["break_even"]
        reach = need is not None and 100 * need <= 100 - state.wb_natural
        cards = [("Ek ciro", ui.big(r["extra_revenue"]), "indirimden önce", "off", f"Müşteri x ek oran x sepet = {ui.gbp(r['extra_revenue'])}. Ek siparişlerin indirimi düşünce {ui.gbp(r['extra_revenue'] * (1 - state.wb_discount / 100))}. Dönen herkesin bir sipariş verdiği varsayılır."),
                 ("Net kazanç", ui.big(r["net"]), "zarar" if round(r["net"], 2) < 0 else "kâr" if round(r["net"], 2) > 0 else "başa baş", "orange" if round(r["net"], 2) < 0 else "primary", f"Tam değer: {ui.gbp(r['net'])}."),
                 ("Başabaş için ek oran", ui.pct(need) if need is not None else "Yok", f"varsayım {point(state.wb_extra)}" if reach else "ulaşılamaz" if need is not None else "indirim marjı yiyor", "off" if reach else "orange", "Net kazancı sıfırlayan ek geri gelme oranı.")]
    else:
        cards = [(a, HIDDEN, "önce tahmin", "off", None) for a in ("Ek ciro", "Net kazanç", "Başabaş için ek oran")]
    ui.cards("winback", cards)
    base = natural.customers[k] if pd.notna(natural.customers[k]) else 0
    source = f"geçen yılın sonunda {'bu ülkede ' if land else ''}bu segmentteki {ui.num(base)} müşterinin {ui.num(natural.returned[k])} tanesi, sonraki 60 günde (10 Aralık 2010 - 7 Şubat 2011) zaten sipariş verdi." if base else "geçen yıl bu ülkede bu segmentte müşteri yoktu, bütün ülkelerin oranı kullanıldı."
    left, right = st.columns([1, 1.25])
    with left.container(border=True, height="stretch", key="box_controls"):
        st.markdown("**Kampanya**")
        st.selectbox("Segment", TARGETS, key="wb_segment")
        with st.container(key="pair_inputs"):
            a, b = st.columns(2)
            a.number_input("Ulaşılacak müşteri", 1, 100_000, step=10, key="wb_customers", help=f"Başlangıç değeri veriden: segmentteki {ui.num(now.customers[k])} müşterinin hepsi. İletişim izni olanların sayısını bilmiyoruz.")
            b.number_input("Sepet (£)", 1, 100_000, step=10, key="wb_basket", help=f"Başlangıç değeri veriden: ortanca sepet, indirimden önce. Ortalama sepet {ui.gbp(natural.mean_basket[k])}; birkaç büyük sipariş onu yükseltiyor.")
            a.number_input("Kendiliğinden dönen (%)", 0.0, 100.0, step=1.0, format="%.1f", key="wb_natural",
                           help=f"Başlangıç değeri veriden: {source} İndirimi onlar da kullanır.")
            b.number_input("Ek geri gelen (%)", 0.0, float(100 - state.wb_natural), step=1.0, format="%.1f", key="wb_extra", help="Yalnızca kampanya sayesinde dönenler; kendiliğinden dönecekler buna dahil değil. Varsayım, veriden gelmiyor.")
            a.number_input("Brüt kâr marjı (%)", 0.0, 100.0, step=1.0, format="%.1f", key="wb_margin", help="Varsayım. Bu veride maliyet bilgisi yok.")
            b.number_input("İndirim (%)", 0.0, 100.0, step=1.0, format="%.1f", key="wb_discount", help="Varsayım. Dönen herkesin kullandığı kabul edilir.")
            a.number_input("İletişim, kişi başı (£)", 0.0, 1000.0, step=.5, format="%.2f", key="wb_contact", help="Varsayım. Ulaşılan herkes için ödenir, dönmeyenler dahil.")
        if base < 30:
            st.caption(f"Kendiliğinden dönen: {source}" + (" Bu kadar az kişiden gelen orana tek başına güvenmeyin." if base else ""))
        st.button("Başlangıç değerlerine dön", on_click=restart, key="reset_campaign", width="stretch")
    with right.container(border=True, height="stretch", key="box_guess"):
        if not opened:
            st.markdown("**Sence kazandırır mı?**")
            st.markdown(f"{ui.num(state.wb_customers)} müşteriye {point(state.wb_discount)} indirim gönderiliyor. Kampanya {point(state.wb_extra)} ek müşteri getiriyor; {point(state.wb_natural)} zaten dönecekti.")
            st.segmented_control("Tahmin (isteğe bağlı)", [YES, NO], key="wb_guess")
            st.button("Hesabı göster", type="primary", on_click=show, key="show_result", width="stretch")
            return
        with st.container(horizontal=True, vertical_alignment="center", key="head_result"):
            st.markdown("**Sonuç**", width="stretch")
            st.button("Yeniden tahmin et", on_click=ask_again, key="ask_again")
        ui.html(f'<p class="lead">{sentence(r)}</p><p class="lead">{reason(r)}</p>')
        if opened["guess"]:
            right_guess = (opened["guess"] == YES) == (round(opened["net"], 2) > 0)
            st.caption(f"Tahmin: {opened['guess'].lower()}. Hesap açıldığında sonuç {ui.gbp(opened['net'])} idi, tahmin {'tuttu' if right_guess else 'tutmadı'}.")
        ui.facts([("Ek siparişlerin kârı", ui.gbp(r["gain"])), ("Kendiliğinden döneceklere indirim", ui.gbp(-r["given"])), ("İletişim maliyeti", ui.gbp(-r["contact"])), ("Net kazanç", ui.gbp(r["net"]))])
        curve(r)


# --- C) geri geliyorlar mı? -----------------------------------------------------------------
def repeat() -> None:
    with st.container(border=True, key="box_repeat"):
        month, year = round(10 * s["retention_month1"]), round(10 * s["second_order_year"])
        st.markdown(f"**Yeni gelen 10 müşteriden {month} tanesi ertesi ay, {year} tanesi bir yıl içinde yeniden sipariş veriyor.**", help=f"Ocak - Kasım 2010 arasında ilk siparişini verenler: ertesi ay {ui.pct(s['retention_month1'])}, 365 gün içinde {ui.pct(s['second_order_year'])}.")
        if land:
            st.caption(f"Bu harita bütün ülkeler içindir; {land} seçimi onu değiştirmez.")
        st.caption("Satır: ilk siparişini o ay verenler. Hücre: kaçta kaçı (%) o kadar ay sonra sipariş verdi.")
        co = ui.table("cohorts")
        c = co[co.age > 0].copy()
        c["label"] = [f"{ui.MONTHS[int(x[5:]) - 1]} {x[2:4]}" + ("*" if x == "2009-12" else "") for x in c.cohort]
        labels = list(dict.fromkeys(c.label))
        z = c.pivot(index="label", columns="age", values="retention").reindex(labels) * 100
        part = c[c.month == "2011-12"].set_index(["label", "age"]).index
        text = [["" if pd.isna(z.loc[l, a]) else f"{z.loc[l, a]:.0f}" + ("'" if (l, a) in part else "") for a in z.columns] for l in labels]
        hover = [["" if pd.isna(z.loc[l, a]) else f"{l}, {a} ay sonra: {point(z.loc[l, a])}" for a in z.columns] for l in labels]
        fig = go.Figure(go.Heatmap(z=z.to_numpy(), x=[str(a) for a in z.columns], y=labels, text=text, texttemplate="%{text}", textfont=dict(size=12, color=ui.INK), xgap=2, ygap=2, customdata=hover,
                                   zmin=0, zmax=50, colorscale=[[0, ui.tint(ui.GREEN, .04)], [1, ui.tint(ui.GREEN, .55)]], showscale=False, hoverongaps=False, hovertemplate="%{customdata}<extra></extra>"))
        fig.update_yaxes(autorange="reversed", type="category", showgrid=False)
        fig.update_xaxes(side="top", type="category", title=dict(text="İlk siparişten kaç ay sonra", font=dict(size=13)))
        ui.chart(fig, "cohorts", 560, legend=False)
        st.caption("\\* Aralık 2009 gerçek yeni müşteri değil: veri o ay başladığı için eski müşterileri de içeriyor. ' işaretli hücreler eksik: Aralık 2011'in yalnızca ilk 9 günü var.")


ui.hold_campaign()
if now.customers.sum() or view == REPEAT:
    {WHO: who, BACK: winback, REPEAT: repeat}[view]()
else:
    ui.html(f'<div class="warnline"><b>{land}: son 12 ayda müşteri numarası bilinen sipariş yok.</b> Soldan başka ülke seçin.</div>')
ui.footer()
