# EPC Planner — PDF’ten EPC Okuma, Senaryo Üretme ve Maliyet Analizi

> **Sürüm:** 2025-09-01  
> **Amaç:** Bir konutun EPC (enerji performansı) PDF belgesinden mevcut durumu otomatik okuyup hedef enerji etiketi (A–G) için **uygulama kombinasyonları** (renovasyon önlemleri) üretmek, **yaklaşık maliyetleri** ve **geri ödeme sürelerini** hesaplamak.

---

## İçindekiler

- [Özet](#özet)
- [Nasıl Çalışır?](#nasıl-çalışır)
- [Kurulum](#kurulum)
  - [Önkoşullar](#önkoşullar)
  - [Windows için Tesseract (OCR) kurulumu](#windows-için-tesseract-ocr-kurulumu)
- [Proje Yapısı](#proje-yapısı)
- [Veri Dosyaları](#veri-dosyaları)
  - [`data/measures_catalog.csv`](#datameasures_catalogcsv)
  - [`data/default.yaml`](#datadefaultyaml)
- [Komut Satırı Kullanımı](#komut-satırı-kullanımı)
  - [Temel örnekler](#temel-örnekler)
  - [Seçenekler](#seçenekler)
- [CSV Çıktısını Okumak](#csv-çıktısını-okumak)
  - [Önemli sütunlar ve yorumlama](#önemli-sütunlar-ve-yorumlama)
- [Teknik Mimari ve Modüller](#teknik-mimari-ve-modüller)
  - [`epc_parser.py`](#epc_parserpy)
  - [`cli.py`](#clipy)
  - [`combiner.py` (opsiyonel)](#combinerpy-opsiyonel)
  - [`model.py`](#modelpy)
- [Algoritma ve Varsayımlar](#algoritma-ve-varsayımlar)
- [Sorun Giderme](#sorun-giderme)
- [Gerçekçilik ve Sınırlamalar](#gerçekçilik-ve-sınırlamalar)
- [İyileştirme Fikirleri / Yol Haritası](#iyileştirme-fikirleri--yol-haritası)
- [Yasal Uyarı](#yasal-uyarı)

---

## Özet

EPC Planner, **Felemenkçe EPC PDF** belgelerinden metin çıkarır (gömülü metin yoksa **OCR** ile), ardından:
- EPC skoru (kWh/(m²·y)), **kullanılabilir alan (m²)**, **pencere/çatı/duvar/zemin** durumu,
- **ısıtma**, **sıhhi sıcak su (DHW)**, **havalandırma**, **soğutma**, **PV/solar** varlığı gibi alanları **ayıklar**,
- Kullanıcının belirlediği **hedef enerji etiketi** (ör. D, C, B, A) için **renovasyon kombinasyonları** üretir,
- Her kombinasyon için **tahmini maliyet** (min/orta/maks), **beklenen tasarruf** ve **geri ödeme süresi** hesaplar,
- Sonuçları **CSV** olarak kaydeder.

> Proje; **OCR** için Tesseract, PDF metni için PyPDF2, kombinasyon üretimi için **combiner** mevcutsa onu, yoksa **fallback** algoritmasını kullanır.

---

## Nasıl Çalışır?

1. **PDF Metin Çıkarma**
   - PDF’in içinde metin varsa **PyPDF2** ile okunur.
   - Metin zayıfsa veya tarama PDF ise sayfalar **OCR** edilir. (Varsayılan: `--ocr auto`)

2. **EPC Ayrıştırma**
   - Düzenli ifadelerle **EPC değeri**, **alan**, **kabuk** (çatı/duvar/zemin/pencere), **sistemler** (ısıtma/DHW/havalandırma/soğutma/PV) ayıklanır.
   - Belgede geçen yaygın Felemenkçe anahtar kelimeler desteklenir (ör. *“Ventilatie E3”*, *“enkel glas”*, *“warmtepompboiler 30L”*).

3. **Hedefe Göre Kombinasyon Üretimi**
   - `data/measures_catalog.csv` dosyasındaki **önlemler** (ör. çatı izolasyonu, ısı pompası, HRV vb.) ve koşulları değerlendirilir.
   - **combiner.generate(...)** fonksiyonu varsa önce o denenir; başarısızsa **fallback** üretici devreye girer.
   - `--must` ve `--exclude` ile zorunlu/istenmeyen id’ler filtrelenir; `--only-hit` ve `--near-miss` ile hedefe inen/inmeye çok yaklaşan setler seçilir.

4. **Maliyet ve Geri Ödeme**
   - `cost_min/mid/max` katalogdan toplanır.
   - `delta_kWh_m2` ve **alan** ile toplam tasarruf kWh/yıl bulunur → `price_eur_per_kwh` ve `primary_to_final` katsayıları ile yıllık € tasarrufa çevrilir → `payback_years` hesaplanır.

5. **CSV’ye Yazma**
   - Her kombinasyon satırında; **başlangıç EPC**, **hedef EPC tahmini**, **maliyetler**, **önlem listesi**, **okunan bina verisi** ve **tasarruflar** bulunur.

---

## Kurulum

### Önkoşullar
- **Python 3.10+** (önerilir)
- **pip** ve **virtualenv** kullanımı (önerilir)
- PDF metni için: `PyPDF2`
- OCR için: `pytesseract`, **Tesseract-OCR** (sistem kurulum), `Pillow`

### Windows için Tesseract (OCR) kurulumu

1. **Yükle**: 64-bit Tesseract → `C:\\Program Files\\Tesseract-OCR\\tesseract.exe`
2. **PATH**: Bu klasörü **PATH**’e ekleyin *veya* kod tarafında yol ayarlayın.
3. **Dil paketleri**: En az **`eng`** ve **`nld` (Dutch)** language data kurulu olmalı.  
   Tesseract’ta dillerin listesi:
   ```powershell
   tesseract --list-langs
   ```
4. **pytesseract yapılandırma** (gerekirse):
   - Ortam değişkeni: `TESSERACT_PATH="C:\\Program Files\\Tesseract-OCR\\tesseract.exe"`  
     veya
   - Kodda: `pytesseract.pytesseract.tesseract_cmd = r"C:\\Program Files\\Tesseract-OCR\\tesseract.exe"`

> Not: 32-bit kurulumlar ve yanlış PATH sık görülen hata sebepleridir.

---

## Proje Yapısı

```
epc-planner/
├─ epc_planner/
│  ├─ __init__.py
│  ├─ cli.py                # Komut satırı arayüzü
│  ├─ epc_parser.py         # PDF/OCR okuma ve alanları parse etme
│  ├─ combiner.py           # (Varsa) gelişmiş kombinasyon üretici
│  ├─ model.py              # Basit veri sınıfları (EpcReport, BuildingShell, Systems)
│  └─ ... (yardımcılar)
├─ data/
│  ├─ measures_catalog.csv  # Önlem kataloğu (etki ve maliyetler)
│  └─ default.yaml          # Varsayılan paylar ve birimler
└─ ornek_epc.pdf            # Örnek EPC belgesi
```

> Çalışma sırasında debug dosyaları oluşabilir: `extracted.txt` (OCR metni), `areas_debug.txt` (alan/m² ipuçları).

---

## Veri Dosyaları

### `data/measures_catalog.csv`

Örnek alanlar:
- `id` (ör. R1, M1, W1, H2, D1, V2, P1…)
- `category` / `subcat` (shell/heating/dhw/vent/pv…)
- `applies_if` (koşul ifadesi; ör. `shell.walls in ['unknown','uninsulated']`)
- `effect_type` ve `effect_value`
  - `percent` → ilgili pay üzerinde oransal azaltım (örn. 0.25)
  - `absolute` → toplam kWh/(m²·y) üzerinden sabit düşüm (örn. PV)
- `cost_min/cost_mid/cost_max`
- `deps` (bağımlılıklar; ör. `need_LT_dist` gibi)

### `data/default.yaml`

Örnek:
```yaml
space_heating_share: 0.65
dhw_share: 0.15
other_share: 0.20
max_combo_size: 12
currency: EUR
```

- Paylar; azaltımların **ısıtma/DHW/diğer** üzerindeki etkisini dağıtmak için kullanılır.
- `max_combo_size` kaç önleme kadar kombinasyon kurulacağını sınırlar.

---

## Komut Satırı Kullanımı

Temel format:
```bash
python -m epc_planner.cli --pdf "<dosya.pdf>" --target <A..G>   --data-dir "./data" --limit 300 --ocr auto   [--must "R1,M1"] [--exclude "P7,P8"]   [--kwh-price 0.30] [--primary-to-final 1.0]   [--only-hit] [--near-miss 0.05] [--area 150]
```

### Temel örnekler

- **D hedefi** (otomatik OCR, 300 kombinasyon):
  ```bash
  python -m epc_planner.cli --pdf ".\ornek_epc.pdf" --target D --limit 300 --data-dir ".\data" --ocr auto
  ```

- **B hedefi**, gerçekçi PV için **büyük PV’leri dışla** ve **yalıtım + ısı pompası** gibi zorunlu önlemleri sabitle:
  ```bash
  python -m epc_planner.cli --pdf ".\ornek_epc.pdf" --target B --limit 800 --data-dir ".\data" --ocr always ^
    --exclude P2,P3,P4,P5,P6,P7,P8 --must R1,M1,F1,W1,V2,HD1,H2 ^
    --only-hit --near-miss 0.05 ^
    --kwh-price 0.30 --primary-to-final 1.0
  ```

- **A hedefi**, yakın ıskaya izin ver:
  ```bash
  python -m epc_planner.cli --pdf ".\ornek_epc.pdf" --target A --limit 2000 --data-dir ".\data" --ocr always     --near-miss 0.15 --kwh-price 0.30 --primary-to-final 1.0
  ```

### Seçenekler

- `--pdf` : EPC PDF dosyası
- `--target` : Hedef etiket (**A–G**)
- `--limit` : En fazla üretilecek kombinasyon sayısı
- `--ocr [never|auto|always]`
- `--must / --exclude` : İD listeleri (virgülle ayrılmış)
- `--only-hit` : Sadece hedefe (± near-miss) inenleri sakla
- `--near-miss` : Yakın ıskaya izin (ör. 0.10 = %10 üstü)
- `--kwh-price` : €/kWh (tasarruf/geri ödeme için)
- `--primary-to-final` : Birincil → nihai enerji dönüşüm katsayısı
- `--area` : Metreden okunamıyorsa m²’yi zorla
- `--out` : Çıktı CSV yolu (varsayılan: `combos_<target>.csv`)

---

## CSV Çıktısını Okumak

Her satır bir **kombinasyonu** temsil eder.

### Önemli sütunlar ve yorumlama

- **E0_kWh_m2**: Başlangıç EPC (PDF’ten okunan)
- **E_kWh_m2**: Önlemler sonrasında tahmini EPC
- **delta_kWh_m2**: Birim alanda düşüş (E0 − E)
- **area_m2 / area_source**: Alan ve kaynağı (`pdf`, `pdf_scored`, `override`)
- **cost_min / cost_mid / cost_max**: Tahmini maliyet bandı
- **saving_eur_per_year**: Yıllık € tasarruf (`delta_kWh_total × fiyat × katsayı`)
- **payback_years**: Geri ödeme (`cost_mid / yıllık tasarruf`)
- **measures**: Uygulanacak önlem ID’leri (örn. `R1|M1|H2|HD1`)
- **hit / miss_by_kwh**: Hedefe indi mi; kaç kWh fark kaldı?

İlaveten bilgi amaçlı:
- **ventilation / vent_note** (örn. `E3 / Te weinig ventilatievoorzieningen`)
- **dhw / dhw_volume_l** (örn. `electric_boiler / 30`)
- **heating / heating_cov_pct** (örn. `stove_gas / 84`)
- **windows, roof, walls, floors, airtightness** (örn. `single`, `uninsulated`)

> **Yorumlama ipucu:** B veya A gibi iddialı hedefler için; **kabuk + ısı pompası + LT dağıtım + HRV** gibi geniş setler ve belirli bir **PV** gerekebilir. PV üst sınırını çatı alanından türetmek gerçekçiliği artırır (bkz. İyileştirme fikirleri).

---

## Teknik Mimari ve Modüller

### `epc_parser.py`

- **Amaç:** PDF/OCR metninden alan ayıklamak.
- **Ana işlevler:**
  - `extract_text_from_pdf(path)`: PyPDF2 ile ham metin.
  - `extract_text_via_ocr(path, langs="eng+nld")`: PDF sayfa görüntülerini OCR’lar; `extracted.txt` oluşturabilir.
  - `parse_epc_value(text)`: EPC değeri regex ile (örn. `566 kWh/(m² jaar)` varyantları).
  - `parse_area_m2(text)`: `oppervlakte: 156 m²` ve tablo/kırpıntı ipuçlarından alan skorlama.
  - `parse_shell_and_systems(text)`: `windows/roof/walls/floors/airtightness`, `heating/dhw/ventilation/cooling/pv` alanları.
  - `parse(path, ocr_mode) -> EpcReport`: Hepsini bir araya getirir, `meta` sözlüğünü doldurur.
- **Not:** Felemenkçe anahtar kelimeler ve bazı varyantlar desteklenir. OCR metni bozuksa regex’ler geniş tutulur.

### `cli.py`

- **Amaç:** Kullanıcı arabirimi ve akışın yönetimi.
- **Önemli görevler:**
  - Argümanları okur, PDF’i `epc_parser.parse` ile çözer, alan (m²) ve EPC’yi belirler.
  - `measures_catalog.csv` / `default.yaml` dosyalarını yükler.
  - `combiner.generate(...)` varsa onu çağırır; olmazsa **fallback** üreticiyi çalıştırır.
  - Sonuçları zenginleştirir (tasarruf/geri ödeme, meta sütunlar) ve **CSV** yazar.
- **Yardımcılar:** `_load_measures`, `_load_defaults`, `_load_thresholds`, `_write_csv`, `_debug_line`, `_pick_area`, ` _as_list`, ` _filter_pv_by_cap` gibi.

### `combiner.py` (opsiyonel)

- Varsa gelişmiş kombinasyon üretir (kısıtlar, bağımlılıklar, etki çakışmaları vb.).
- Yoksa `cli.py` içindeki **fallback** üretici basit ama deterministik kombinasyonlar üretir.

### `model.py`

- `EpcReport`, `BuildingShell`, `Systems` gibi basit veri sınıfları.
- `rep.meta` sözlüğünde ek alanlar (örn. `vent_note`, `dhw_volume_l`, `heating_cov_pct`, `pv_roof_m2` …) tutulur.

---

## Algoritma ve Varsayımlar

- **Paylar**: Isıtma/DHW/diğer payları (`default.yaml`) etkilerin dağıtımında kullanılır.
- **Etkiler**:
  - `effect_type="percent"` → ilgili pay üzerinde çarpanla azaltım (örn. ısıtma tarafında %25 düşüş).
  - `effect_type="absolute"` → toplam EPC’den doğrudan düşüm (PV gibi).
- **Birlikte Etkiler**: Yüzdesel etkiler **çoğul uygulamada çarpanlı** davranır (diminishing returns).
- **Koşullar**: `applies_if` ifadeleri ile (örn. `shell.walls in [...]`, `systems.ventilation not in [...]`).
- **Maliyet**: Katalogtaki `mid` maliyetler varsayılan gösterimdir.
- **Tasarruf**: `delta_kWh_m2 × area_m2 × price_eur_per_kwh × primary_to_final`

> **Uyarı:** Bu araç **tahmini** sonuç üretir. Gerçek EPC yazılımı ve saha verileri farklı sonuç verebilir.

---

## Sorun Giderme

- **`tesseract` komut bulunamadı**: Tesseract kurulu değil ya da PATH’e ekli değil. 64-bit kurulum yapın, `--list-langs` çalışmalı.
- **Dil hatası / bozuk OCR**: `--ocr always` ile deneyin; `nld` dil paketi kurulu olmalı. `extracted.txt`’yi gözden geçirip regex’leri genişletin.
- **`ModuleNotFoundError: epc_planner`**: Çalıştırma klasörünüz ve paket yapınız uyumlu olmalı. Gerekirse `pip install -e .` ile editable kurulum yapın veya proje kökünden çağırın.
- **Boş CSV**: Hedef çok iddialı olabilir veya filtreler fazla kısıtlayıcıdır (`--only-hit`, `--exclude`). `--near-miss`’i artırın veya `--only-hit`’i kaldırın.
- **Gerçekçi olmayan PV**: `--exclude P2..P8` kullanın ya da `cli.py`’de **çatı m² → kWp üst sınırı** filtresini etkinleştirin.

---

## Gerçekçilik ve Sınırlamalar

- **PV kapasitesi**: PDF’te “18 m² PV uygun” gibi üst sınırlar var. Katalogtaki P7/P8 (21–24 kWp) gerçekçi değil → **üst sınır filtresi** önerilir.
- **A seviyesi**: 500–600 kWh/(m²·y) başlangıçtan **≤100**’e inmek çoğu dosyada **tam kabuk + ısı pompası + LT + HRV + anlamlı PV** gerektirir ve yine de garanti değildir.
- **Maliyetler**: 2018 seviyeleri kaynaklı katalog varsayımlarıdır; piyasa koşullarına göre **kalibrasyon** gerekir.
- **Etki modelleri**: Basitleştirilmiş; gerçek hayatta ısı kaybı, ısı kazancı, kullanıcı davranışı vb. etkiler daha karmaşıktır.

---

## İyileştirme Fikirleri / Yol Haritası

1. **PV Kapasite Otomasyonu**: PDF’ten okunan **m² → kWp** dönüşümü ile katalog filtreleme (otomatik).
2. **Bölgeye Göre Maliyet Kalibrasyonu**: CSV’de ülke/bölge/yerel işçilik katsayıları.
3. **Gelişmiş combiner**: Bağımlılıklar, birbirini dışlayan önlemler, karmaşık kısıtlar, MIP/CP-SAT tabanlı optimizasyon.
4. **Daha iyi OCR**: PaddleOCR entegrasyonu, adaptif eşikleme, sayfa başına dil tespiti.
5. **PDF Şablonları**: Farklı EPC düzenleri için ek regex şablonları ve testleri.
6. **GUI/Web**: Terminal’siz kullanım; CSV yerine interaktif rapor ve grafikler.
7. **Testler ve CI**: Unit test, altın çıktı setleri, örnek PDF havuzu.
8. **Docker**: Tek komutla koşum (Tesseract ve diller dâhil).
9. **Loglama**: Ayrıntılı debug modları ve adım adım izleme.
10. **Çoklu hedef**: Birden fazla hedef etikete göre otomatik “en az işlemle in” sıralaması.

---

## Yasal Uyarı

Bu yazılım **tahmini** analiz sunar. EPC sertifikasyonu veya mühendislik raporu **yerine geçmez**. Saha koşulları, işçilik, ürün seçimi, mekânsal ve idari kısıtlar sonuçları ciddi biçimde etkileyebilir. Uygulama öncesi mutlaka uzman görüşü ve resmi hesaplama araçlarıyla doğrulama yapın.

---

### Hızlı Başlangıç (3 komut)

```bash
# 1) Sanal ortam (önerilir)
python -m venv .venv && .venv\Scripts\activate

# 2) Python bağımlılıkları
pip install PyPDF2 Pillow pytesseract pyyaml

# 3) Çalıştır
python -m epc_planner.cli --pdf ".\ornek_epc.pdf" --target D --limit 300 --data-dir ".\data" --ocr auto
```

İyi analizler! 🚀
