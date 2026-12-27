"""Panelin ortak parçaları: veri okuma, Türkçe biçim, renkler, tablo ve grafik ayarları.

Yalnızca app/data/ içindeki özet dosyalarını okur. Renkler .streamlit/config.toml dosyasından gelir.
"""
import json
import sys
import tomllib
from html import escape
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

APP = Path(__file__).resolve().parent
DATA = APP / "data"
sys.path.insert(0, str(APP.parent))
from src import panel as pn  # noqa: E402

THEME = tomllib.loads((APP.parent / ".streamlit" / "config.toml").read_text(encoding="utf-8"))["theme"]
GREEN, ORANGE, GRAY, INK, SOFT = (THEME[k] for k in ("primaryColor", "orangeColor", "grayColor", "textColor", "secondaryBackgroundColor"))
MONTHS = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]
LONG = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]

ASSUMED = {"extra": 5.0, "margin": 40.0, "discount": 10.0, "contact": 1.0}  # kampanya hesabının örnek başlangıç değerleri, veriden gelmez
MEANING = {
    "Şampiyonlar": "Yakında almış, sık alıyor, çok harcıyor.", "Sadıklar": "Sık alıyor veya çok harcıyor.", "Gelişenler": "Birkaç siparişi var, daha küçük.",
    "Tek siparişliler": "Yakında, o yıl içinde bir kez almış.", "Riskteki değerliler": "Değerliydi, 66 günden uzun süredir almıyor.", "Uykudakiler": "Küçük alıcı, 66 günden uzun süredir almıyor.",
    "Net cirosu sıfır veya eksi": "İadeleri alışını karşılıyor veya aşıyor.",
}
ADVICE = {  # amaç, kanal, mesaj, ölçü
    "Şampiyonlar": ("Elde tutun", "Kişisel e-posta veya telefon", "Yeni koleksiyonu önce siz görün", "90 günde sipariş veren oran"),
    "Sadıklar": ("Sıklığı artırın", "E-posta", "Aldıklarınızın yanına gidenler", "Müşteri başına sipariş"),
    "Gelişenler": ("Düzenli müşteri yapın", "Otomatik e-posta", "Son siparişinizi yenileyin", "60 günde sonraki sipariş"),
    "Tek siparişliler": ("İkinci siparişi alın", "Sipariş sonrası e-posta", "İkinci siparişe özel teklif", "60 günde ikinci sipariş"),
    "Riskteki değerliler": ("Geri çağırın", "Telefon", "Bir sorun mu oldu?", "Geri gelen ciro"),
    "Uykudakiler": ("Ucuza deneyin", "Toplu e-posta", "Yeni sezon ürünleri", "Yeniden sipariş veren oran"),
    "Net cirosu sıfır veya eksi": ("İade nedenini öğrenin", "Müşteri hizmetleri", "Ne ters gitti?", "Nedeni bilinen iade oranı"),
}

CSS = f"""<style>
.block-container{{max-width:1080px;padding-top:4.5rem;padding-bottom:3rem}}
.kpis{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1.5rem 1.5rem;margin:.5rem 0 1.5rem}}
.kpi .l{{font-size:.9rem;opacity:.75}}.kpi .v{{font-size:2rem;font-weight:650;line-height:1.25;font-variant-numeric:tabular-nums}}
.kpi .s{{font-size:.9rem;line-height:1.4}}.kpis.n3{{grid-template-columns:1fr 1fr 1.7fr}}@media(max-width:900px){{.kpis,.kpis.n3{{grid-template-columns:1fr 1fr}}}}@media(max-width:560px){{.kpis,.kpis.n3{{grid-template-columns:1fr;gap:1rem}}}}
.kpi .v{{white-space:nowrap}}.kpi.warn .v{{color:{ORANGE}}}.kpi.main .v{{color:{GREEN}}}
.wrap{{overflow-x:auto;margin:.25rem 0 1rem}}
.wrap table{{border-collapse:collapse;width:100%;font-size:.92rem}}
.wrap th,.wrap td{{border:0}}.wrap th{{text-align:right;font-weight:600;padding:.45rem .5rem;border-bottom:2px solid {GRAY};vertical-align:bottom}}
.wrap td{{text-align:right;padding:.4rem .5rem;border-bottom:1px solid #e6e9e6;font-variant-numeric:tabular-nums;white-space:nowrap}}
.wrap th:first-child,.wrap td:first-child{{text-align:left;white-space:normal;min-width:7rem;position:sticky;left:0;background:{THEME["backgroundColor"]}}}
.wrap.tight table{{font-size:.84rem}}.wrap.tight th,.wrap.tight td{{padding:.4rem .3rem}}
.swipe{{display:none;font-size:.85rem;opacity:.75;margin:0}}@media(max-width:560px){{.swipe{{display:block}}}}
.wrap.text th,.wrap.text td{{text-align:left;white-space:normal;vertical-align:top}}.wrap.text td{{min-width:7.5rem}}
.wrap tr.total td{{font-weight:650}}
.note{{background:{SOFT};border-radius:.5rem;padding:1rem 1.2rem;margin:.5rem 0 1.25rem}}.note p:last-child,.note ul{{margin-bottom:0}}
.note.warn{{border-left:4px solid {ORANGE}}}
.todo{{padding-left:1.3rem}}.todo li{{margin-bottom:.8rem}}
.top{{display:flex;flex-wrap:wrap;gap:.2rem 1.2rem;align-items:baseline;justify-content:space-between}}.top h1{{font-size:1.45rem;padding:0;margin:0}}.top>span{{font-size:.88rem;opacity:.8}}
@media(min-width:900px){{.top{{flex-wrap:nowrap}}.top h1{{white-space:nowrap}}.top>span{{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}}}}
[data-testid=stMain]{{overflow-y:scroll;scrollbar-gutter:stable}}
.foot{{font-size:.85rem;opacity:.75;margin-top:2.5rem}}
</style>"""

# Genel Bakış: dar aralıklar, tıklanabilir satırlar. Satırdaki düğme görünmez, bütün satırı kaplar; klavyeyle de seçilir.
WIDE = f"""<style>
.block-container{{max-width:1500px;padding:3.6rem 1.5rem 1.5rem}}
.stMain [data-testid=stVerticalBlock]{{gap:.65rem}}
[class*=st-key-box_]{{padding:.7rem .9rem!important}}[class*=st-key-box_] [data-testid=stVerticalBlock],[class*=st-key-box_]{{gap:.15rem!important}}
[class*=st-key-box_] p{{margin-bottom:0}}[class*=st-key-box_] [data-testid=stMarkdownContainer],.st-key-crumb [data-testid=stMarkdownContainer]{{margin-bottom:0!important}}
.stMain .top h1{{font-size:1.45rem!important;padding:0!important}}.stMain [data-testid=stMarkdownContainer]:has(.top){{margin-bottom:0}}
.st-key-cards [data-testid=stMetric]{{padding:.1rem}}.st-key-cards [data-testid=stMetric]>div{{padding-top:.5rem;padding-bottom:0}}.st-key-cards [data-testid=stMetricChart]{{height:2.6rem;overflow:hidden;margin-top:.1rem}}.st-key-cards [data-testid=stMetricValue]{{font-size:1.7rem;line-height:1.25}}
[class*=st-key-row_]{{position:relative;gap:0!important;border-radius:.35rem}}[class*=st-key-row_]:hover{{background:{SOFT}}}
[class*=st-key-row_] [data-testid=stElementContainer]:has(button){{position:absolute;inset:0;width:100%!important;height:100%}}
[class*=st-key-row_] .stButton,[class*=st-key-row_] .stButton>div,[class*=st-key-row_] button{{width:100%;height:100%;min-height:0;padding:0;border:0;background:transparent!important}}
[class*=st-key-row_] button p{{color:transparent;font-size:1px}}[class*=st-key-row_] button:focus-visible{{outline:2px solid {GREEN}}}
.r{{display:grid;grid-template-columns:minmax(0,1fr) 5.6rem 8.6rem;gap:.6rem;align-items:center;font-size:.9rem;padding:.1rem .3rem;border-bottom:1px solid #eef1ee;font-variant-numeric:tabular-nums}}
.r.h{{font-size:.8rem;opacity:.75;border-bottom:1px solid {GRAY}}}.r>*:not(:first-child){{text-align:right;white-space:nowrap}}.r i{{font-style:normal;opacity:.7;font-size:.82em}}
.r .n{{position:relative;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding:.12rem .35rem}}.r .n s{{position:absolute;inset:0 auto 0 0;border-radius:.2rem;text-decoration:none}}.r .n b{{position:relative;font-weight:400}}
.t{{padding:.55rem .4rem .5rem;border-bottom:1px solid #eef1ee;line-height:1.35;font-size:.92rem}}.t b{{display:block}}.t b::after{{content:" ›";color:{GREEN}}}
.f{{display:grid;grid-template-columns:1fr auto;gap:.42rem .8rem;font-size:.94rem;font-variant-numeric:tabular-nums;margin-top:.6rem}}.f b{{text-align:right}}
[class*=st-key-row_]:has(.strip){{margin-bottom:.55rem}}.strip{{display:flex;flex-wrap:wrap;gap:.1rem .8rem;align-items:baseline;background:{SOFT};border-left:3px solid {GREEN};border-radius:.35rem;padding:.35rem .8rem;font-size:.95rem}}.strip b::after{{content:" ›";color:{GREEN}}}.strip span{{font-size:.85rem;opacity:.8}}
.r.h>*:not(:first-child){{white-space:normal;line-height:1.2}}.r.p{{padding:.22rem .3rem}}.r.sum *{{font-weight:650}}
.nb{{white-space:nowrap}}.st-key-ask_examples [data-testid=stHorizontalBlock]{{gap:.6rem}}.answer{{font-size:1.08rem;line-height:1.6;margin:.2rem 0 .5rem}}.plainlist{{font-size:.92rem;line-height:1.5}}.plainlist p{{margin:0 0 .3rem}}.meta{{font-size:.86rem;opacity:.8;margin:0 0 .25rem}}.inputs-title{{margin-top:.5rem}}.inputs{{display:grid;grid-template-columns:repeat(auto-fill,minmax(15.5rem,1fr));gap:.15rem 1rem;font-size:.88rem;line-height:1.5;margin:0 0 .5rem}}.inputs i{{font-style:normal;font-size:.8rem;opacity:.8}}.inputs i.assumed{{color:{ORANGE};font-weight:600;opacity:1}}
.warnline{{border-left:3px solid {ORANGE};background:{SOFT};border-radius:.35rem;padding:.35rem .8rem;font-size:.92rem}}
.terms p{{margin:0 0 .55rem;font-size:.92rem;line-height:1.45}}.terms p:last-child{{margin:0}}
.tag{{display:inline-block;border:1px solid {ORANGE};color:{ORANGE};border-radius:1rem;padding:.12rem .8rem;font-size:.88rem;font-weight:600}}
.lead{{font-size:.95rem;line-height:1.5;margin:.3rem 0 .1rem}}
[class*=st-key-fcards] [data-testid=stMetric]{{padding:.1rem}}[class*=st-key-fcards] [data-testid=stMetric]>div{{padding:.5rem .8rem}}[class*=st-key-fcards] [data-testid=stMetricValue]{{font-size:1.3rem;line-height:1.35}}[class*=st-key-fcards] [data-testid=stMetricValue] *{{white-space:normal;overflow:visible}}
[class*=st-key-box_] [data-testid=stCaptionContainer]{{margin-bottom:.35rem!important}}.st-key-box_guess,.st-key-box_guess [data-testid=stVerticalBlock],.st-key-box_controls,.st-key-box_controls [data-testid=stVerticalBlock]{{gap:.6rem!important}}
[class*=st-key-pair_] [data-testid=stVerticalBlock]{{gap:.5rem!important}}.bad{{color:{ORANGE};font-weight:650}}
.st-key-crumb h3{{font-size:1.3rem;padding:0}}
.gap{{margin:.35rem 0}}.st-key-box_segment .r{{grid-template-columns:minmax(0,1fr) 4rem 4rem}}.st-key-box_segment .r.p{{padding:.1rem .3rem}}
@media(min-width:641px){{.st-key-phone_only{{display:none}}}}@media(max-width:640px){{.st-key-customer_view button,.st-key-method_main button{{padding:.3rem .45rem}}.st-key-customer_view button p,.st-key-method_main button p{{font-size:.74rem}}.tag{{font-size:.78rem;padding:.12rem .6rem}}[class*=st-key-pair_] [data-testid=stHorizontalBlock]{{gap:.6rem}}[class*=st-key-pair_] [data-testid=stColumn]{{flex:1 1 calc(50% - .3rem)!important;min-width:0!important;width:auto!important}}[class*=st-key-fcards] [data-testid=stHorizontalBlock]{{gap:.6rem}}[class*=st-key-fcards] [data-testid=stColumn]{{flex:1 1 calc(50% - .3rem)!important;min-width:0!important;width:auto!important}}[class*=st-key-fcards] [data-testid=stMetricValue]{{font-size:1.02rem}}
.block-container{{padding:3.6rem .8rem 1.5rem}}.r{{grid-template-columns:minmax(0,1fr) 4.7rem 6.8rem;gap:.35rem;padding:.42rem .1rem;font-size:.86rem}}.r .n{{white-space:normal}}
[class*=st-key-head_]{{flex-wrap:wrap}}
.st-key-cards [data-testid=stHorizontalBlock]{{gap:.6rem}}.st-key-cards [data-testid=stColumn]{{flex:1 1 calc(50% - .3rem)!important;min-width:0!important;width:auto!important}}.st-key-cards [data-testid=stMetricValue]{{font-size:1.35rem}}.st-key-cards [data-testid=stMetric] :has(>[data-testid=stMetricDelta]){{flex-wrap:wrap;row-gap:0}}.st-key-cards [data-testid=stMetric] [data-testid=stMetricDelta]~*{{overflow:visible}}}}
</style>"""


# --- veri ----------------------------------------------------------------------
@st.cache_data
def table(name: str) -> pd.DataFrame:
    dates = {"forecast": ["date"], "forecast_weeks": ["start", "end"], "trials": ["start", "end"], "trial_weeks": ["start"]}.get(name)
    return pd.read_csv(DATA / f"{name}.csv", parse_dates=dates)


def by_country(name: str, land: str | None) -> pd.DataFrame:
    """Müşteri tablosu: bütün ülkeler veya seçilen ülkenin satırları (tables: segments, transitions, natural_return, totals)."""
    x = table(f"country_{name}" if land else name)
    return x[x.country == land] if land else x


@st.cache_data
def summary() -> dict:
    return json.loads((DATA / "summary.json").read_text(encoding="utf-8"))


@st.cache_data
def sales(name: str) -> pd.DataFrame:
    return pn.restore(pd.read_parquet(DATA / f"week_{name}.parquet"))


@st.cache_data
def product_names() -> dict:
    return pd.read_csv(DATA / "product_names.csv", dtype=str).set_index("product")["name"].to_dict()


@st.cache_data
def first_sales() -> pd.Series:
    return pd.read_csv(DATA / "product_names.csv", dtype={"product": str}, parse_dates=["first_sale"]).set_index("product").first_sale


# --- Türkçe biçim ----------------------------------------------------------------
def num(x) -> str:
    return f"{round(x):,}".replace(",", ".")


def gbp(x) -> str:
    return f"{'-' if round(x) < 0 else ''}£{num(abs(x))}"


def pct(x, digits: int = 1) -> str:
    text = f"{abs(100 * x):.{digits}f}".replace(".", ",")
    return ("-" if x < 0 and text.strip("0,") else "") + "%" + text


def big(x) -> str:
    """Yuvarlak tutar: £9,34 milyon, £72,9 bin, £5.390."""
    if abs(x) >= 999_500:
        text = f"{abs(x) / 1e6:.2f}".removesuffix("0") + " milyon"
    elif abs(x) >= 10_000:
        text = f"{abs(x) / 1e3:.1f} bin" if abs(x) < 99_950 else f"{abs(x) / 1e3:.0f} bin"
    else:
        return gbp(x)
    return ("-" if x < 0 else "") + "£" + text.replace(".", ",")


def plus(text: str, x: float) -> str:
    """Artışların önüne + koyar."""
    return "+" + text if x > 0 and text.strip("£%0,") else text


def day(d, year: bool = True) -> str:
    d = pd.Timestamp(d)
    return f"{d.day} {LONG[d.month - 1]}" + (f" {d.year}" if year else "")


def span(a, b) -> str:
    a, b = pd.Timestamp(a), pd.Timestamp(b)
    return f"{a.day}-{b.day} {MONTHS[a.month - 1]}" if a.month == b.month else f"{a.day} {MONTHS[a.month - 1]} - {b.day} {MONTHS[b.month - 1]}"


def tint(color: str, share: float) -> str:
    """Rengin beyazla karıştırılmış açık tonu."""
    return "#" + "".join(f"{round(255 - (255 - int(color[i:i + 2], 16)) * share):02x}" for i in (1, 3, 5))


def hold(*keys: str) -> None:
    """O an ekranda olmayan alanların değerini oturumda tutar."""
    for k in keys:
        if k in st.session_state:
            st.session_state[k] = st.session_state[k]


def hold_campaign() -> None:
    """Müşteriler sayfasında girilenler, görünüm veya sayfa değişince kaybolmaz."""
    hold("segment", *[k for k in st.session_state if str(k).startswith("wb_")])


# --- sayfa parçaları ---------------------------------------------------------------
def html(text: str) -> None:
    st.markdown(text.replace("\n", ""), unsafe_allow_html=True)


def style() -> None:
    html(CSS + WIDE)


def overview_header(lead: str) -> None:
    html(f'<div class="top"><h1>Retail Growth Dashboard</h1><span>{escape(lead)}. Veri {day(summary()["data_end"])} tarihinde bitiyor, tutarlar sterlin.</span></div>')


def cards(key: str, items: list[tuple]) -> None:
    """(başlık, değer, alt yazı, renk, ipucu)"""
    with st.container(key="fcards_" + key):
        for column, (title, value, note, color, tip) in zip(st.columns(len(items)), items):
            column.metric(title, value, note, delta_color=color, delta_arrow="off", border=True, help=tip, height="stretch")


def row_head(cells: list[str]) -> None:
    html('<div class="r h">' + "".join(f"<span>{escape(c)}</span>" for c in cells) + "</div>")


def row(key: str, name: str, value: str, gap: str, share: float, color: str, action, args: tuple) -> None:
    """Tıklanabilir sıralama satırı: ad (arkasında oran çubuğu), ciro, fark. gap hazır HTML'dir."""
    with st.container(key="row_" + key.replace(" ", "_")):
        html(f'<div class="r"><span class="n"><s style="width:{max(1.0, 100 * share):.1f}%;background:{tint(color, .2)}"></s><b>{escape(name)}</b></span><span>{escape(value)}</span><span>{gap}</span></div>')
        st.button(f"{name} ayrıntısı", key="open_" + key, on_click=action, args=args)


def todo_row(key: str, name: str, text: str, action, args: tuple) -> None:
    with st.container(key="row_" + key):
        html(f'<div class="t"><b>{escape(name)}</b>{escape(text)}</div>')
        st.button(f"{name} ayrıntısı", key="open_" + key, on_click=action, args=args)


def link_row(key: str, title: str, text: str) -> bool:
    """Tek satırlık şerit; tıklanınca True döner."""
    with st.container(key="row_" + key):
        html(f'<div class="strip"><b>{escape(title)}</b><span>{escape(text)}</span></div>')
        return st.button(title, key="open_" + key)


def plain_rows(head: list[str], rows: list[list[str]], total: bool = False) -> None:
    """Tıklanmayan üç sütunlu satırlar."""
    row_head(head)
    html("".join(f'<div class="r p{" sum" if total and i == len(rows) - 1 else ""}"><span class="n"><b>{escape(a)}</b></span><span>{escape(b)}</span><span>{escape(c)}</span></div>' for i, (a, b, c) in enumerate(rows)))


def facts(rows: list[tuple]) -> None:
    html('<div class="f">' + "".join(f"<span>{escape(a)}</span><b>{escape(b)}</b>" for a, b in rows) + "</div>")


def auto_money_axis(fig: go.Figure, values: pd.Series) -> None:
    """Tutar ekseni: 3-5 yuvarlak çizgi, Türkçe etiket; eksi hafta varsa sıfırın altına iner."""
    top, low = max(values.max(), 1), min(values.min(), 0)
    step = next(k * 10**e for e in range(9) for k in (1, 2, 5) if (top - low) / (k * 10**e) <= 4)
    ticks = [step * i for i in range(int(low // step), int(top // step) + 2)]
    fig.update_yaxes(tickvals=ticks, ticktext=["0" if not v else f"{'-' * (v < 0)}£{num(abs(v) / 1000)} bin" if step >= 1000 else gbp(v) for v in ticks], range=[low * 1.1, max(top * 1.05, 1)])


def footer() -> None:
    html('<p class="foot">Hazırlayan: Oğuz Akıllı, <a href="https://oguzakilli.com">oguzakilli.com</a><br>Kaynak: Chen, D. Online Retail II, UCI Machine Learning Repository. '
         '<a href="https://archive.ics.uci.edu/dataset/502/online+retail+ii">Veri sayfası</a>, lisans CC BY 4.0. Veri temizlenip özetlendi.</p>')


def section(title: str, lead: str = "") -> None:
    st.subheader(title, anchor=False)
    if lead:
        st.markdown(lead)


def grid(head: list[str], rows: list[list], text: bool = False, total: bool = False, tight: bool = False) -> None:
    """Hazır biçimlenmiş metinlerle tablo; dar ekranda yana kayar."""
    body = "".join(f'<tr{" class=total" if total and i == len(rows) - 1 else ""}>' + "".join(f"<td>{escape(str(c))}</td>" for c in r) + "</tr>" for i, r in enumerate(rows))
    hint = '<p class="swipe">Tablo yana kayar.</p>' if len(head) > 4 else ""
    html(f'{hint}<div class="wrap{" text" if text else ""}{" tight" if tight else ""}"><table><thead><tr>' + "".join(f"<th>{escape(h)}</th>" for h in head) + f"</tr></thead><tbody>{body}</tbody></table></div>")


def chart(fig: go.Figure, key: str, height: int = 340, legend: bool = True, on_select="ignore") -> None:
    fig.update_layout(
        height=height, margin=dict(l=4, r=8, t=34 if legend else 8, b=4), separators=",.", showlegend=legend, dragmode=False, hovermode="closest",
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", font=dict(size=13, color=INK)), font=dict(size=13, color=INK, family="Source Sans, Source Sans Pro, sans-serif"),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)", hoverlabel=dict(font_size=13))
    fig.update_xaxes(showgrid=False, zeroline=False, automargin=True, tickfont=dict(color=INK), fixedrange=True)
    fig.update_yaxes(gridcolor="#e6e9e6", zeroline=False, automargin=True, tickfont=dict(color=INK), fixedrange=True)
    st.plotly_chart(fig, width="stretch", key=key, theme=None, on_select=on_select, selection_mode="points", config={"displayModeBar": False, "responsive": True})


def money_axis(fig: go.Figure, top: float, step: float) -> None:
    ticks = [step * i for i in range(int(top // step) + 2)]
    fig.update_yaxes(tickvals=ticks, ticktext=[f"£{num(v / 1000)} bin" if v else "0" for v in ticks], range=[0, ticks[-1]])


def bars(names: list[str], values: list[float], labels: list[str], color, key: str) -> None:
    """Yatay çubuklar; değer çubuğun ucunda yazar, ad çubuğun üstünde durur (telefonda da sığar)."""
    fig = go.Figure(go.Bar(y=list(range(len(names))), x=values, orientation="h", width=.42, marker=dict(color=color, cornerradius=3),
                           text=labels, textposition="outside", cliponaxis=False, hoverinfo="skip"))
    for i, name in enumerate(names):
        fig.add_annotation(x=0, y=i - .42, text=escape(name), showarrow=False, xanchor="left", yanchor="middle", font=dict(size=13, color=INK))
    fig.update_yaxes(visible=False, range=[len(names) - .55, -.75])
    fig.update_xaxes(visible=False, range=[0, max(values) * 1.3])
    chart(fig, key, 46 * len(names) + 20, legend=False)
