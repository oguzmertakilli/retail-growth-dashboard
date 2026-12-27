"""Retail Growth Dashboard. Çalıştırma: .venv/bin/streamlit run app/app.py"""
import streamlit as st

import filters
import ui

st.set_page_config(page_title="Retail Growth Dashboard", layout="wide", initial_sidebar_state="auto")  # auto: telefonda kapalı, masaüstünde açık
page = st.navigation([
    st.Page("views/genel.py", title="Genel Bakış", default=True),
    st.Page("views/tahmin.py", title="Tahmin", url_path="tahmin"),
    st.Page("views/musteriler.py", title="Müşteriler", url_path="musteriler"),
    st.Page("views/sor.py", title="Panele sor", url_path="panele-sor"),
    st.Page("views/yontem.py", title="Yöntem", url_path="yontem"),
], position="top")
ui.style()  # sayfadan önce: geçişte düzen kurallarının kaybolup sayfanın kaymasını önler
st.sidebar.markdown("**Seçimler**")  # her sayfada ilk öğe: kenar alanı hiç boş kalıp kapanmaz
if page.title != "Genel Bakış":
    filters.keep()
ui.hold_campaign()
page.run()
