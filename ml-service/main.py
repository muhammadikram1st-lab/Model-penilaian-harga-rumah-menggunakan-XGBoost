import os
import json
import math
import time
import joblib
import requests
import numpy as np
import pandas as pd
import shap
from typing import Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sklearn.neighbors import BallTree

# ==========================================
# 1. INISIALISASI PATH & ARTEFAK MODEL
# ==========================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LATEST_DIR = os.path.join(BASE_DIR, "artifacts", "latest")
POI_PATH = os.path.join(LATEST_DIR, "data_poi_jakarta.csv")

MODEL_PATH = os.path.join(LATEST_DIR, "best_xgb_pipeline.joblib")
META_PATH = os.path.join(LATEST_DIR, "model_metadata.json")
KNN_REF_PATH = os.path.join(LATEST_DIR, "spatial_knn_reference.csv")

OSRM_TABLE_URL = "http://router.project-osrm.org/table/v1/driving/{coords}?sources=0&annotations=distance"
TOP_K_OSRM = 5
RADII_KM = [1, 3, 5]
K_NEIGHBORS = 10

print("Memuat model XGBoost, TreeSHAP, Spatial KNN, dan data POI...")
pipeline = joblib.load(MODEL_PATH)
with open(META_PATH, "r", encoding="utf-8") as f:
    meta = json.load(f)

preprocessor = pipeline.named_steps["preprocessor"]
xgb_model = pipeline.named_steps["model"]
feature_names = [n.replace("num__", "").replace("cat__", "") for n in preprocessor.get_feature_names_out()]
shap_explainer = shap.TreeExplainer(xgb_model)

# Referensi Spatial KNN-10
df_knn = pd.read_csv(KNN_REF_PATH)
knn_tree = BallTree(np.radians(df_knn[["latitude", "longitude"]].values), metric="haversine")
knn_m2_vals = df_knn["harga_per_m2"].values

# Referensi POI Jakarta (11.267 titik)
df_poi = pd.read_csv(POI_PATH)
poi_categories = sorted(df_poi["kategori"].unique())
poi_arrays = {}
for cat in poi_categories:
    sub = df_poi[df_poi["kategori"] == cat].reset_index(drop=True)
    poi_arrays[cat] = {
        "lat": sub["latitude"].values,
        "lon": sub["longitude"].values,
        "lat_rad": np.radians(sub["latitude"].values),
        "lon_rad": np.radians(sub["longitude"].values),
        "nama": sub["nama"].astype(str).values,
    }

print(f"AI Service siap! Model: Percobaan ke-{meta.get('percobaan_ke')} | R² Rupiah: {meta['metrics']['r2_idr']}")

# ==========================================
# 2. SETUP FASTAPI & CORS
# ==========================================
app = FastAPI(
    title="AI Property Jakarta - Valuation API",
    description="RESTful API prediksi harga wajar rumah di DKI Jakarta menggunakan XGBoost, OSRM, Spatial KNN, dan TreeSHAP.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==========================================
# 3. SKEMA REQUEST (KONTRAK JSON)
# ==========================================
class PropertyInput(BaseModel):
    kota: str = Field(..., example="Jakarta Selatan")
    kecamatan: str = Field(..., example="Tebet")
    latitude: float = Field(..., ge=-6.45, le=-6.05, example=-6.2297)
    longitude: float = Field(..., ge=106.55, le=107.05, example=106.8582)
    luas_tanah: float = Field(..., gt=10, le=5000, example=120)
    luas_bangunan: float = Field(..., gt=10, le=5000, example=150)
    kamar_tidur: int = Field(..., ge=1, le=20, example=3)
    kamar_mandi: int = Field(..., ge=1, le=20, example=2)
    daya_listrik: int = Field(..., ge=450, le=66000, example=2200)
    garage_code: int = Field(..., ge=0, le=2, description="0=Tidak ada, 1=1 mobil, 2=2+ mobil", example=1)
    shm_code: int = Field(..., ge=0, le=1, description="0=Non-SHM/HGB, 1=SHM", example=1)
    lebar_jalan_code: int = Field(..., ge=0, le=2, description="0=Gang motor, 1=1 mobil, 2=2 mobil papasan", example=2)
    jumlah_lantai: int = Field(..., ge=1, le=6, example=2)
    harga_penawaran_idr: Optional[float] = Field(None, gt=0, description="Opsional: harga dari penjual untuk dicek kewajarannya", example=2800000000)

# ==========================================
# 4. FUNGSI EKSTRAKSI GEOSPASIAL REAL-TIME
# ==========================================
def extract_geospatial_features(lat: float, lon: float):
    h_lat_rad = math.radians(lat)
    h_lon_rad = math.radians(lon)

    features = {}
    nearest_info = {}
    dest_coords = []
    cat_slices = {}
    fallback = {}

    for cat in poi_categories:
        arr = poi_arrays[cat]
        dlat = arr["lat_rad"] - h_lat_rad
        dlon = arr["lon_rad"] - h_lon_rad
        a = np.sin(dlat / 2.0) ** 2 + math.cos(h_lat_rad) * np.cos(arr["lat_rad"]) * np.sin(dlon / 2.0) ** 2
        dist_km = 2.0 * 6371.0 * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))

        # Kepadatan radius 1km, 3km, 5km
        for r in RADII_KM:
            features[f"jumlah_{cat}_{r}km"] = int((dist_km <= r).sum())

        # Top-5 kandidat untuk OSRM
        k = min(TOP_K_OSRM, len(dist_km))
        top_idx = np.argpartition(dist_km, k - 1)[:k]
        top_idx = top_idx[np.argsort(dist_km[top_idx])]

        start_i = len(dest_coords) + 1
        for i in top_idx:
            dest_coords.append(f"{arr['lon'][i]},{arr['lat'][i]}")
        cat_slices[cat] = (start_i, start_i + k, top_idx)
        fallback[cat] = (round(float(dist_km[top_idx[0]]) * 1.25, 3), str(arr["nama"][top_idx[0]]))

    # 1 request OSRM Table API untuk semua 12 kategori
    osrm_used = False
    url = OSRM_TABLE_URL.format(coords=";".join([f"{lon},{lat}"] + dest_coords))
    try:
        resp = requests.get(url, timeout=10)
        if resp.status_code == 200:
            distances = resp.json().get("distances", [[]])[0]
            if len(distances) == len(dest_coords) + 1:
                for cat in poi_categories:
                    s, e, top_idx = cat_slices[cat]
                    seg = distances[s:e]
                    valid = [(d, pos) for pos, d in enumerate(seg) if d is not None]
                    if valid:
                        best_m, best_pos = min(valid, key=lambda x: x[0])
                        best_km = round(best_m / 1000.0, 3)
                        best_name = str(poi_arrays[cat]["nama"][top_idx[best_pos]])
                    else:
                        best_km, best_name = fallback[cat]
                    features[f"jarak_terdekat_{cat}_km"] = best_km
                    nearest_info[cat] = {"nama": best_name, "jarak_km": best_km}
                osrm_used = True
    except Exception:
        pass

    if not osrm_used:
        for cat in poi_categories:
            best_km, best_name = fallback[cat]
            features[f"jarak_terdekat_{cat}_km"] = best_km
            nearest_info[cat] = {"nama": best_name, "jarak_km": best_km}

    return features, nearest_info, osrm_used

# ==========================================
# 5. ENDPOINTS API
# ==========================================
@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "model_run": meta.get("run_id"),
        "percobaan_ke": meta.get("percobaan_ke"),
        "metrics": meta.get("metrics"),
    }

@app.get("/locations")
def get_locations():
    return {
        "kota": ["Jakarta Pusat", "Jakarta Utara", "Jakarta Barat", "Jakarta Selatan", "Jakarta Timur"],
        "kecamatan": sorted(list(meta.get("kecamatan_median_m2", {}).keys())),
    }

@app.post("/predict")
def predict_property(data: PropertyInput):
    t0 = time.time()

    # 1. Ekstraksi fitur OSRM & radius
    geo_feats, nearest_info, osrm_used = extract_geospatial_features(data.latitude, data.longitude)

    # 2. Fitur Spatial KNN-10
    pt_rad = np.radians([[data.latitude, data.longitude]])
    _, idx_nbr = knn_tree.query(pt_rad, k=K_NEIGHBORS)
    nbr_m2 = knn_m2_vals[idx_nbr[0]]
    knn10_mean = float(nbr_m2.mean())
    knn10_median = float(np.median(nbr_m2))

    # 3. Median harga/m2 per kecamatan
    kec_map = meta.get("kecamatan_median_m2", {})
    median_kec = float(kec_map.get(data.kecamatan, meta.get("global_median_m2", 20_000_000)))

    # 4. Susun DataFrame 1 baris sesuai urutan fitur saat training
    row = {
        "kota": data.kota,
        "kecamatan": data.kecamatan,
        "luas_tanah": data.luas_tanah,
        "luas_bangunan": data.luas_bangunan,
        "log_lt": float(np.log1p(data.luas_tanah)),
        "log_lb": float(np.log1p(data.luas_bangunan)),
        "rasio_lb_lt": float(np.clip(data.luas_bangunan / data.luas_tanah, 0.1, 5.0)),
        "total_ruangan": int(data.kamar_tidur + data.kamar_mandi),
        "kamar_tidur": data.kamar_tidur,
        "kamar_mandi": data.kamar_mandi,
        "daya_listrik": data.daya_listrik,
        "garage_code": data.garage_code,
        "shm_code": data.shm_code,
        "lebar_jalan_code": data.lebar_jalan_code,
        "jumlah_lantai": data.jumlah_lantai,
        "latitude": data.latitude,
        "longitude": data.longitude,
        "median_harga_m2_kec": median_kec,
        "knn10_mean_harga_m2": knn10_mean,
        "knn10_median_harga_m2": knn10_median,
        **geo_feats,
    }

    ordered_cols = meta["cat_features"] + meta["num_features"]
    df_input = pd.DataFrame([row])[ordered_cols]

    # 5. Prediksi XGBoost (log harga/m2 -> Rupiah asli)
    X_enc = preprocessor.transform(df_input)
    pred_log_m2 = float(xgb_model.predict(X_enc)[0])
    pred_m2 = float(np.expm1(pred_log_m2))
    pred_idr = round(pred_m2 * data.luas_tanah)

    rentang_bawah = round(pred_idr * 0.85)
    rentang_atas = round(pred_idr * 1.15)

    # 6. Status kewajaran (opsional jika harga penawaran penjual diisi)
    evaluasi_penawaran = None
    if data.harga_penawaran_idr:
        selisih_idr = round(data.harga_penawaran_idr - pred_idr)
        selisih_pct = round(((data.harga_penawaran_idr - pred_idr) / pred_idr) * 100, 2)
        if selisih_pct < -10:
            status = "Undervalued (Di Bawah Harga Pasar)"
        elif selisih_pct > 10:
            status = "Overpriced (Di Atas Harga Pasar)"
        else:
            status = "Fair Price (Harga Wajar)"
        evaluasi_penawaran = {
            "harga_penawaran_idr": round(data.harga_penawaran_idr),
            "selisih_idr": selisih_idr,
            "selisih_persen": selisih_pct,
            "status": status,
        }

    # 7. Penjelasan Lokal TreeSHAP (dikelompokkan ke faktor yang ramah dibaca user + nominal Rupiah)
    base_val_log = float(np.array(shap_explainer.expected_value).reshape(-1)[0])
    harga_dasar_jakarta_idr = round(float(np.expm1(base_val_log)) * data.luas_tanah)
    shap_vals = shap_explainer.shap_values(X_enc)[0]

    def map_group(fname: str) -> str:
        if fname in ("luas_tanah", "luas_bangunan", "log_lt", "log_lb", "rasio_lb_lt"):
            return "Luas Tanah & Bangunan"
        if fname in ("median_harga_m2_kec", "knn10_mean_harga_m2", "knn10_median_harga_m2", "latitude", "longitude") or fname.startswith(("kota_", "kecamatan_")):
            return "Lokasi & Pasaran Kawasan"
        if fname in ("kamar_tidur", "kamar_mandi", "total_ruangan"):
            return "Jumlah Kamar Tidur & Mandi"
        if fname == "jumlah_lantai":
            return "Jumlah Lantai"
        if fname == "garage_code":
            return "Kapasitas Garasi"
        if fname == "shm_code":
            return "Status Sertifikat (SHM)"
        if fname == "lebar_jalan_code":
            return "Lebar Akses Jalan"
        if fname == "daya_listrik":
            return "Daya Listrik"
        if "stasiun_mrt" in fname:
            return "Akses Stasiun MRT"
        if "stasiun_lrt" in fname:
            return "Akses Stasiun LRT"
        if "stasiun_krl" in fname:
            return "Akses Stasiun KRL"
        if "halte_transjakarta" in fname:
            return "Akses Halte TransJakarta"
        if "gerbang_tol" in fname:
            return "Akses Gerbang Tol"
        if "titik_banjir" in fname:
            return "Kedekatan Titik Rawan Banjir"
        if "sungai_danau" in fname:
            return "Kedekatan Sungai/Danau"
        if "sekolah_kampus" in fname:
            return "Akses Sekolah & Kampus"
        if "rumah_sakit" in fname:
            return "Akses Rumah Sakit & Faskes"
        if "mall_pasar" in fname:
            return "Akses Mall & Pasar"
        if "spbu" in fname:
            return "Akses SPBU"
        if "bandara" in fname:
            return "Akses Bandara"
        return fname

    grouped_shap = {}
    for i, val in enumerate(shap_vals):
        grp = map_group(feature_names[i])
        grouped_shap[grp] = grouped_shap.get(grp, 0.0) + float(val)

    # Urutkan dari dampak absolut terbesar ke terkecil (semua faktor tampil!)
    sorted_groups = sorted(grouped_shap.items(), key=lambda x: abs(x[1]), reverse=True)
    penjelasan_shap = []
    for grp, val_log in sorted_groups:
        pengaruh_pct = round((math.exp(val_log) - 1.0) * 100, 2)
        pengaruh_idr = round(pred_idr * (1.0 - math.exp(-val_log)))
        penjelasan_shap.append({
            "faktor": grp,
            "arah": "menaikkan" if val_log >= 0 else "menurunkan",
            "pengaruh_persen": pengaruh_pct,
            "estimasi_pengaruh_idr": pengaruh_idr,
            "nilai_shap_log": round(val_log, 4),
        })

    return {
        "harga_dasar_jakarta_idr": harga_dasar_jakarta_idr,
        "estimasi_harga_idr": pred_idr,
        "estimasi_harga_per_m2_idr": round(pred_m2),
        "rentang_wajar_idr": {
            "bawah": rentang_bawah,
            "atas": rentang_atas,
        },
        "evaluasi_penawaran": evaluasi_penawaran,
        "penjelasan_shap_lokal": penjelasan_shap,
        "fasilitas_terdekat": nearest_info,
        "info_teknis": {
            "osrm_aktif": osrm_used,
            "waktu_proses_detik": round(time.time() - t0, 3),
            "model_run": meta.get("run_id"),
        },
    }
