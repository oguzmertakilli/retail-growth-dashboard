import json

import plotly.graph_objects as go
import streamlit as st

import ui

state = st.session_state
s, m, r = ui.summary(), ui.table("models"), ui.table("reconciliation")
CHOICE, CLEAN, LIMITS = VIEWS = ["Tahmini nasıl seçtik?", "Veriyi nasıl temizledik?", "Neyi bilmiyoruz?"]
MAIN, ALT = "c) Geçen yıl x oran", "X2: sezon işaretleri"

# Görünüm masaüstünde kenar alanından, telefonda (kenar alanı kapalı) sayfanın üstünden seçilir; ikisi aynı değeri gösterir.
state.setdefault("method", CHOICE)


def switch(key: str) -> None:
    state.method = state[key]


state.method_side = state.method_main = state.method
st.sidebar.radio("Görünüm", VIEWS, key="method_side", on_change=switch, args=("method_side",))
ui.overview_header("Sayıların nereden geldiği, nasıl temizlendiği ve nerede yanılabileceği")
with st.container(key="phone_only"):
    st.segmented_control("Görünüm", VIEWS, key="method_main", on_change=switch, args=("method_main",), label_visibility="collapsed", required=True)


def paragraphs(items: list[tuple[str, str]]) -> None:
    ui.html('<div class="terms">' + "".join(f"<p><b>{a}</b> {b}</p>" for a, b in items) + "</div>")


# --- 1) tahmini nasıl seçtik? ---------------------------------------------------------------
def family(name: str) -> str:
    return "SARIMAX" if name[0] == "X" else "SARIMA" if name.startswith("SARIMA") else "Basit yöntem" if name[1] == ")" else "Holt-Winters"


def scatter() -> None:
    fig = go.Figure()
    bar = m.set_index("model").loc[MAIN]
    fig.add_vline(x=100 * bar.wape_fold1, line=dict(color=ui.INK, width=1.2, dash="dash"))
    fig.add_hline(y=100 * bar.wape, line=dict(color=ui.INK, width=1.2, dash="dash"))
    for (kind, symbol) in (("Basit yöntem", "circle"), ("Holt-Winters", "square"), ("SARIMA", "triangle-up"), ("SARIMAX", "diamond")):
        x = m[m.model.map(family) == kind]
        fig.add_scatter(x=100 * x.wape_fold1, y=100 * x.wape, mode="markers", name=kind, hovertemplate="%{text}<extra></extra>",
                        marker=dict(symbol=symbol, opacity=1, size=[16 if n in (MAIN, ALT) else 12 for n in x.model], color=[ui.GREEN if n == MAIN else ui.ORANGE if n == ALT else ui.GRAY for n in x.model], line=dict(color="white", width=1.5)),
                        text=[f"<b>{q.model}</b> ({kind})<br>Yılbaşı dönemi hatası: {ui.pct(q.wape_fold1)}<br>Genel hata: {ui.pct(q.wape)}<br>6 haftalık toplamda ortalama sapma: {ui.pct(q.total_error_mean_abs)}" for q in x.itertuples()])
    alt = m.set_index("model").loc[ALT]
    for x, note, shift in ((bar, "<b>Seçilen:</b> geçen yıl x oran", -20), (alt, "<b>Alternatif:</b> X2", 22)):
        fig.add_annotation(x=100 * x.wape_fold1, y=100 * x.wape, text=note, showarrow=False, yshift=shift, xshift=8, xanchor="left", font=dict(size=13, color=ui.INK))
    fig.add_annotation(x=100 * bar.wape_fold1, y=27.2, text=f"çıta {ui.pct(bar.wape_fold1)}", showarrow=False, xanchor="left", xshift=6, font=dict(size=12, color=ui.INK))
    fig.add_annotation(x=70, y=100 * bar.wape, text=f"çıta {ui.pct(bar.wape)}", showarrow=False, yshift=10, font=dict(size=12, color=ui.INK))
    fig.update_xaxes(range=[43, 92], tickvals=[50, 60, 70, 80, 90], ticktext=[f"%{v}" for v in (50, 60, 70, 80, 90)], title=dict(text="Yılbaşı dönemi hatası (sola gittikçe iyi)", font=dict(size=13)))
    fig.update_yaxes(range=[26.5, 45.5], tickvals=[30, 35, 40, 45], ticktext=[f"%{v}" for v in (30, 35, 40, 45)], title=dict(text="Genel hata (aşağı indikçe iyi)", font=dict(size=13), standoff=14))
    ui.chart(fig, "methods", 430)


def choice() -> None:
    left, right = st.columns([1.7, 1])
    with left.container(border=True, height="stretch", key="box_methods"):
        st.markdown("**Hiçbir yöntem iki koşulu birden geçemedi; bu yüzden basit olan seçildi**", help="Hata, WAPE ile ölçülür: günlük hataların toplamının ciroya oranı. Eksenler sıfırdan başlamaz.")
        st.caption("Her nokta bir yöntem, hepsi aynı 8 geçmiş dönemde denendi. Geçmesi için iki çizginin de sol altında olması gerekirdi.")
        scatter()
    with right.container(border=True, height="stretch", key="box_terms"):
        st.markdown("**Nasıl okunur?**")
        paragraphs([
            ("Hata (WAPE):", "günlük hataların toplamının ciroya oranı; düşük olan iyi."),
            ("Yılbaşı dönemi (Fold 1):", "9 Aralık 2010 - 19 Ocak 2011, tahmin döneminin geçen yılki karşılığı. Fold, geçmişte denenen dönem demektir."),
            ("Çıta:", "hiçbir model denenmeden önce yazıldı. Seçilen basit yöntemin kendi sonucudur; daha karmaşık bir model onu geçmeliydi."),
            ("Seçilen:", "364 gün önceki gün, son 28 günün yıllık değişimiyle çarpılır."),
            ("Alternatif (X2):", "genelde en düşük hata onda, ama yılbaşında kaldı. Sezon tarihleri veri görüldükten sonra seçildiği için olduğundan iyi görünebilir."),
            ("Holt-Winters:", "yakın geçmişe daha çok ağırlık veren, haftalık döngüyü izleyen yöntem."),
            ("SARIMA:", "günlerin birbirine ve önceki haftaya bağlılığını kullanan yöntem."),
            ("SARIMAX:", "SARIMA'ya tatil ve sezon gibi takvim bilgisi eklenmiş hali."),
        ])
    with st.expander("14 yöntemin tam tablosu"):
        ui.grid(["Yöntem", "WAPE, genel", "WAPE, Fold 1", "WAPE, Fold 1 hariç", "Toplam ciro hatası, Fold 1", "Toplam ciro hatası, ortalama"],
                [[x.model, *(ui.pct(getattr(x, k)) for k in ("wape", "wape_fold1", "wape_without_fold1", "total_error_fold1", "total_error_mean_abs"))] for x in m.itertuples()])
        st.caption("Trendsiz: büyüme eğilimi yok. Damped: eğilim giderek sönüyor. Üst sınır: sıçrayan günler kırpıldı. Log: büyük günlerin etkisi küçültüldü. Fourier: yıllık döngü dalgalarla anlatıldı. Parantezdeki sayılar SARIMA'nın ayarlarıdır.")
    with st.expander("Tahmin aralığı nereden geliyor?"):
        st.markdown("Toplamın aralığı 8 dönemin en uç iki hatasından gelir, kabaca %80'dir. Günlük aralık, hesap dışında bırakılan dönemlerde günlerin %78,7'sini kapsadı.")


# --- 2) veriyi nasıl temizledik? --------------------------------------------------------------
STEPS = [("Ham toplam", "İki Excel sayfasının alt alta toplamı."), ("Çift sayılan dönem", "1-9 Aralık 2010 iki sayfada da vardı; ikinci kopya çıkarıldı."), ("Sıfır fiyatlılar", "6.024 satır, tutarı yok."),
         ("Banka ve platform", "Ürün satışı olmayan ücret, komisyon ve şüpheli alacak kayıtları. Çoğu eksi tutar olduğu için çıkınca toplam artıyor."), ("Numune ve test", "Satış değil."),
         ("Manuel kayıtlar", "Elle yapılan düzeltmeler."), ("Hediye çekleri", "Çek satışı ürün cirosu değildir."), ("Kargo", "Ürün cirosu değil; ayrı sütuna taşındı."), ("Temiz net ciro", "Panelin kullandığı toplam.")]


def waterfall() -> None:
    names, v = [a for a, _ in STEPS], list(r.amount)
    kind = ["absolute", *["relative"] * (len(v) - 2), "total"]
    label = [ui.big(x) if k != "relative" else ui.plus(ui.big(x), x) for x, k in zip(v, kind)]
    fig = go.Figure(go.Waterfall(orientation="h", y=names, x=v, measure=kind, text=label, textposition="outside", cliponaxis=False, connector=dict(line=dict(color=ui.GRAY, width=1)),
                                 increasing=dict(marker=dict(color=ui.tint(ui.GREEN, .55))), decreasing=dict(marker=dict(color=ui.ORANGE)), totals=dict(marker=dict(color=ui.GREEN)),
                                 hovertext=[f"<b>{a}</b><br>{b}<br>Satır: {n}, net tutar: {x}" for (a, b), n, x in zip(STEPS, r.rows, r.net)], hoverinfo="text"))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    ticks = [18.8, 19.0, 19.2, 19.4]
    fig.update_xaxes(range=[18.7e6, 19.5e6], tickvals=[1e6 * t for t in ticks], ticktext=[f"£{t:.1f} mn".replace(".", ",") for t in ticks])
    ui.chart(fig, "cleaning", 430, legend=False)


def clean() -> None:
    left, right = st.columns([1.7, 1])
    with left.container(border=True, height="stretch", key="box_cleaning"):
        st.markdown(f"**Ham {ui.big(r.amount.iloc[0])}, temizlenince {ui.big(r.amount.iloc[-1])}**", help="Her adımın satır sayısı ve tutarı alttaki tabloda. Hiçbir satır izsiz silinmedi.")
        st.caption("Eksen sıfırdan değil £18,7 milyondan başlar; yoksa adımlar görünmezdi.")
        waterfall()
    with right.container(border=True, height="stretch", key="box_data"):
        st.markdown("**Verinin kendisi**")
        paragraphs([
            ("Kaynak:", 'Chen, D. <i>Online Retail II</i>, UCI Machine Learning Repository. 1 Aralık 2009 - 9 Aralık 2011, gerçek sipariş kayıtları. Son gün 12:50\'de bitiyor.'),
            ("Net ciro:", "satışlardan iptaller ve indirimler düşülür. İptal, iptal edildiği güne yazılır."),
            ("Aynı gün geri alınanlar:", "satış ve iptali birbirini sıfırlar; sipariş sayısına ve iptal oranına girmez."),
            ("Müşteri segmentleri (RFM):", "her müşteri son sipariş tarihi, sipariş sayısı ve net cirosuyla 1-5 puan alır. Sınırlar ilk 12 aydan geldi, iki yıla da aynen uygulandı; kurallar sonuçlar görülmeden yazıldı."),
            ("Müşterinin ülkesi:", "birden fazla ülkeden alan 12 müşteri, en çok alışveriş yaptığı ülkede bir kez sayılır."),
            ("Panel:", "ham veriyi okumaz, model çalıştırmaz; önceden hesaplanmış özetleri gösterir."),
        ])
    with st.expander("Adımların tam tablosu"):
        ui.grid(["Adım", "Satır", "C dışı faturalar", "C faturaları (iptal)", "Net tutar"], r[["step", "rows", "sales", "cancels", "net"]].to_numpy().tolist(), total=True)
        st.caption("C faturası: numarası C ile başlayan iptal kaydı.")


# --- 3) neyi bilmiyoruz? ----------------------------------------------------------------------
def limits() -> None:
    boxes = [
        ("Tahminde", [
            ("Yılbaşı yalnızca bir kez denenebildi.", "İki yıllık veriyle yıllık mevsimsellik, yani her yıl aynı dönemde tekrarlanan iniş çıkış, güvenilir öğrenilemez."),
            ("Tahminin tutup tutmadığını bilmiyoruz.", "9 Aralık 2011'den sonraki ciro veride yok."),
            ("Tek gün güvenilir değil.", f"Günlük tahmin ortalama {ui.pct(s['daily_error'], 0)} şaşıyor.")]),
        ("Müşterilerde", [
            ("Cironun bir kısmı sahipsiz.", f"Son 12 ay cirosunun {ui.pct(s['unnamed_share'])} kadarında müşteri numarası yok; müşteri analizine girmiyor."),
            ("Toptancı ile perakendeci ayrılmadı.", "Veride böyle bir etiket yok."),
            ("Küçük ülkelerde oranlar oynak.", "Çoğu ülkede 30'dan az müşteri var; bir kişinin gelmesi veya gitmesi oranı değiştirir.")]),
        ("Veride hiç olmayanlar", [
            ("Stok, fiyat politikası, kampanya ve reklam.", "Bir ürünün neden düştüğü bu veriyle kanıtlanamaz."),
            ("Maliyet ve kâr marjı.", "Kampanya hesabındaki marj bu yüzden bir varsayımdır."),
            ("İletişim izni ve kanal.", "Öneriler veriden çıkan sonuç değildir; etkileri denenerek ölçülür.")]),
        ("Bizim varsayımlarımız", [
            ("24 Aralık - 3 Ocak kapalı.", "Satıcı söylemedi; önceki iki yılda bu günlerde satış olmamasına bakılarak yazıldı."),
            ("Kendiliğinden dönenler.", "Tek bir 60 günlük dönemden (10 Aralık 2010 - 7 Şubat 2011) geliyor; başka mevsimde farklı çıkabilir."),
            ("Yöntem aynı 8 dönemle seçildi.", "Bu yüzden geçmiş sonuçlar biraz iyimser olabilir.")]),
    ]
    for pair in (boxes[:2], boxes[2:]):
        for column, (title, items) in zip(st.columns(2), pair):
            with column.container(border=True, height="stretch", key=f"box_limit_{title.split()[0]}"):
                st.markdown(f"**{title}**")
                paragraphs(items)
    trial = ui.DATA / "ai_trial.json"
    if trial.exists():
        t = json.loads(trial.read_text(encoding="utf-8"))
        with st.container(border=True, key="box_limit_ai"):
            st.markdown("**Panele sor ne kadar doğru?**")
            more = t.get("second")
            paragraphs([
                (f"Bağımsız deneme: {t['answerable']} sorunun {t['right_answer']} tanesinde beklenen cevap.", f"Doğru hesabı {t['right_tool']} soruda seçti. Cevaplanmaması gereken {t['refusals']} sorunun {t['right_refusal']} tanesini doğru reddetti. "
                 f"Bu {t['answerable'] + t['refusals']} soru geliştirmede kullanılmadı ve bir kez soruldu ({ui.day(t['date'])}). Az soru olduğu için kesin bir oran değildir."),
                *([(f"Düzeltmelerden sonra ikinci deneme: {more['questions']} sorunun {more['right']} tanesinde beklenen sonuç.", "İlk denemede \"indirimsiz\" bilgisi hesaba gitmemişti. Artık sorudaki kampanya bilgileri kodla karşılaştırılıyor ve cevabın altında yazıyor. İlk denemenin puanı değiştirilmedi.")] if more else []),
                ("Geliştirme denemeleri başarı ölçüsü değil.", "Öncesinde aynı 20 soruyla 4 tur yapıldı ve kod o sorulardaki hatalara göre düzeltildi."),
                ("Sayılar panelden gelir, cümleler yapay zekadan.", "Araç sonucunda bulunmayan sayı içeren cevap gösterilmez; yine de doğru sayının yanlış anlatılması mümkündür.")])


{CHOICE: choice, CLEAN: clean, LIMITS: limits}[state.method]()
ui.footer()
