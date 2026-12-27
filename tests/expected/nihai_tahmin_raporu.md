## 2. Tahmin: 9 Aralık 2011 - 19 Ocak 2012

Yıllık oran 1,078 (son 28 gün, 28 karşılaştırılabilir gün). Dönemde 27 açık gün var. Geçen yıl: 9 Aralık 2010 - 19 Ocak 2011, £787.553.

| Yöntem | Rol | 42 günlük tahmin | Aralık, kabaca %80 | Geçen yıla göre |
|---|---|---|---|---|
| c) Geçen yıl x oran | ana tahmin | £844.490 | £698.658 - £1.201.287 | %7,2 |
| X2: sezon işaretleri | alternatif senaryo | £910.357 | £613.735 - £1.110.020 | %15,6 |

Toplam aralığı: gerçek = tahmin / (1 + hata), 8 fold'un en düşük ve en yüksek sonucu. 8 gözlemin uçları kabaca %80'lik aralık sayılır; daha yüksek bir güven düzeyi iddia edilemez.

X2'nin aralığı aynı yöntemle, ama sezon tarihleri veri görüldükten sonra seçildiği için fold hataları, dolayısıyla aralığı olduğundan dar görünebilir.

### Hafta hafta

| Hafta | Tarih | Açık gün | Geçen yıl | (c) | X2 | X2 - (c) | Fark % |
|---|---|---|---|---|---|---|---|
| 1 | 09.12 - 15.12 | 6 | £229.300 | £246.117 | £232.224 | -£13.893 | -%5,6 |
| 2 | 16.12 - 22.12 | 6 | £166.603 | £139.498 | £212.494 | £72.997 | %52,3 |
| 3 | 23.12 - 29.12 | 1 | £10.947 | £42.460 | £33.339 | -£9.121 | -%21,5 |
| 4 | 30.12 - 05.01 | 2 | £45.424 | £75.239 | £69.628 | -£5.611 | -%7,5 |
| 5 | 06.01 - 12.01 | 6 | £193.014 | £187.279 | £181.077 | -£6.202 | -%3,3 |
| 6 | 13.01 - 19.01 | 6 | £142.265 | £153.897 | £181.595 | £27.698 | %18,0 |

En büyük ayrışma: hafta 2 (£72.997).

| Açık gün ortalaması | Geçen yıl | (c) | X2 | Dönem toplamında X2 - (c) |
|---|---|---|---|---|
| 9-23 Aralık | £31.296 | £32.929 | £36.774 | £49.982 |
| 4-19 Ocak | £27.193 | £29.744 | £30.879 | £15.885 |

Geçen yıl sütunu aynı takvim günleri. (c) ise haftanın gününü korumak için 364 gün öncesine bakar, bu yüzden bir gün kayar.

**Dikkat, 23.12.2011:** (c) bu güne £42.460 yazıyor, çünkü 17.12.2010 gününü kopyalıyor. Oysa 23 Aralık'ta ciro 2009'da £10.515, 2010'da £10.947 idi. Kural tek tarihe özel olamayacağı için sayı düzeltilmedi; toplam tahmin bu yüzden bir miktar yüksek olabilir.

## 4. Bütün modeller

| Model | WAPE, genel | Fold 1 | Fold 1 hariç | Toplam ciro hatası, Fold 1 | Toplam ciro hatası, ortalama mutlak | Karar |
|---|---|---|---|---|---|---|
| a) Geçen hafta | %43,5 | %76,5 | %40,3 | %71,7 | %22,6 | Seçilmedi: genel WAPE ve Fold 1 koşulunda kaldı |
| b) 4 hafta medyanı | %35,6 | %82,1 | %31,0 | %77,8 | %23,1 | Seçilmedi: genel WAPE ve Fold 1 koşulunda kaldı |
| **c) Geçen yıl x oran** | %34,8 | %48,6 | %33,4 | %9,6 | %9,6 | Seçildi, ana tahmin: Fold 1'de ve dönem toplamında en iyi, açıklaması basit |
| Trendsiz, ham | %34,3 | %83,1 | %29,6 | %78,4 | %22,4 | Seçilmedi: Fold 1 koşulunda kaldı |
| Trendsiz, üst sınır | %34,2 | %83,1 | %29,4 | %78,4 | %22,0 | Seçilmedi: Fold 1 koşulunda kaldı |
| Trendsiz, log | %34,1 | %78,7 | %29,7 | %73,1 | %21,2 | Seçilmedi: Fold 1 koşulunda kaldı |
| Damped, ham | %34,0 | %83,0 | %29,2 | %78,2 | %21,8 | Seçilmedi: Fold 1 koşulunda kaldı |
| Damped, üst sınır | %33,9 | %83,0 | %29,1 | %78,2 | %21,4 | Seçilmedi: Fold 1 koşulunda kaldı |
| Damped, log | %33,9 | %78,5 | %29,5 | %72,8 | %20,9 | Seçilmedi: Fold 1 koşulunda kaldı |
| SARIMA (0,1,1)(0,1,1,6) | %35,5 | %86,7 | %30,5 | %82,5 | %24,8 | Seçilmedi: genel WAPE ve Fold 1 koşulunda kaldı |
| SARIMA (1,0,1)(0,1,1,6) | %35,5 | %76,2 | %31,5 | %70,1 | %21,8 | Seçilmedi: genel WAPE ve Fold 1 koşulunda kaldı |
| SARIMA (1,1,1)(0,1,1,6) | %35,4 | %87,7 | %30,3 | %83,7 | %24,7 | Seçilmedi: genel WAPE ve Fold 1 koşulunda kaldı |
| X1: Fourier | %35,9 | %61,0 | %33,5 | %49,9 | %23,4 | Seçilmedi: genel WAPE ve Fold 1 koşulunda kaldı |
| **X2: sezon işaretleri** | %29,0 | %58,0 | %26,2 | %48,3 | %14,0 | Alternatif senaryo: genelde en iyi, Fold 1 koşulunda kaldı |

Çıta: genel WAPE < %34,8 ve Fold 1 <= %48,6. 11 model ve 3 baseline aynı 8 fold'da ölçüldü; en iyinin bir kısmı şans olabilir.
