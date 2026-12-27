import hashlib
import json
import re
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import tools
import ui
from src import ask, gemini, quota

state = st.session_state
READY = json.loads((ui.DATA / "ready_answers.json").read_text(encoding="utf-8"))
NOBREAK = re.compile(r"([+-][£%][\d.,]*\d)")  # eksi işareti sayıdan ayrılıp satır sonunda kalmasın
TROUBLE = {
    "minute": "Yoğunluk var, birkaç saniye sonra tekrar deneyin.",
    "quota": "Yapay zeka kotası şu anda dolu. Hazır sorular çalışmaya devam ediyor.",
    "access": "Yapay zeka bağlantısı kurulamadı (anahtar veya model ayarı). Hazır sorular çalışmaya devam ediyor.",
    "busy": "Yapay zeka servisi şu anda yanıt vermiyor. Biraz sonra yeniden deneyin.",
    "other": "Yapay zeka servisine ulaşılamadı. Biraz sonra yeniden deneyin.",
    "session": "Bu oturumun soru hakkı doldu. Hazır sorular çalışmaya devam ediyor.",
    "daily": "Panelin günlük soru hakkı doldu. Hazır sorular çalışmaya devam ediyor.",
}


SESSION, QUESTIONS = gemini.number("ASK_SESSION_LIMIT", 10), gemini.number("ASK_DAILY_LIMIT", 200)


@st.cache_resource
def memory() -> dict:
    """Aynı gün tekrarlanan sorunun cevabı. Yalnızca bellekte; soru metni değil, geri çevrilemeyen özeti anahtar olur."""
    return {"day": None, "answers": {}}


def answers() -> dict:
    m, day = memory(), quota.day(quota.now())
    if m["day"] != day:
        m.update(day=day, answers={})
    return m["answers"]


def fingerprint(question: str) -> str:
    plain = re.sub(r"[^\w%£]+", " ", question.replace("İ", "i").replace("I", "ı").lower()).strip()
    return hashlib.sha256(plain.encode()).hexdigest()


def ready_answer(question: str, trouble: str | None = None) -> None:
    item = next(x for x in READY if x["question"] == question)
    results = [ask.label(question, tools.run(c["name"], c["args"])) for c in item["calls"]]
    state.ask_last = {"question": question, "answer": ask.Answer(ask.ANSWER, item["answer"], results), "ready": True, "trouble": trouble}


def handle(question: str, follow_up: bool = False) -> None:
    """Canlı cevap; sınır, kota veya bağlantı sorunu varsa hazır cevap (yalnızca hazır sorularda). follow_up: ürün seçimi, oturum hakkından düşmez."""
    question = " ".join(question.split())[:ask.MAX_CHARS]
    if not question:
        return
    trouble, key = None, fingerprint(question)
    if not gemini.ready():
        trouble = "none"
    elif key in answers():
        state.ask_last = {"question": question, "answer": answers()[key], "ready": False, "trouble": None, "again": True}
        return
    elif state.ask_used >= SESSION and not follow_up:
        trouble = "session"
    else:
        trouble = quota.start(**gemini.limits(), questions=QUESTIONS)
    if trouble is None:
        state.ask_used += not follow_up
        try:
            with st.spinner("Hesap çalışıyor"):
                answer = ask.ask(question, gemini.Session(ask.SYSTEM, tools.declarations()), tools.run)
            answers()[key] = answer
            state.ask_last = {"question": question, "answer": answer, "ready": False, "trouble": None}
            return
        except gemini.ProviderError as e:
            trouble = e.kind
    if question in {x["question"] for x in READY}:
        ready_answer(question, trouble)
    else:
        state.ask_last = {"question": question, "answer": None, "ready": False, "trouble": trouble}


def pick(question: str) -> None:
    state.ask_todo = question


def submit() -> None:
    state.ask_todo = state.ask_box


def choose(question: str) -> None:
    """Panel seçenek sorduğunda (ürün, indirim oranı) aynı soru seçimle birlikte yeniden sorulur."""
    state.ask_todo, state.ask_follow = question, True


def clear() -> None:
    state.ask_last = None


# --- cevabın yanındaki görsel ---------------------------------------------------------------
def draw(r: dict, i: int) -> None:
    c = r["chart"]
    st.markdown(f"**{c['title']}**")
    if c["kind"] == "rows":
        ui.facts(c["rows"])
    elif c["kind"] == "bars":
        top = max([*c["values"], 1])
        marked = c.get("mark")
        ui.bars(c["names"], [max(v, top * .004) for v in c["values"]], c["labels"],
                [ui.ORANGE if c["warn"] else ui.GREEN if marked in (None, n) else ui.GRAY for n in c["names"]], f"ask_chart_{i}")
    else:
        fig = go.Figure()
        for y, name, color, width in ((c["before"], c["before_name"], ui.GRAY, 1.8), (c["now"], "Seçilen dönem", ui.GREEN, 2.8)):
            if y.notna().any():
                fig.add_scatter(x=c["x"], y=y, name=name, mode="lines" if len(y) > 14 else "lines+markers", line=dict(color=color, width=width), customdata=[f"{ui.day(d)} haftası" for d in c["x"]],
                                text=["" if pd.isna(v) else ui.gbp(v) for v in y], hovertemplate="%{customdata}<br>" + name + ": %{text}<extra></extra>")
        ticks = c["x"][::max(1, round(len(c["x"]) / 4))]
        fig.update_xaxes(tickvals=ticks, ticktext=[f"{d.day} {ui.MONTHS[d.month - 1]}" + (f" {d.year % 100}" if len(c["x"]) > 60 else "") for d in ticks])
        ui.auto_money_axis(fig, pd.concat([c["now"], c["before"]]))
        ui.chart(fig, f"ask_chart_{i}", 230)


def inputs(r: dict) -> None:
    """Kampanya hesabına giren bütün bilgiler ve kaynakları. Metni model değil, kod yazar."""
    title = "Hesaba giren bilgiler" + (f" ({r['arac']})" if len(state.ask_last["answer"].results) > 1 else "")
    ui.html(f'<p class="meta inputs-title"><b>{escape(title)}</b></p><div class="inputs">' + "".join(
        f"<span><b>{escape(x['ad'][0].replace('i', 'İ').upper() + x['ad'][1:])}:</b> {escape(x['goster'])} <i class={'assumed' if x['kaynak'] == 'varsayım' else 'known'}>{x['kaynak']}</i></span>" for x in r["girdiler"]) + "</div>")


def used_line(results: list) -> None:
    """Kullanılan hesaplar tek satırda; dönem ve ülke ortaksa bir kez yazılır."""
    first = results[0]["ayrinti"]
    shared = all(first.startswith(r["ayrinti"]) or r["ayrinti"].startswith(first) for r in results)
    if len(results) > 1 and shared:
        rows = [("Kullanılan hesaplar", " ve ".join(r["arac"] for r in results)), ("Dönem ve ülke", max((r["ayrinti"] for r in results), key=len))]
    elif len(results) > 1:
        rows = [("Kullanılan hesaplar", "; ".join(r["kullanilan"] for r in results))]
    else:
        rows = [("Kullanılan hesap", results[0]["kullanilan"])]
    ui.html("".join(f'<p class="meta"><b>{a}:</b> {escape(b)}</p>' for a, b in rows))


def show(last: dict) -> None:
    a, trouble = last["answer"], last["trouble"]
    if trouble and trouble != "none":
        ui.html(f'<div class="warnline">{TROUBLE[trouble]}</div>')
    if a is None:
        if trouble == "none":
            ui.html('<div class="warnline">Canlı cevap kapalı. Yukarıdaki hazır sorulardan birini seçin.</div>')
        return
    unique = list({(r["kullanilan"], str(r["sonuc"])): r for r in a.results}.values())
    left, right = st.columns([1.35, 1]) if unique else (st.container(), None)
    with left.container(border=True, height="stretch" if unique else "content", key="box_answer"):
        with st.container(horizontal=True, vertical_alignment="center", key="head_answer"):
            st.markdown("**Cevap**", width="stretch")
            if last["ready"]:
                ui.html('<span class="tag">Hazır cevap</span>')
        shown = NOBREAK.sub(r"<span class=nb>\1</span>", escape(a.text))
        ui.html(f'<p class="meta">{escape(last["question"])}</p><p class="answer">{shown}</p>')
        if last.get("again"):
            st.caption("Aynı soru daha önce cevaplandı; o cevap gösteriliyor.")
        for code, name, again in a.options[:8]:
            st.button(name, key=f"option_{code}", on_click=choose, args=(again,))
        if len(a.options) > 8:
            st.caption(f"{ui.num(len(a.options) - 8)} ürün daha uyuyor. Aradığınız burada yoksa adı biraz daha uzun yazın.")
        if a.kind == ask.PLAIN:
            for r in unique:
                ui.html('<div class="plainlist">' + "".join(f"<p><b>{escape(k)}:</b> {escape(v)}</p>" for k, v in tools.plain(r["sonuc"])) + "</div>")
        for r in unique:
            if r.get("girdiler"):
                inputs(r)
        if unique:
            used_line(unique)
            with st.container(horizontal=True, key="ask_open"):  # masaüstünde yan yana, telefonda alt alta
                for i, r in enumerate(unique):
                    if st.button("Bu hesabı panelde aç" if len(unique) == 1 else f"Panelde aç: {r['arac']}", key=f"ask_open_{i}", icon=":material/arrow_forward:"):
                        for k, v in r["state"].items():
                            state[k] = v
                        st.switch_page(f"views/{r['page']}.py")
    if unique:
        with right.container(border=True, height="stretch", key="box_visual"):
            for i, r in enumerate(unique[:2]):
                draw(r, i)


# --- sayfa ------------------------------------------------------------------------------------
state.setdefault("ask_last", None)
state.setdefault("ask_used", 0)
live = gemini.ready()
ui.overview_header("Sorunuzu yazın, panelin hesapları cevaplasın")
with st.container(border=True, key="box_question"):
    with st.form("ask_form", border=False, clear_on_submit=False):
        a, b = st.columns([5, 1], vertical_alignment="bottom")
        a.text_input("Sorunuz", key="ask_box", max_chars=ask.MAX_CHARS, disabled=not live, placeholder="Örnek: Almanya'da ciro nasıl gitti?" if live else "Canlı cevap kapalı, hazır sorulardan seçin")
        b.form_submit_button("Sor", type="primary", on_click=submit, disabled=not live, width="stretch")
    st.caption("Kişisel bilgi yazmayın, sorular Google'a gönderilir." if live else "Canlı cevap kapalı: yapay zeka anahtarı tanımlı değil. Hazır sorular çalışıyor.",
               help="Soru ve hesap sonucu Gemini'ye gider. Ücretsiz kullanımda Google bunları ürünlerini geliştirmek için kullanabilir. Panel soruları kaydetmez." if live else None)
    st.markdown("**Örnek sorular**")
    with st.container(key="ask_examples"):
        rows = [st.columns(3), st.columns(3)]  # iki satır: telefonda sıra bozulmasın
        for i, x in enumerate(READY):
            rows[i // 3][i % 3].button(x["question"], key=f"example_{i}", on_click=pick, args=(x["question"],), width="stretch")
if todo := state.pop("ask_todo", None):
    handle(todo, state.pop("ask_follow", False))
if state.ask_last:
    show(state.ask_last)
with st.sidebar:
    if live:
        st.markdown(f"Kalan soru: **{max(SESSION - state.ask_used, 0)} / {SESSION}**", help="Bu oturum için. Panelin ayrıca bütün ziyaretçiler için günlük bir sınırı var. Hazır cevaplar sayılmaz.")
    else:
        st.markdown("Canlı cevap: **kapalı**")
    st.button("Cevabı temizle", on_click=clear, disabled=state.ask_last is None, key="ask_clear", width="stretch")
    st.caption("Yapay zeka hangi hesabın çalışacağını seçer ve sonucu cümleye döker. Sayılar panelin hesaplarından gelir; tutmayan cevap gösterilmez.")
ui.footer()
