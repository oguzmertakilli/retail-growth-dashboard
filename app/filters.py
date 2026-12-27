"""Soldaki filtreler ve ayrıntı gezintisi (tıkla, Geri ile dön). Durum st.session_state içinde durur."""
import streamlit as st

import ui
from ui import pn

ALL_COUNTRIES = "Bütün ülkeler"
DEFAULTS = {"preset": pn.YEAR_12M, "country": ALL_COUNTRIES, "compare": pn.LAST_YEAR, "product": None, "trail": []}


def init() -> None:
    for k, v in DEFAULTS.items():
        st.session_state.setdefault(k, list(v) if isinstance(v, list) else v)


def weeks() -> list:
    p = ui.pd.date_range(pn.FULL[0], pn.FULL[1], freq="7D")
    return [d for d in p if d + pn.WEEK - pn.DAY <= pn.FULL[1]]


def span() -> tuple:
    s = st.session_state
    return pn.period(s.preset, s.get("custom", (weeks()[-26], weeks()[-1])))


def country() -> str | None:
    return None if st.session_state.country == ALL_COUNTRIES else st.session_state.country


# --- gezinti ---------------------------------------------------------------------
def open_detail(kind: str, key: str) -> None:
    s = st.session_state
    s.trail = [*s.trail, (s.country, s.product)]
    s[kind] = key


def go_back() -> None:
    s = st.session_state
    s.country, s.product = s.trail.pop() if s.trail else (ALL_COUNTRIES, None)


def country_changed() -> None:
    st.session_state.country = st.session_state.country_box
    st.session_state.trail = []


def reset() -> None:
    for k, v in DEFAULTS.items():
        st.session_state[k] = list(v) if isinstance(v, list) else v


def keep() -> None:
    """Filtreler ekranda değilken seçimleri korur; Streamlit görünmeyen alanların değerini siler."""
    ui.hold("preset", "compare", "custom")


def country_box(help: str | None = None) -> None:
    """Genel Bakış ile Müşteriler'in ortak ülke seçimi."""
    x = ui.sales("country")
    order = x.groupby("country", observed=True).net.sum().sort_values(ascending=False).index
    st.session_state.country_box = st.session_state.country  # seçim iki sayfada iki ayrı kutu; asıl değer "country" içinde durur
    st.selectbox("Ülke", [ALL_COUNTRIES, *order], key="country_box", on_change=country_changed, help=help)


def sidebar() -> None:
    init()
    s = st.session_state
    with st.sidebar:
        st.selectbox("Dönem", pn.PRESETS, key="preset")
        if s.preset == pn.CUSTOM:
            w = weeks()
            st.select_slider("Tarih aralığı", w, value=(w[-26], w[-1]), format_func=lambda d: f"{d.day} {ui.MONTHS[d.month - 1]} {d.year}", key="custom",
                             help="Haftalar pazartesi başlar. İki uçtaki hafta da döneme dahildir.")
        country_box()
        st.radio("Karşılaştırma", [pn.LAST_YEAR, pn.PREVIOUS], key="compare",
                 help="Geçen yıl: 52 hafta öncesi, haftanın günleri aynı kalır. Önceki dönem: hemen önceki eşit süre; mevsim farkı içerir.")
        a, b = span()
        old = pn.comparison(a, b, s.compare)
        st.caption(f"Dönem: {ui.day(a)} - {ui.day(b)}  \nKarşılaştırma: " + (f"{ui.day(old[0])} - {ui.day(old[1])}" if old else "yok, o tarihlerde veri bulunmuyor"))
        st.button("Filtreleri sıfırla", on_click=reset, width="stretch")
