# Retail Growth Dashboard

Bir e-ticaret yöneticisinin ciroyu, 6 haftalık tahmini ve müşteri kaybını tek yerde görüp karar verebildiği, gerçek satış verisiyle çalışan Streamlit paneli.

**Canlı demo:** yakında <!-- Yayınlanınca bağlantıyı buraya yaz: [Paneli aç](https://...streamlit.app) -->

![Genel Bakış: ciro, sipariş, sepet, iptal oranı ve önce bakılacak üç konu](assets/genel_bakis.png)

| Tahmini geçmişte dene | Kampanya hesabı | Panele sor |
|---|---|---|
| ![Geçmişte dene: tahmin ve gerçekleşen](assets/gecmiste_dene.png) | ![Kampanya hesabı: net kazanç ve başabaş](assets/kampanya_hesabi.png) | ![Panele sor: İrlanda sorusunun cevabı](assets/panele_sor.png) |

## İş sorusu
Birleşik Krallık merkezli, mağazasız çalışan bir hediyelik eşya satıcısının iki yıllık verisiyle dört soru:

1. Ciro nasıl gidiyor?
2. Önümüzdeki 6 haftada ne bekleyelim, belirsizlik ne kadar?
3. Hangi müşteri grupları büyüyor, hangileri kaybediliyor?
4. Hangi ürün ve ülkeler beklentinin altında?

## 3 ana bulgu
Son 12 ay, 10 Aralık 2010 - 9 Aralık 2011.

1. **Büyüme daha çok siparişten değil, daha büyük sepetten geldi.** Net ciro %1,5 artıp £9,34 milyon oldu. Sipariş sayısı %4,0 azaldı, ortalama sepet %5,9 büyüdü.
2. **İrlanda'daki düşüş genel bir pazar sorunu gibi görünmüyor.** Ülke, beklentinin £95,2 bin gerisinde. Bu farkın %52,8'i tek bir haftadan geliyor. Son 12 tam haftadaki düşüşün %55,6'sı da tek bir müşteriden. Kampanyadan önce o müşteriyi aramak daha mantıklı.
3. **Riskteki müşterilere %10 indirim, örnek varsayımlarla zarar ettiriyor.** 398 müşterilik kampanya £6.527 ek ciro getirir ama £1.090 kaybettirir. En büyük gider, zaten dönecek 81 müşteriye verilen indirim. Marj (%40), ek dönüş (%5) ve iletişim maliyeti (£1) varsayımdır; panelde değiştirilebilir.

## Yöntem: basit model neden kazandı?
14 yöntemi (3 basit yöntem, Holt-Winters, SARIMA ve SARIMAX çeşitleri) geçmişteki aynı 8 dönemde denedim. Her denemede model yalnızca o güne kadarki satışları gördü.

Seçim kuralını gelişmiş modelleri denemeden önce yazdım. Bir modelin panele girmesi için iki koşulu birden geçmesi gerekiyordu: genelde ve yılbaşı döneminde basit yöntemden kötü olmamak.

| Yöntem | Günlük hata (WAPE), 8 dönem | Yılbaşı dönemi, günlük hata | Yılbaşı dönemi, toplam ciro hatası |
|---|---|---|---|
| **Geçen yıl x son 4 haftanın büyüme oranı** (seçilen) | %34,8 | %48,6 | **%9,6** |
| Sezon işaretli SARIMAX (alternatif senaryo) | **%29,0** | %58,0 | %48,3 |

Tahmin edilecek dönem yine yılbaşına denk geliyordu. SARIMAX genelde daha iyiydi, ama geçen yılbaşında toplam ciroyu %48,3 fazla tahmin etti. Basit yöntem hem o dönemi daha iyi bildi hem de yöneticiye bir cümleyle anlatılabiliyor.

**Tahmin:** 9 Aralık 2011 - 19 Ocak 2012 için £844 bin, beklenen aralık £699 bin - £1,2 milyon (kabaca 10 seferin 8'i).

## Panele sor: yapay zeka hesap yapmaz, hesabı seçer
Kullanıcı sorusunu kendi cümlesiyle yazar. Gemini, panelin 7 hesabından hangisinin hangi girdilerle çalışacağını seçer; hesabı panelin kendi kodu yapar.

- Modelin yazdığı kod veya SQL çalıştırılmaz, girdiler kodda doğrulanır.
- Cevaptaki her sayı hesabın sonucunda veya soruda bulunmalıdır. Bulunmazsa cevap yerine hesabın kendisi gösterilir.
- Kampanya cevabının altında bütün girdiler kaynağıyla yazar: sorudan, veriden veya varsayım.
- Veride olmayan bilgi sorulursa bunu söyler. Anahtar veya kota yoksa 6 hazır cevap çalışır.

### Ne kadar doğru?
**Asıl ölçü, bağımsız deneme:** Geliştirmede kullanılmamış 12 soruyu, beklenen cevapları önceden yazarak bir kez sordum.

| Ölçü | Sonuç |
|---|---|
| Cevaplanabilir sorularda beklenen cevap | 5 / 7 |
| Reddedilmesi gereken sorularda doğru ret | 5 / 5 |

**Bulunan hata, "indirimsiz":** "Uykudaki müşterilere *indirimsiz* mail atsam, %3'ü ek dönse kâr eder miyim?" sorusuna panel £614 zarar dedi. Doğrusu £2.071 kârdı. Model "indirimsiz" bilgisini hesaba iletmemiş, hesap varsayılan %10 indirimi kullanmıştı. Sayı kontrolü bunu yakalayamadı: sayı gerçekten hesaptan geliyordu, ama yanlış girdiyle.

**Nasıl önlendi:** Sorudaki indirim, marj, maliyet gibi bilgileri artık kod da okuyor ve hesaba gidenle karşılaştırıyor. Uyuşmazsa model bir kez düzeltiyor, yine olmazsa panel kullanıcıya soruyor.

**İkinci deneme:** Düzeltmeden sonra 6 yeni sorunun 6'sında beklenen sonuç çıktı. Bu deneme ilki kadar bağımsız değil: sorular düzeltme yazılırken biliniyordu ve çoğu, düzeltilen konuyu ölçüyordu. Bu yüzden asıl ölçü ilk deneme; puanı sonradan değiştirilmedi.

## Bilinen zayıflıklar
- **Yılbaşı yalnızca bir kez denenebildi.** İki yıllık veriyle yıllık düzen güvenilir öğrenilemez.
- **Tahminin tutup tutmadığı bilinmiyor.** Veri 9 Aralık 2011'de bitiyor.
- **Tek güne güvenilmez.** Günlük tahmin ortalama %35 şaşıyor; 23 Aralık 2011 tahmini yüksek olabilir.
- **24 Aralık - 3 Ocak kapanışı varsayım.** Satıcı söylemedi; önceki iki yılda o günlerde satış olmamasına bakılarak yazıldı.
- **Neden sorusunun cevabı sınırlı.** Stok, reklam, maliyet ve fiyat politikası veride yok.
- **Yapay zeka doğru sayıyı yanlış anlatabilir.** Örnek: bir denemede toplam iletişim maliyetine "kişi başı" dedi. Kod sayıyı ve yönünü denetler, her kelimeyi değil.
- **Alışılmadık anlatımlar kaçabilir.** Kod, anlayamadığı sayıyı sorar; hiç sayı içermeyen bir bilgiyi gözden kaçırabilir.
- **Deneme soruları az.** 12 ve 6 soru kesin bir başarı oranı vermez.
- **Günlük soru sayacı dosyada durur.** Streamlit Community Cloud uygulamayı yeniden kurarsa sıfırlanabilir; Google'ın kendi kotası ayrıca geçerlidir.

## Kurulum
Python 3.11, macOS veya Linux. Panel, depodaki küçük özet dosyalarını (`app/data/`) okur; ham veri gerekmez.

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/streamlit run app/app.py
```

**Canlı cevaplar (isteğe bağlı):** [Google AI Studio](https://aistudio.google.com) üzerinden Gemini anahtarı alın, `.env.example` dosyasını `.env` adıyla kopyalayıp anahtarı yazın. Sorular Google'a gönderilir; ücretsiz katmanda Google bunları ürünlerini geliştirmek için kullanabilir. Panel soruları kaydetmez.

<details>
<summary>Streamlit Community Cloud'da yayınlama</summary>

1. Ana dosya: `app/app.py`. Advanced settings altında Python 3.11 seçin.
2. Secrets kutusuna `GEMINI_API_KEY = "..."` yazın. Boş bırakırsanız hazır cevaplar çalışır.

</details>

<details>
<summary>Testler ve ham veriden yeniden hesaplama</summary>

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Ham veri isteyen testler, veri yoksa atlanır.

Yeniden hesaplamak için UCI dosyasını `data/raw/online_retail_II.xlsx` olarak koyun ve şu scriptleri sırayla çalıştırın: `00_ham_veri_kontrol`, `01_temizlik`, `02_kesif`, `03_baseline`, `04_holt_winters`, `05_sarimax`, `06_nihai_tahmin`, `07_musteri`, `08_urun_ulke`, `08_panel_verisi`, `09_hazir_cevap`. Raporlar `data/reports/` içine yazılır.

</details>

## Veri kaynağı
Chen, D. [Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii), UCI Machine Learning Repository. Lisans: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Veri temizlenip özetlendi; depoda müşteri numarası yoktur.

## Nasıl geliştirildi?
Projeyi AI destekli kodlamayla (Claude Code) geliştirdim: kodu yapay zeka yazdı; iş sorularını, seçim kurallarını ve panel kararlarını ben belirledim, her aşamayı ben onayladım.

Hazırlayan: Oğuz Akıllı, [oguzakilli.com](https://oguzakilli.com)

---

## English summary
A Streamlit dashboard that helps an e-commerce manager read revenue, a 6-week forecast and customer churn, built on real transactions from a UK gift retailer (UCI Online Retail II, 2009-2011). The interface is in Turkish.

- **Forecast:** 14 methods were compared on the same 8 past periods, with the selection rule written before the advanced models were tried. A simple "last year x recent growth" rule won: SARIMAX was better overall, but overestimated the previous New Year period by 48.3%, against 9.6% for the simple rule.
- **AI question box:** Gemini only picks which of the dashboard's 7 calculations to run; code checks the inputs and every number in the answer.
- **Independent test:** 5 of 7 answerable questions correct, 5 of 5 out-of-scope questions refused. It exposed a real bug (the words "no discount" never reached the calculation), now caught in code. A second test scored 6 of 6, but is less independent because the questions were known while the fix was written.
- Built with AI-assisted coding (Claude Code). Data: Chen, D., CC BY 4.0.
