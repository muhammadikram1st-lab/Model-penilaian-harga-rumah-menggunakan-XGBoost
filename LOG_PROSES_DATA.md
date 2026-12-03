# LOG TAHAPAN PERSIAPAN DATA & ANALISIS BATASAN

Dokumen ini mencatat seluruh tahapan pengolahan data yang telah dilakukan pada proyek **Rancang Bangun Platform Smart Web untuk Prediksi Harga Rumah di Jakarta Menggunakan Algoritma Machine Learning dengan Integrasi Analisis Geospasial**, beserta batasan dan kekurangannya sebagai bahan dokumentasi laporan Capstone Project dan pegangan lanjutan.

---

## 1. Struktur Folder Saat Ini

```text
projectvaluasi/
├── LOG_PROSES_DATA.md                  # Catatan progres, batasan, & langkah lanjutan
└── dataset/
    ├── 01_clean_data.py                # Pembersihan & penggabungan data rumah
    ├── 02_fetch_osm_poi.py             # Penarikan koordinat POI dari OpenStreetMap
    ├── 03_merge_poi.py                 # Penggabungan POI OSM + Satu Data Jakarta
    ├── 04_enrich_poi_names.py          # Pelengkapan nama lokasi via Nominatim
    ├── raw/
    │   ├── datarawlamudi.csv           # Hasil scraping Lamudi (5.087 baris)
    │   ├── datarawrumah123.csv         # Hasil scraping Rumah123 (4.649 baris)
    │   ├── dataOSM/                    # Hasil tarikan OSM per kategori (11 CSV)
    │   └── *.xlsx                      # Data resmi dari Satu Data DKI Jakarta
    └── dataset_ready/
        ├── data_rumah_clean.csv        # Data rumah bersih (8.283 baris)
        └── data_poi_jakarta.csv        # Data POI gabungan bersih (11.267 titik)
```

---

## 2. Tahapan yang Sudah Dilakukan

### Tahap 1: Pengumpulan & Pembersihan Data Rumah (`01_clean_data.py`)
* **Sumber Data:** Hasil *web scraping* dari portal properti **Lamudi.co.id** (5.087 baris) dan **Rumah123.com** (4.649 baris), total **9.736 baris** data mentah.
* **Proses Pembersihan:**
  1. Menggabungkan kedua sumber data dan menyeragamkan tipe data numerik.
  2. Menghapus baris yang memiliki nilai kosong (*missing values*) pada atribut utama (`latitude`, `longitude`, `harga_idr`, `luas_tanah`, `luas_bangunan`, `kota`, `kecamatan`).
  3. Memfilter titik koordinat agar hanya berada di wilayah daratan DKI Jakarta (`latitude`: `-6.38` s/d `-6.08`, `longitude`: `106.68` s/d `106.98`).
  4. Memfilter nilai logis untuk membuang *outlier* ekstrem (`harga_idr`: Rp 150 juta – Rp 100 miliar; `luas_tanah` & `luas_bangunan`: 18 – 3.000 m²; kamar tidur/mandi: 1 – 20).
  5. Menghapus data duplikat berdasarkan kombinasi koordinat, luas tanah, luas bangunan, dan harga.
* **Hasil:** Tersimpan **`data_rumah_clean.csv`** sebanyak **8.283 baris** yang tersebar merata di 5 wilayah kota administratif DKI Jakarta:
  * Jakarta Selatan: **1.824** rumah
  * Jakarta Barat: **1.803** rumah
  * Jakarta Utara: **1.643** rumah
  * Jakarta Timur: **1.626** rumah
  * Jakarta Pusat: **1.387** rumah

### Tahap 2: Penarikan Data Fasilitas Umum dari OpenStreetMap (`02_fetch_osm_poi.py`)
* **Sumber Data:** Overpass API OpenStreetMap (dengan mekanisme multi-server cadangan) dan koordinat statis 2 bandara utama (Soekarno-Hatta & Halim Perdanakusuma).
* **Hasil:** Tersimpan 11 file CSV per kategori ke dalam `dataset/raw/dataOSM/` (total **14.794 titik** mentah):
  * `sekolah_kampus.csv`: **5.638** titik
  * `halte_transjakarta.csv`: **3.985** titik
  * `rumah_sakit.csv`: **2.281** titik
  * `sungai_danau.csv`: **1.073** titik
  * `spbu.csv`: **734** titik
  * `mall_pasar.csv`: **638** titik
  * `gerbang_tol.csv`: **306** titik
  * `stasiun_krl.csv`: **85** titik
  * `stasiun_lrt.csv`: **32** titik
  * `stasiun_mrt.csv`: **20** titik
  * `bandara.csv`: **2** titik

### Tahap 3: Penggabungan & Cleansing Data POI (`03_merge_poi.py`)
* **Sumber Data:** Gabungan `raw/dataOSM/*.csv` dengan data resmi **Satu Data DKI Jakarta (`satudata.jakarta.go.id`)**:
  * **Halte TransJakarta** & **Stasiun MRT**: menggunakan data resmi Satu Data Jakarta (menggantikan versi OSM yang banyak duplikat jalur/pintu masuk).
  * **Puskesmas** (44 titik resmi): digabungkan ke kategori `rumah_sakit`.
  * **Titik Rawan Banjir** (154 titik resmi): dinormalkan format koordinatnya dan ditambahkan sebagai kategori `titik_banjir`.
  * **Kategori lain** (`stasiun_krl`, `stasiun_lrt`, `gerbang_tol`, `sekolah_kampus`, `mall_pasar`, `sungai_danau`, `spbu`, `bandara`): tetap menggunakan data hasil tarikan OpenStreetMap.
* **Hasil:** Tersimpan **`data_poi_jakarta.csv`** sebanyak **11.267 titik POI** bersih dalam batas wilayah Jabodetabek tanpa duplikat koordinat, dengan rincian per kategori:
  * `sekolah_kampus`: **5.638** titik
  * `rumah_sakit`: **2.323** titik *(gabungan 2.281 OSM + 44 Puskesmas resmi setelah deduplikasi)*
  * `sungai_danau`: **1.073** titik
  * `spbu`: **734** titik
  * `mall_pasar`: **638** titik
  * `gerbang_tol`: **306** titik
  * `halte_transjakarta`: **269** titik *(versi resmi Satu Data Jakarta)*
  * `titik_banjir`: **154** titik *(versi resmi Satu Data Jakarta)*
  * `stasiun_krl`: **85** titik
  * `stasiun_lrt`: **32** titik
  * `stasiun_mrt`: **13** titik *(versi resmi Satu Data Jakarta)*
  * `bandara`: **2** titik

### Tahap 4: Pelengkapan Nama Lokasi POI (`04_enrich_poi_names.py`)
* **Proses:** Melakukan *reverse geocoding* menggunakan **Nominatim API** pada baris yang belum memiliki nama spesifik di OpenStreetMap (849 baris).
* **Hasil:** Berhasil melengkapi nama lokasi hingga **99,66%** dari total 11.267 baris (`0` duplikat koordinat; hanya tersisa 38 titik `sungai_danau` yang tidak teridentifikasi namanya oleh Nominatim).

### Tahap 5: Ekstraksi Jarak Rute Jalan OSRM & Kepadatan Multi-Radius (`05_extract_osrm_distances.py`)
* **Proses:**
  1. Menggunakan *pre-filter* Top-5 kandidat terdekat per kategori dari 12 kategori POI, lalu mengekstraksi **jarak rute jalan raya sebenarnya (`driving`)** menggunakan **OSRM Table API** untuk 2.646 titik koordinat unik rumah dan memetakannya kembali ke seluruh baris data rumah (`jarak_terdekat_<kategori>_km`).
  2. Menghitung **kepadatan fasilitas dalam radius 1 km, 3 km, dan 5 km** untuk seluruh 12 kategori POI (`jumlah_<kategori>_1km`, `3km`, `5km`).
* **Hasil:** Tersimpan **`dataset_finalnyafinalbanget.csv`** (70 kolom: atribut fisik + 12 jarak OSRM + 36 kepadatan radius).

### Tahap 6: Eksperimen Pemodelan XGBoost, GridSearchCV (5-Fold), & TreeSHAP (`ml-service/train_xgboost.py`)
* **Percobaan ke-1 (`percobaan_ke_1_2026-12-03_16-35-46`):**
  * **Konfigurasi:** Data 7.984 rumah (setelah filter IQR harga/m² per kecamatan), target `log1p(harga_idr)`, 5-Fold `GridSearchCV`.
  * **Parameter Terbaik:** `n_estimators=900`, `max_depth=6`, `learning_rate=0.03`, `min_child_weight=3`, `subsample=0.8`, `colsample_bytree=0.8`, `reg_alpha=0.1`, `reg_lambda=1.0`.
  * **Hasil Evaluasi:** $R^2$ (Skala Log) = **0,9159**, $R^2$ (Skala Rupiah) = **0,8341**, RMSE = **Rp 4,84 M**, MAE = **Rp 1,95 M**, MAPE = **24,49%**, Median Error (MdAPE) = **15,48%**.
  * **Temuan Analisis Error:** Pada distribusi kesalahan masih terdapat ~45 data dengan error $\ge 100\%$. Setelah diaudit pada kolom `judul`, ditemukan iklan non-rumah tapak jual beli yang ikut masuk dari portal (kost/kosan ~190 baris, lelang 68 baris, sewa/kontrak ~70 baris, kavling 47 baris, ruko 46 baris, apartemen 6 baris).
* **Percobaan ke-2 (`percobaan_ke_2_2026-12-03_17-06-03`):**
  * **Perbaikan yang Diterapkan:** (1) Pembersihan iklan non-rumah (`sewa`, `disewakan`, `kontrak`, `over kredit`, `lelang`, `kavling`, `ruko`, `apartemen`, `kost`, `kosan`) di `01_clean_data.py` sehingga tersisa **7.612 rumah jual murni**; (2) Mengubah target prediksi ke `log1p(harga_per_m2)` lalu dikali `luas_tanah` saat evaluasi; (3) Menambahkan fitur *Out-of-Fold Spatial Neighbor Price* (`knn10_mean_harga_m2` & `knn10_median_harga_m2` dari 10 rumah terdekat pada data latih).
  * **Hasil Evaluasi:** $R^2$ (Skala Log) = **0,9302**, $R^2$ (Skala Rupiah) = **0,8854** (+0,0513), RMSE = **Rp 4,44 M** (-Rp 401 Juta), MAE = **Rp 1,95 M**, MAPE = **22,35%** (-2,14%), Median Error (MdAPE) = **15,10%**.
* **Percobaan ke-3 & 4 (`percobaan_ke_3_2026-12-03_17-16-46`):**
  * **Konfigurasi:** Penambahan fitur `knn5_median_harga_m2` dan `jarak_rata2_knn5_km` + tambahan grafik skala log (`02b_actual_vs_predicted_log.png`).
  * **Hasil Evaluasi:** $R^2$ (Skala Log) = **0,9298**, $R^2$ (Skala Rupiah) = **0,8805**, RMSE = **Rp 4,53 M**, MAE = **Rp 1,98 M**, MAPE = **22,42%**, MdAPE = **15,23%** *(fitur `knn5` sedikit terlalu sensitif dibanding `knn10`)*.
* **Percobaan ke-5 — MODEL TERBAIK (`percobaan_ke_5_2026-12-03_17-50-39`):**
  * **Konfigurasi:** Kembali ke fitur terbaik Percobaan ke-2 (`knn10`) dengan fungsi objektif **`reg:absoluteerror` (L1 Loss)** untuk mengoptimalkan MAE & persentase error secara langsung.
  * **Hasil Evaluasi:** $R^2$ (Skala Log) = **0,9299**, $R^2$ (Skala Rupiah) = **0,8842**, RMSE = **Rp 4,46 M**, **MAE = Rp 1,948 M (terendah)**, **MAPE = 22,35% (terendah)**, dan **Median Error (MdAPE) = 14,82% (tembus di bawah 15%!)**.

---

## 3. Batasan dan Kekurangan dari Tahapan yang Sudah Dilakukan

1. **Harga Rumah Berbasis Harga Penawaran (*Listing Price*):**  
   Data harga pada `data_rumah_clean.csv` berasal dari harga penawaran penjual di portal properti daring (bukan harga transaksi akta jual beli resmi/PPAT), sehingga masih berpotensi mengandung selisih negosiasi pasar.
2. **Ketergantungan pada Akurasi Pin Koordinat Penjual:**  
   Titik `latitude` dan `longitude` rumah berasal dari lokasi yang dipasang oleh penjual/agen pada iklan, sehingga pada beberapa iklan bisa saja titiknya hanya mengarah ke pusat kelurahan/kecamatan, bukan tepat di depan rumah.
3. **Variasi Penamaan pada OpenStreetMap & Nominatim:**  
   * Pada proses *reverse geocoding* (Tahap 4), beberapa titik gerbang tol yang tidak memiliki nama di OSM terisi dengan nama jalan di sekitarnya (misalnya *Jalan Tol Lingkar Luar Jakarta* atau *Jalan Tahi Bonar Simatupang*), bukan nama resmi gerbang tolnya.
   * Masih terdapat 38 titik `sungai_danau` yang tidak memiliki nama spesifik di OSM maupun Nominatim.
   * Pada kategori seperti `spbu` atau `rumah_sakit`, terdapat banyak lokasi berbeda dengan nama yang sama (misal: *Pertamina*, *Posyandu*), namun koordinatnya sudah dipastikan berbeda (`0` duplikat koordinat).
4. **Data Satu Data Jakarta yang Tidak Digunakan:**  
   Beberapa file dari Satu Data Jakarta tidak dimasukkan ke `data_poi_jakarta.csv` karena tidak memiliki koordinat (*panjang/lebar sungai*, *SPBU*, *SPKLU*) atau menggunakan format koordinat UTM lama tahun 2014 (*tabel danau/waduk/situ*), namun kebutuhannya sudah digantikan oleh data OpenStreetMap yang lebih baru dan lengkap.
5. **Cakupan Fitur yang Belum Dihitung:**  
   Saat ini `data_rumah_clean.csv` baru memiliki fitur fisik bangunan dan koordinat rumah; jarak rute jalan raya sebenarnya menuju seluruh kategori POI (`OSRM`) belum diekstraksi.

---

## 4. Langkah Selanjutnya (To-Do)

1. **Langkah 3 — Ekstraksi Jarak Rute Jalan (OSRM):**  
   Menghitung jarak rute jalan terpendek dari masing-masing 8.283 rumah ke tiap kategori fasilitas di `data_poi_jakarta.csv` menggunakan **OSRM** $\rightarrow$ menghasilkan dataset final siap latih (`dataset_final_osrm.csv`).
2. **Langkah 4 — Pelatihan & Evaluasi Model (`XGBoost` + `GridSearchCV` + `TreeSHAP`):**  
   Melatih model regresi, optimasi *hyperparameter*, mengevaluasi metrik ($R^2 > 0,75$, MAPE $< 15\%$), dan menyimpan model terlatih.
3. **Langkah 5 — Pengembangan Aplikasi Web (`FastAPI` + `Laravel` + `MySQL` + `Tailwind` + `Leaflet.js`):**  
   Membangun *AI Service* FastAPI, mengimpor POI ke MySQL, dan membangun antarmuka web interaktif.
