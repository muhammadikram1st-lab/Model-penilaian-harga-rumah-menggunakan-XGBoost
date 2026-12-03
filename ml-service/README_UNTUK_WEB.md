# AI Property Jakarta — ML Service (FastAPI)

Folder ini berisi mesin prediksi harga rumah DKI Jakarta berbasis **XGBoost + OSRM + Spatial KNN-10 + TreeSHAP** yang sudah siap dihubungkan ke aplikasi web (Laravel / Frontend).

## 1. Cara Menjalankan Server API

Pastikan Python 3.10+ sudah terinstall, lalu jalankan di terminal dari dalam folder `ml-service/`:

```powershell
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Buka dokumentasi interaktif (Swagger UI) di browser:
**`http://localhost:8000/docs`**

---

## 2. Daftar Endpoint API

| Method | Endpoint | Fungsi |
| :--- | :--- | :--- |
| `GET` | `/health` | Cek status server & performa model |
| `GET` | `/locations` | Ambil daftar 5 Kota & Kecamatan (untuk dropdown form web) |
| `POST` | `/predict` | Prediksi harga wajar rumah + rincian faktor TreeSHAP + jarak 12 fasilitas terdekat |

---

## 3. Contoh Request `POST /predict` (dari Web ke FastAPI)

```json
{
  "kota": "Jakarta Selatan",
  "kecamatan": "Tebet",
  "latitude": -6.2297,
  "longitude": 106.8582,
  "luas_tanah": 120,
  "luas_bangunan": 150,
  "kamar_tidur": 3,
  "kamar_mandi": 2,
  "daya_listrik": 2200,
  "garage_code": 1,
  "shm_code": 1,
  "lebar_jalan_code": 2,
  "jumlah_lantai": 2,
  "harga_penawaran_idr": 2800000000
}
```
*Catatan kode:*
* `garage_code`: `0` = Tidak ada, `1` = 1 mobil, `2` = 2+ mobil
* `shm_code`: `0` = Non-SHM / HGB, `1` = SHM
* `lebar_jalan_code`: `0` = Gang motor, `1` = 1 mobil, `2` = 2 mobil papasan
* `harga_penawaran_idr`: **opsional** (boleh `null` jika user tidak mengisi harga penjual)

---

## 4. Struktur Response JSON (untuk Ditampilkan di Web)

* `harga_dasar_jakarta_idr` $\rightarrow$ Patokan rata-rata DKI Jakarta untuk luas tanah tersebut (tampilkan di paling atas rincian SHAP).
* `estimasi_harga_idr` & `estimasi_harga_per_m2_idr` $\rightarrow$ Hasil estimasi harga wajar rumah.
* `rentang_wajar_idr` (`bawah`, `atas`) $\rightarrow$ Rentang harga wajar ($\pm 15\%$).
* `evaluasi_penawaran` $\rightarrow$ Selisih Rp, selisih %, dan status (`Undervalued`, `Fair Price`, `Overpriced`).
* `penjelasan_shap_lokal` $\rightarrow$ Daftar faktor (berbahasa manusia) beserta `arah` (`menaikkan`/`menurunkan`), `pengaruh_persen`, dan `estimasi_pengaruh_idr`.
* `fasilitas_terdekat` $\rightarrow$ Nama & jarak rute jalan OSRM (km) ke 12 kategori fasilitas terdekat.
