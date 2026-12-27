import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import ui
from ui import pn

state = st.session_state
s, days, weeks = ui.summary(), ui.table("forecast"), ui.table("forecast_weeks").set_index("week")
FUTURE, PAST, WHATIF = "Gelecek 6 hafta", "Geçmişte dene", "Senaryo"
HIDDEN = "Gizli"
label = {k: ui.span(w.start, w.end) for k, w in weeks.iterrows()}

ui.overview_header(f"Tahmin dönemi {ui.day(s['forecast_start'])} - {ui.day(s['forecast_end'])}")
view = st.segmented_control("Görünüm", [FUTURE, PAST, WHATIF], default=FUTURE, key="view", label_visibility="collapsed", required=True)


def bars(fig: go.Figure, x, y, name: str, color: str, custom=None, group=None) -> None:
    fig.add_bar(x=x, y=y, name=name, offsetgroup=group, marker=dict(color=color, cornerradius=3), customdata=custom, text=[ui.gbp(v) if pd.notna(v) else "" for v in y], textposition="none",
                hovertemplate="%{x}<br>" + name + ": %{text}<extra></extra>", selected=dict(marker=dict(opacity=1)), unselected=dict(marker=dict(opacity=1)))


def spread(low: float, high: float) -> str:
    return f"{ui.big(low)} - {ui.big(high)}"


# --- A) gelecek 6 hafta ------------------------------------------------------------------
def pick_from_chart() -> None:
    points = state.future_weeks.selection.points
    if points:
        state.week = points[0]["customdata"][0] if isinstance(points[0]["customdata"], list) else points[0]["customdata"]


def pick_week(k: int) -> None:
    state.week = k


def daily_chart(show_alt: bool) -> None:
    main, alt = (days[(days.role == r) & ~days.is_closed] for r in ("main", "alt"))
    before = days[(days.role == "main") & (days.last_year > 0)]
    hole = pd.Timestamp("2011-12-28")
    fig = go.Figure()
    for k, part in enumerate((main[main.date < hole], main[main.date > hole])):
        fig.add_scatter(x=[*part.date, *part.date[::-1]], y=[*part.high80, *part.low80[::-1]], fill="toself", fillcolor=ui.tint(ui.GREEN, .16), line=dict(width=0),
                        name="Günlük aralık", showlegend=k == 0, hoverinfo="skip")
    for x, col, name, color, width in ((before, "last_year", "Geçen yıl (364 gün önce)", ui.GRAY, 1.8), (main, "forecast", "Tahmin", ui.GREEN, 2.8), *([(alt, "forecast", "Alternatif senaryo", ui.ORANGE, 2)] if show_alt else [])):
        x = pd.concat([x, pd.DataFrame({"date": [hole]})]).sort_values("date")  # yılbaşı kapanışında çizgi kesilir
        fig.add_scatter(x=x.date, y=x[col], name=name, mode="lines", line=dict(color=color, width=width), customdata=[ui.day(d) for d in x.date],
                        text=["" if pd.isna(v) else ui.gbp(v) for v in x[col]], hovertemplate="%{customdata}<br>" + name + ": %{text}<extra></extra>")
    ticks = list(weeks.start)
    fig.update_xaxes(tickangle=0, tickvals=ticks, ticktext=[f"{d.day} {ui.MONTHS[d.month - 1]}" for d in ticks])
    ui.auto_money_axis(fig, main.high80)
    ui.chart(fig, "future_days", 235)


def weekly_chart(show_alt: bool) -> None:
    fig = go.Figure()
    x, ids = [label[k] for k in weeks.index], list(weeks.index)
    bars(fig, x, weeks.last_year, "Geçen yılın eş günleri", ui.GRAY, custom=ids)
    bars(fig, x, weeks.main, "Tahmin", ui.GREEN, custom=ids)
    if show_alt:
        bars(fig, x, weeks.alt, "Alternatif senaryo", ui.ORANGE, custom=ids)
    fig.update_layout(barmode="group", bargap=.32, bargroupgap=.06, clickmode="event+select")
    i = ids.index(state.week)
    fig.add_vrect(x0=i - .5, x1=i + .5, fillcolor=ui.tint(ui.GREEN, .1), line_width=0, layer="below")
    ui.auto_money_axis(fig, pd.concat([weeks.main, weeks.last_year, weeks.alt]))
    ui.chart(fig, "future_weeks", 235, on_select=pick_from_chart)


def week_story(show_alt: bool) -> None:
    w = weeks.loc[state.week]
    d = days[(days.role == "main") & (days.week == state.week)]
    st.markdown(f"**{label[state.week]}: tahmin nasıl oluştu?**", help="Oran, son 28 günün cirosunun 364 gün öncesine bölümüdür. 364 gün, haftanın günlerini aynı tutar: pazartesi pazartesiyle karşılaştırılır.")
    st.caption(f"{int(w.open_days)} açık gün. Başka hafta için çubuğa veya satıra tıklayın.")
    borrowed, closed = d[d.borrowed_from.notna()], d[d.is_closed & (d.last_year > 0)]
    rows = [("Geçen yılın eş günleri", ui.gbp(w.last_year))]
    rows += [(f"Bu yıl kapalı: {ui.day(x.date, False)}", ui.gbp(-x.last_year)) for x in closed.itertuples()]
    rows += [(f"Komşu haftadan: {ui.day(x.date, False)}", "+" + ui.gbp(x.base)) for x in borrowed.itertuples()]
    if len(rows) > 1:
        rows.append(("Hesaba giren", ui.gbp(w.base)))
    ui.facts([*rows, ("Yıllık değişim oranı", "x " + f"{s['ratio']:.3f}".replace(".", ",")), ("Tahmin", ui.gbp(w.main))])
    for x in borrowed.itertuples():
        near = [ui.day(d) for d in x.borrowed_from.split()]
        source = f"iki komşu haftanın aynı günlerinin ({near[0]} ve {near[1]}) ortalaması alındı" if len(near) == 2 else f"komşu iki haftanın aynı günlerine bakıldı; yalnızca {near[0]} açıktı, onun cirosu alındı"
        ui.html(f'<p class="lead">{ui.day(x.date, False)} gününün geçen yılki eşi ({ui.day(x.date - 364 * pn.DAY)}) kapalıydı. Bu yüzden {source}. ' + (f'23 Aralık tahmini yüksek olabilir: ciro o gün önceki iki yılda {ui.big(s["dec23_past"][0])} ve {ui.big(s["dec23_past"][1])} oldu.</p>' if x.date == pd.Timestamp("2011-12-23") else "</p>"))
    if len(closed):
        ui.html(f'<p class="lead">{" ve ".join(ui.day(x, False) for x in closed.date)} bu yıl kapalı sayılıyor, geçen yılki eşi açıktı. Bu yüzden o günün {ui.big(closed.last_year.sum())} cirosu hesaptan çıkarıldı.</p>')
    if show_alt:
        ui.html(f'<p class="lead"><b>Alternatif senaryo: {ui.gbp(w.alt)}.</b> Bu hesap geçen yılı çarpmaz; yılın dönemlerini takvimden bilen ayrı bir hesaptır.</p>')


def future() -> None:
    state.setdefault("week", 1)
    show_alt = state.get("show_alt", False)
    fourth = ("Alternatif senaryo", ui.big(s["alt_forecast"]), spread(s["alt_low"], s["alt_high"]), "orange",
              "İkinci görüş. Geçen yılbaşında ciroyu çok yüksek tahmin ettiği için ana tahmin değil.") if show_alt else \
             ("Geçmiş denemeler", f"{s['trials_within_10']} / {s['trial_periods']}", "%10'dan az saptı", "off", "Aynı hesabı 8 geçmiş dönemde denedik. \"Geçmişte dene\" görünümünde hepsini kendiniz açabilirsiniz.")
    ui.cards("future", [
        ("6 haftalık tahmin", ui.big(s["forecast"]), ui.plus(ui.pct(s["forecast_change"]), s["forecast_change"]) + " geçen yıla göre", "primary",
         f"Tam değer: {ui.gbp(s['forecast'])}. Geçen yılın aynı takvim günleri (9 Aralık 2010 - 19 Ocak 2011): {ui.gbp(s['forecast_last_year'])}."),
        ("Beklenen aralık", spread(s["low"], s["high"]), "10 seferin 8'inde", "off", "Geçmiş 8 denemedeki en uç iki sapmadan gelir. Gerçek sonuç kabaca 10 seferin 8'inde aralığa düşer. Haftalar için ayrı aralık hesaplanmadı."),
        ("Yıllık değişim oranı", ui.plus(ui.pct(s["ratio"] - 1), s["ratio"] - 1), "son 28 gün", "off", "Son 28 günün cirosu, geçen yılın aynı günlerine göre. Tahmin, geçen yılı bu oranla çarpar."),
        fourth])
    left, right = st.columns([1.9, 1])
    with left.container(border=True, height="stretch", key="box_future"):
        with st.container(horizontal=True, vertical_alignment="center", key="head_future"):
            st.markdown("**Beklenen net ciro**", width="stretch", help="Geçen yıl 364 gün önceyle hizalıdır, haftanın günleri aynı kalır. Kapalı günler (cumartesiler, resmi tatiller, 24 Aralık - 3 Ocak) sıfırdır.")
            st.toggle("Alternatif senaryo", key="show_alt")
            grain = st.segmented_control("Ayrıntı düzeyi", ["Haftalık", "Günlük"], default="Haftalık", key="grain", label_visibility="collapsed", required=True)
        st.caption("Ciro Noel'e doğru düşüyor, ocakta kasım temposuna dönmüyor.")
        (daily_chart if grain == "Günlük" else weekly_chart)(show_alt)
    with right.container(border=True, height="stretch", key="box_story"):
        week_story(show_alt)
    left, right = st.columns([1.9, 1])
    with left.container(border=True, height="stretch", key="box_table"):
        ui.row_head(["Hafta", "Tahmin", "Alternatif" if show_alt else "Geçen yılın eş günleri"])
        other = weeks.alt if show_alt else weeks.last_year
        for k, w in weeks.iterrows():
            ui.row(f"week_{k}", label[k], ui.gbp(w.main), ui.gbp(other[k]) if other[k] else "kapalı", w.main / weeks.main.max(), ui.GREEN, pick_week, (k,))
        ui.html(f'<div class="r p sum"><span class="n"><b>Toplam</b></span><span>{ui.gbp(weeks.main.sum())}</span><span>{ui.gbp(other.sum()) if show_alt else ""}</span></div>')
    with right.container(border=True, height="stretch", key="box_limits"):
        st.markdown("**Nerede dikkatli olmalı?**")
        ui.html(f"""<p class="lead"><b>Tek güne güvenmeyin.</b> Günlük tahmin ortalama {ui.pct(s['daily_error'], 0)} şaşıyor; plan için toplamı kullanın.</p>
<p class="lead"><b>Kampanya, fiyat ve stok değişikliğini bilmez.</b> Etkisini Senaryo görünümünde deneyin.</p>
<p class="lead"><b>Eş gün, 364 gün öncesidir:</b> pazartesi pazartesiyle eşlenir. Üstteki +{ui.pct(s['forecast_change'])} ise takvim günlerine göredir.</p>""")


# --- B) geçmişte dene -----------------------------------------------------------------------
def hide() -> None:
    state.trial_open = None


def reveal(k: int) -> None:
    """Dönemi açar; kullanıcının tahmini yalnızca ilk açılışta kaydedilir (gerçeği gördükten sonraki tahmin sayılmaz)."""
    guess = state.get(f"guess_{k}")
    state.trial_open = k
    state.trial_log = {**state.trial_log, k: state.trial_log.get(k, {"guess": guess * 1000 if guess else None})}


def clear_log() -> None:
    state.trial_log, state.trial_open = {}, None


def past() -> None:
    state.setdefault("trial_open", None)
    state.setdefault("trial_log", {})
    trials = ui.table("trials").set_index("trial")
    title = {k: f"{ui.day(t.start)} - {ui.day(t.end)}" for k, t in trials.iterrows()}
    with st.sidebar:
        k = st.selectbox("Hangi dönemin başına dönelim?", list(trials.index), format_func=title.get, key="trial", on_change=hide,
                         help="Denediğimiz 8 dönemin hepsi burada, en kötü sonuç verenler de.")
    with st.container(key="pick_trial"):
        st.markdown(f"**{title[k]}:** {ui.day(trials.start[k] - pn.DAY)} akşamındasınız. Hesap yalnızca o güne kadarki satışları biliyor. Dönem soldaki alandan değişir.")
    t, opened, log = trials.loc[k], state.trial_open == k, state.trial_log
    r = pn.verdict(t.forecast, t.low, t.high, t.actual, log[k]["guess"]) if opened else None

    ui.cards("past", [
        ("O günkü tahmin", ui.big(t.forecast), f"oran x {t.ratio:.2f}".replace(".", ","), "off",
         "Geçen yılın aynı günleri x son 28 günün yıllık değişim oranı. " + (f"Bu dönemde veri yeni başladığı için oran yalnızca {t.ratio_days} günden geliyor." if t.ratio_days < 28 else "")),
        ("Beklenen aralık", spread(t.low, t.high), "10 seferin 8'inde", "off",
         "Aralık, bu dönem dışındaki 7 denemenin sapmalarından geliyor. Yöntemi de bu 8 dönemle seçtik, bu yüzden sonuçlar biraz iyimser olabilir."),
        ("Gerçekleşen", ui.big(t.actual) if opened else HIDDEN, ("aralığın içinde" if r["inside"] else "aralığın dışında") if opened else "henüz açılmadı", ("primary" if r["inside"] else "orange") if opened else "off", None),
        ("Sapma", ui.plus(ui.pct(r["error"]), r["error"]) if opened else HIDDEN, ("fazla tahmin etti" if r["error"] > 0 else "eksik tahmin etti") if opened else "henüz açılmadı", "off", "Tahmin / gerçekleşen - 1. Artı: fazla tahmin, eksi: eksik tahmin."),
    ])

    left, right = st.columns([1.9, 1])
    with left.container(border=True, height="stretch", key="box_past"):
        w = ui.table("trial_weeks").query("trial == @k").set_index("week")
        known, ahead = w[w.index < 1], w[w.index >= 1]
        st.markdown("**Haftalık net ciro**", help="Dönem başlangıcından sayılan 7 günlük haftalar. Geçen yıl 364 gün öncesidir; veri Aralık 2009'da başladığı için bazı haftalarda yoktur.")
        st.caption("Önceki 8 hafta ve tahmin edilen 6 hafta" + (", gerçekleşenle birlikte." if opened else "."))
        fig = go.Figure()
        name = lambda x: [f"{d.day} {ui.MONTHS[d.month - 1]}" for d in x.start]  # noqa: E731
        fig.add_scatter(x=name(w), y=w.last_year, name="Geçen yıl", mode="lines+markers", line=dict(color=ui.GRAY, width=1.8), text=["" if pd.isna(v) else ui.gbp(v) for v in w.last_year],
                        hovertemplate="%{x} haftası<br>Geçen yıl: %{text}<extra></extra>")
        bars(fig, name(known), known.actual, "Bilinen ciro", ui.INK, group="a")
        bars(fig, name(ahead), ahead.forecast, "Tahmin", ui.GREEN, group="a")
        shown = [w.last_year, known.actual, ahead.forecast]
        if opened:
            bars(fig, name(ahead), ahead.actual, "Gerçekleşen", ui.ORANGE, group="b")
            shown.append(ahead.actual)
        fig.update_layout(barmode="group", bargap=.25)
        fig.update_xaxes(categoryorder="array", categoryarray=name(w), tickangle=0, tickvals=name(w)[2::3])
        ui.auto_money_axis(fig, pd.concat(shown))
        ui.chart(fig, "past_weeks", 285)
    with right.container(border=True, height="stretch", key="box_guess"):
        if opened:
            st.markdown("**Sonuç**")
            st.caption("Dönemi değiştirince sonuç yeniden gizlenir.")
            rows = [("Gerçekleşen", ui.gbp(t.actual)), ("Tahmin", ui.gbp(t.forecast)), ("Tahminin sapması", ui.plus(ui.pct(r["error"]), r["error"]))]
            if r["closer"]:
                rows += [("Sizin tahmininiz", ui.gbp(log[k]["guess"])), ("Sizin sapmanız", ui.plus(ui.pct(r["guess_error"]), r["guess_error"])),
                         ("Daha yakın olan", {"guess": "Siz", "forecast": "Hesap", "tie": "Eşit"}[r["closer"]])]
            ui.facts(rows)
            ui.html(f'<p class="lead">{"Gerçek, beklenen aralığın içinde kaldı." if r["inside"] else "<b>Gerçek, beklenen aralığın dışına çıktı.</b> Böyle dönemler de oluyor."}</p>')
        else:
            st.markdown("**Siz ne derdiniz?**")
            if k in log:
                given = log[k]["guess"]
                st.markdown("Bu dönemi daha önce açtınız. " + (f"İlk tahmininiz geçerli: {ui.gbp(given)}." if given else "Gerçeği gördüğünüz için yeni tahmin sayılmaz."))
            else:
                st.number_input("6 haftalık ciro, bin sterlin (isteğe bağlı)", min_value=1, max_value=9999, value=None, step=10, placeholder="Örnek: 900", key=f"guess_{k}")
            st.button("Gerçeği göster", type="primary", on_click=reveal, args=(k,), key="reveal", width="stretch")

    with st.container(border=True, key="box_log"):
        with st.container(horizontal=True, vertical_alignment="center", key="head_log"):
            st.markdown("**Karne**", width="stretch", help="Yalnızca açtığınız dönemler. Aralık her dönemde diğer 7 denemeden kurulduğu için, en uçtaki iki dönem kendi aralığının dışında kalır.")
            if log:
                st.button("Karneyi sil", on_click=clear_log, key="clear_log")
        if not log:
            st.caption("Gerçeğini açtığınız dönemler burada birikir.")
            return
        rows, wins, scored = [], 0, 0
        for j, entry in log.items():
            if j == k and not opened:
                rows.append([title[j], HIDDEN, HIDDEN])
                continue
            x = pn.verdict(*trials.loc[j, ["forecast", "low", "high", "actual"]], entry["guess"])
            wins, scored = wins + (x["closer"] == "guess"), scored + (x["closer"] is not None)
            rows.append([title[j], ui.plus(ui.pct(x["error"]), x["error"]) + (" içinde" if x["inside"] else " dışında"), ui.plus(ui.pct(x["guess_error"]), x["guess_error"]) if x["closer"] else "-"])
        st.caption(f"{len(log)} / {len(trials)} dönem açıldı." + (f" Tahmin yazdığınız {scored} dönemin {wins} tanesinde siz daha yakındınız." if scored else ""))
        ui.plain_rows(["Dönem", "Hesap, aralık", "Siz"], rows)


# --- C) senaryo ---------------------------------------------------------------------------------
START = {"sc_change": 0, "sc_campaign": 0, "sc_weeks": [1, 2], "sc_target": None}


def reset_scenario() -> None:
    for key, value in START.items():
        state[key] = list(value) if isinstance(value, list) else value


def whatif() -> None:
    for key, value in START.items():
        state.setdefault(key, list(value) if isinstance(value, list) else value)
    ui.html('<span class="tag">Varsayım, model tahmini değil</span>')
    new = pn.scenario(weeks.main, state.sc_change / 100, state.sc_campaign / 100, tuple(state.sc_weeks))
    total, target = new.sum(), state.sc_target * 1000 if state.sc_target else None
    diff = total - weeks.main.sum()
    if target is None:
        goal = ("Hedefe kalan", "-", "hedef yazılmadı", "off", None)
    else:
        left_over = target - total
        goal = ("Hedefe kalan" if left_over > 0 else "Hedefin üstünde", ui.big(abs(left_over)), f"hedef {ui.big(target)}", "orange" if left_over > 0 else "primary", f"Tam değer: {ui.gbp(abs(left_over))}.")
    ui.cards("whatif", [
        ("Senaryo toplamı", ui.big(total), "6 hafta", "off", f"Tam değer: {ui.gbp(total)}. Senaryo için aralık hesaplanmaz."),
        ("Tahmine göre fark", ui.plus(ui.big(diff), diff), ui.plus(ui.pct(diff / weeks.main.sum()), diff), "off" if round(diff) == 0 else "primary" if diff > 0 else "orange", f"Ana tahmin: {ui.gbp(weeks.main.sum())}."),
        goal])
    left, right = st.columns([1, 1.9])
    with left.container(border=True, height="stretch", key="box_controls"):
        st.markdown("**Varsayımlarınız**", help="Önce genel değişim bütün haftalara, sonra kampanya etkisi seçilen haftalara uygulanır. İkisi çarpılır: %10 ve %20 birlikte %32 eder.")
        st.slider("Genel ciro değişimi", -50, 50, format="%%%d", key="sc_change")
        st.slider("Kampanya etkisi", 0, 100, format="%%%d", key="sc_campaign", help="Kampanya haftalarında ciro ne kadar artsın? Bu veride kampanya bilgisi yok, oran sizin varsayımınızdır.")
        st.pills("Kampanya haftaları", list(weeks.index), selection_mode="multi", format_func=label.get, key="sc_weeks")
        st.number_input("Hedef ciro (bin sterlin, isteğe bağlı)", min_value=1, max_value=99_999, step=10, placeholder="Örnek: 1000", key="sc_target")
        st.button("Sıfırla", on_click=reset_scenario, key="sc_reset", width="stretch")
    with right.container(border=True, height="stretch", key="box_whatif"):
        st.markdown("**Haftalık net ciro**")
        st.caption("Kampanya etkisi var, ama hafta seçilmedi." if state.sc_campaign and not state.sc_weeks else "Senaryo, ana tahminin üstüne sizin varsayımlarınızı uygular.")
        fig, x = go.Figure(), [label[k] for k in weeks.index]
        bars(fig, x, weeks.main, "Ana tahmin", ui.tint(ui.GREEN, .45))
        bars(fig, x, new, "Senaryo", ui.ORANGE)
        fig.update_layout(barmode="group", bargap=.32, bargroupgap=.06)
        ui.auto_money_axis(fig, pd.concat([weeks.main, new]))
        ui.chart(fig, "whatif", 380)


{FUTURE: future, PAST: past, WHATIF: whatif}[view]()
st.sidebar.caption("Tahmin yalnızca toplam ciro için var; ülke seçimi yok.")
ui.footer()
