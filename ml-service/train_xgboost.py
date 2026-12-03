import os
import json
import shutil
import joblib
from datetime import datetime
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from sklearn.model_selection import train_test_split, GridSearchCV
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder
from sklearn.pipeline import Pipeline
from sklearn.neighbors import BallTree
from sklearn.metrics import r2_score, mean_squared_error, mean_absolute_error, mean_absolute_percentage_error
from xgboost import XGBRegressor
import shap

# ==========================================
# 1. KONFIGURASI PATH (AUTO-NOMOR PERCOBAAN + TANGGAL & JAM)
# ==========================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(BASE_DIR, "..", "dataset", "dataset_ready", "dataset_finalnyafinalbanget.csv")
ARTIFACTS_ROOT = os.path.join(BASE_DIR, "artifacts")
LATEST_DIR = os.path.join(ARTIFACTS_ROOT, "latest")
os.makedirs(ARTIFACTS_ROOT, exist_ok=True)
os.makedirs(LATEST_DIR, exist_ok=True)

existing_runs = [
    d for d in os.listdir(ARTIFACTS_ROOT)
    if os.path.isdir(os.path.join(ARTIFACTS_ROOT, d)) and d.startswith("percobaan_ke_")
]
run_num = len(existing_runs) + 1
now = datetime.now()
waktu_folder = now.strftime("%Y-%m-%d_%H-%M-%S")
waktu_label = now.strftime("%d-%m-%Y %H:%M:%S WIB")

RUN_ID = f"percobaan_ke_{run_num}_{waktu_folder}"
RUN_LABEL = f"Percobaan ke-{run_num} | {waktu_label}"
RUN_DIR = os.path.join(ARTIFACTS_ROOT, RUN_ID)
os.makedirs(RUN_DIR, exist_ok=True)

print(f"=== MEMULAI {RUN_LABEL} ===")
print(f"Output akan disimpan di: {RUN_DIR}")

# ==========================================
# 2. LOAD & FILTER OUTLIER HARGA PER M2 (IQR PER KECAMATAN)
# ==========================================
df = pd.read_csv(DATA_PATH)
print(f"Total data awal: {len(df)} baris")

df["harga_per_m2"] = df["harga_idr"] / df["luas_tanah"]
df = df[(df["harga_per_m2"] >= 3_000_000) & (df["harga_per_m2"] <= 150_000_000)].copy()

def filter_iqr_group(g):
    if len(g) < 10:
        return g
    q1 = g["harga_per_m2"].quantile(0.25)
    q3 = g["harga_per_m2"].quantile(0.75)
    iqr = q3 - q1
    low = max(3_000_000, q1 - 1.5 * iqr)
    high = q3 + 1.5 * iqr
    return g[(g["harga_per_m2"] >= low) & (g["harga_per_m2"] <= high)]

df = df.groupby("kecamatan", group_keys=False).apply(filter_iqr_group).reset_index(drop=True)
print(f"Setelah filter outlier IQR per kecamatan: {len(df)} baris")

# Fitur turunan fisik
df["rasio_lb_lt"] = (df["luas_bangunan"] / df["luas_tanah"]).clip(0.1, 5.0)
df["total_ruangan"] = df["kamar_tidur"] + df["kamar_mandi"]
df["log_lt"] = np.log1p(df["luas_tanah"])
df["log_lb"] = np.log1p(df["luas_bangunan"])

# ==========================================
# 3. SELEKSI FITUR & SPLIT 80:20
# ==========================================
cat_features = ["kota", "kecamatan"]
phys_features = [
    "luas_tanah", "luas_bangunan", "log_lt", "log_lb",
    "rasio_lb_lt", "total_ruangan",
    "kamar_tidur", "kamar_mandi", "daya_listrik",
    "garage_code", "shm_code", "lebar_jalan_code", "jumlah_lantai",
    "latitude", "longitude",
]
osrm_features = sorted([c for c in df.columns if c.startswith("jarak_terdekat_")])
radius_features = sorted([c for c in df.columns if c.startswith("jumlah_") and c.endswith("km")])

num_features = phys_features + osrm_features + radius_features
all_features = cat_features + num_features

df = df.dropna(subset=all_features + ["harga_idr"]).copy()
train_df, test_df = train_test_split(df, test_size=0.2, random_state=42)
train_df = train_df.copy().reset_index(drop=True)
test_df = test_df.copy().reset_index(drop=True)

# 3a. Target encoding median harga/m2 per kecamatan (khusus dari train_df)
global_median_m2 = train_df["harga_per_m2"].median()
kec_median_m2 = train_df.groupby("kecamatan")["harga_per_m2"].median().to_dict()
train_df["median_harga_m2_kec"] = train_df["kecamatan"].map(kec_median_m2).fillna(global_median_m2)
test_df["median_harga_m2_kec"] = test_df["kecamatan"].map(kec_median_m2).fillna(global_median_m2)

# 3b. Fitur Spatial Neighbors: Rata-rata & Median harga/m2 dari 10 rumah tetangga terdekat (tanpa data leakage!)
K_NEIGHBORS = 10
train_coords_rad = np.radians(train_df[["latitude", "longitude"]].values)
test_coords_rad = np.radians(test_df[["latitude", "longitude"]].values)
train_m2_vals = train_df["harga_per_m2"].values

tree = BallTree(train_coords_rad, metric="haversine")

# Untuk train_df: cari K+1 tetangga lalu buang indeks dirinya sendiri (indeks ke-0) -> Leave-One-Out
_, idx_tr = tree.query(train_coords_rad, k=K_NEIGHBORS + 1)
nbr_m2_tr = train_m2_vals[idx_tr[:, 1:]]
train_df["knn10_mean_harga_m2"] = nbr_m2_tr.mean(axis=1)
train_df["knn10_median_harga_m2"] = np.median(nbr_m2_tr, axis=1)

# Untuk test_df: cari K tetangga terdekat dari train_df
_, idx_te = tree.query(test_coords_rad, k=K_NEIGHBORS)
nbr_m2_te = train_m2_vals[idx_te]
test_df["knn10_mean_harga_m2"] = nbr_m2_te.mean(axis=1)
test_df["knn10_median_harga_m2"] = np.median(nbr_m2_te, axis=1)

num_features = num_features + ["median_harga_m2_kec", "knn10_mean_harga_m2", "knn10_median_harga_m2"]
all_features = cat_features + num_features

X_train = train_df[all_features]
# Target: log(harga_per_m2) agar skala prediksi lebih seragam dari rumah kecil sampai mansion
y_train_log_m2 = np.log1p(train_df["harga_per_m2"].values)

X_test = test_df[all_features]
y_test_log_m2 = np.log1p(test_df["harga_per_m2"].values)
y_test_idr = test_df["harga_idr"].values
test_lt = test_df["luas_tanah"].values

print(f"Jumlah fitur total: {len(all_features)} ({len(cat_features)} kategorikal, {len(num_features)} numerik)")
print(f"Data Latih: {len(X_train)} | Data Uji: {len(X_test)}")

# ==========================================
# 4. PREPROCESSING & GRIDSEARCHCV (5-FOLD CV)
# ==========================================
preprocessor = ColumnTransformer(
    transformers=[
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cat_features),
        ("num", "passthrough", num_features),
    ]
)

X_train_enc = preprocessor.fit_transform(X_train)
X_test_enc = preprocessor.transform(X_test)
feature_names = [n.replace("num__", "").replace("cat__", "") for n in preprocessor.get_feature_names_out()]

param_grid = {
    "n_estimators": [900, 1200],
    "max_depth": [6, 8],
    "learning_rate": [0.02, 0.03],
    "min_child_weight": [3],
    "subsample": [0.8],
    "colsample_bytree": [0.8],
    "reg_alpha": [0.1, 1.0],
    "reg_lambda": [1.0],
}

print("\nMemulai Hyperparameter Tuning (GridSearchCV 5-Fold - L1 Absolute Error)...")
base_xgb = XGBRegressor(
    objective="reg:absoluteerror",
    random_state=42,
    n_jobs=-1,
    tree_method="hist",
)

grid_search = GridSearchCV(
    estimator=base_xgb,
    param_grid=param_grid,
    cv=5,
    scoring="neg_mean_absolute_error",
    verbose=3,
    n_jobs=1,
)
grid_search.fit(X_train_enc, y_train_log_m2)

best_params = grid_search.best_params_
print("\n=== PARAMETER TERBAIK ===")
for k, v in best_params.items():
    print(f"  {k}: {v}")

# ==========================================
# 5. LATIH ULANG MODEL TERBAIK DENGAN LOG PER 50 ROUND
# ==========================================
print("\n=== PROSES TRAINING MODEL TERBAIK (PER 50 BOOSTING ROUNDS) ===")
final_xgb = XGBRegressor(
    objective="reg:absoluteerror",
    eval_metric="mae",
    random_state=42,
    n_jobs=-1,
    tree_method="hist",
    **best_params,
)
final_xgb.fit(
    X_train_enc,
    y_train_log_m2,
    eval_set=[(X_train_enc, y_train_log_m2), (X_test_enc, y_test_log_m2)],
    verbose=50,
)
evals_result = final_xgb.evals_result()

final_pipeline = Pipeline([
    ("preprocessor", preprocessor),
    ("model", final_xgb),
])

# ==========================================
# 6. EVALUASI MODEL PADA DATA UJI (RUPIAH ASLI)
# ==========================================
y_pred_log_m2 = final_xgb.predict(X_test_enc)
y_pred_m2 = np.expm1(y_pred_log_m2)
y_pred_idr = y_pred_m2 * test_lt

r2_log = r2_score(np.log1p(y_test_idr), np.log1p(y_pred_idr))
r2_idr = r2_score(y_test_idr, y_pred_idr)
rmse_idr = np.sqrt(mean_squared_error(y_test_idr, y_pred_idr))
mae_idr = mean_absolute_error(y_test_idr, y_pred_idr)
mape_pct = mean_absolute_percentage_error(y_test_idr, y_pred_idr) * 100
median_ape = np.median(np.abs((y_test_idr - y_pred_idr) / y_test_idr)) * 100

print("\n=== HASIL EVALUASI DATA UJI ===")
print(f"R-Squared (Skala Log)   : {r2_log:.4f}")
print(f"R-Squared (Skala Rupiah): {r2_idr:.4f}")
print(f"RMSE                    : Rp {rmse_idr:,.0f}")
print(f"MAE                     : Rp {mae_idr:,.0f}")
print(f"MAPE (Mean)             : {mape_pct:.2f}%")
print(f"MdAPE (Median Error)    : {median_ape:.2f}%")

# ==========================================
# 7. INTERPRETASI GLOBAL DENGAN TREESHAP (SEMUA FITUR)
# ==========================================
print("\nMenghitung nilai kontribusi fitur dengan TreeSHAP...")
sample_size = min(300, len(X_test_enc))
X_sample = X_test_enc[:sample_size]
explainer = shap.TreeExplainer(final_xgb)
shap_values = explainer.shap_values(X_sample)

mean_abs_shap = np.abs(shap_values).mean(axis=0)
all_idx = np.argsort(mean_abs_shap)[::-1]
nonzero_idx = [i for i in all_idx if mean_abs_shap[i] > 0]

shap_df = pd.DataFrame({
    "peringkat": range(1, len(all_idx) + 1),
    "fitur": [feature_names[i] for i in all_idx],
    "mean_abs_shap": [round(float(mean_abs_shap[i]), 6) for i in all_idx],
})
shap_csv_path = os.path.join(RUN_DIR, "shap_all_features.csv")
shap_df.to_csv(shap_csv_path, index=False)
print(f"Total fitur berpengaruh (SHAP > 0): {len(nonzero_idx)} dari {len(all_idx)} fitur")

# ==========================================
# 8. SIMPAN MODEL, REFERENSI SPATIAL KNN, & METADATA
# ==========================================
model_path = os.path.join(RUN_DIR, "best_xgb_pipeline.joblib")
joblib.dump(final_pipeline, model_path)
shutil.copyfile(model_path, os.path.join(LATEST_DIR, "best_xgb_pipeline.joblib"))

# Simpan data referensi lat/lon + harga_per_m2 dari train_df agar FastAPI bisa menghitung KNN-10
ref_knn_path = os.path.join(RUN_DIR, "spatial_knn_reference.csv")
train_df[["latitude", "longitude", "harga_per_m2"]].to_csv(ref_knn_path, index=False)
shutil.copyfile(ref_knn_path, os.path.join(LATEST_DIR, "spatial_knn_reference.csv"))

meta = {
    "percobaan_ke": run_num,
    "tanggal_jam": waktu_label,
    "run_id": RUN_ID,
    "target_mode": "log1p_harga_per_m2",
    "total_rows_used": int(len(df)),
    "train_rows": int(len(X_train)),
    "test_rows": int(len(X_test)),
    "best_params": best_params,
    "kecamatan_median_m2": kec_median_m2,
    "global_median_m2": float(global_median_m2),
    "metrics": {
        "r2_log": round(float(r2_log), 4),
        "r2_idr": round(float(r2_idr), 4),
        "rmse_idr": round(float(rmse_idr), 0),
        "mae_idr": round(float(mae_idr), 0),
        "mape_pct": round(float(mape_pct), 2),
        "median_ape_pct": round(float(median_ape), 2),
    },
    "cat_features": cat_features,
    "num_features": num_features,
}
meta_path = os.path.join(RUN_DIR, "model_metadata.json")
with open(meta_path, "w", encoding="utf-8") as f:
    json.dump(meta, f, indent=2)
shutil.copyfile(meta_path, os.path.join(LATEST_DIR, "model_metadata.json"))

# Catat ringkasan ke riwayat_percobaan.csv
log_csv = os.path.join(ARTIFACTS_ROOT, "riwayat_percobaan.csv")
row_log = pd.DataFrame([{
    "percobaan_ke": run_num,
    "tanggal_jam": waktu_label,
    "jumlah_data": len(df),
    "r2_log": round(float(r2_log), 4),
    "r2_idr": round(float(r2_idr), 4),
    "rmse_idr": round(float(rmse_idr), 0),
    "mae_idr": round(float(mae_idr), 0),
    "mape_pct": round(float(mape_pct), 2),
    "median_ape_pct": round(float(median_ape), 2),
    "folder": RUN_ID,
}])
if os.path.exists(log_csv):
    pd.concat([pd.read_csv(log_csv), row_log], ignore_index=True).to_csv(log_csv, index=False)
else:
    row_log.to_csv(log_csv, index=False)

# ==========================================
# 9. SIMPAN GRAFIK EVALUASI + MULTI-HALAMAN SHAP + POP-UP
# ==========================================
fig1, ax1 = plt.subplots(figsize=(8, 5))
train_rmse_hist = evals_result["validation_0"]["mae"]
val_rmse_hist = evals_result["validation_1"]["mae"]
rounds = range(1, len(train_rmse_hist) + 1)
ax1.plot(rounds, train_rmse_hist, label="Train MAE (Log Harga/m²)", linewidth=2)
ax1.plot(rounds, val_rmse_hist, label="Validation MAE (Log Harga/m²)", linewidth=2)
ax1.set_title(f"Learning Curve XGBoost (L1 Loss)\n({RUN_LABEL})")
ax1.set_xlabel("Boosting Rounds (Jumlah Pohon)")
ax1.set_ylabel("MAE (Skala Log Harga/m²)")
ax1.legend()
ax1.grid(True, alpha=0.3)
fig1.tight_layout()
fig1.savefig(os.path.join(RUN_DIR, "01_learning_curve.png"), dpi=200)

fig2, ax2 = plt.subplots(figsize=(8, 6))
ax2.scatter(y_test_idr / 1e9, y_pred_idr / 1e9, alpha=0.4, s=18, color="#0d9488", label="Data Uji")
max_val = min(np.percentile(y_test_idr / 1e9, 99), 60)
ax2.plot([0, max_val], [0, max_val], "r--", linewidth=2, label="Garis Ideal (y = x)")
ax2.set_xlim(0, max_val)
ax2.set_ylim(0, max_val)
ax2.set_title(f"Aktual vs Prediksi (R² = {r2_idr:.4f} | MAPE = {mape_pct:.2f}%)\n({RUN_LABEL})")
ax2.set_xlabel("Harga Aktual (Miliar Rupiah)")
ax2.set_ylabel("Harga Prediksi XGBoost (Miliar Rupiah)")
ax2.legend()
ax2.grid(True, alpha=0.3)
fig2.tight_layout()
fig2.savefig(os.path.join(RUN_DIR, "02_actual_vs_predicted.png"), dpi=200)

# Grafik 2b: Actual vs Predicted (Skala Log)
fig2b, ax2b = plt.subplots(figsize=(8, 6))
y_test_log_idr = np.log1p(y_test_idr)
y_pred_log_idr = np.log1p(y_pred_idr)
ax2b.scatter(y_test_log_idr, y_pred_log_idr, alpha=0.4, s=18, color="#7c3aed", label="Data Uji (Skala Log)")
min_l = min(y_test_log_idr.min(), y_pred_log_idr.min())
max_l = max(y_test_log_idr.max(), y_pred_log_idr.max())
ax2b.plot([min_l, max_l], [min_l, max_l], "r--", linewidth=2, label="Garis Ideal (y = x)")
ax2b.set_title(f"Aktual vs Prediksi Skala Log (R² Log = {r2_log:.4f})\n({RUN_LABEL})")
ax2b.set_xlabel("Log Harga Aktual (ln(1 + Harga IDR))")
ax2b.set_ylabel("Log Harga Prediksi XGBoost (ln(1 + Harga IDR))")
ax2b.legend()
ax2b.grid(True, alpha=0.3)
fig2b.tight_layout()
fig2b.savefig(os.path.join(RUN_DIR, "02b_actual_vs_predicted_log.png"), dpi=200)

fig3, ax3 = plt.subplots(figsize=(8, 5))
ape_all = np.abs((y_test_idr - y_pred_idr) / y_test_idr) * 100
ax3.hist(np.clip(ape_all, 0, 100), bins=30, color="#2563eb", edgecolor="white", alpha=0.85)
ax3.axvline(mape_pct, color="red", linestyle="--", linewidth=2, label=f"MAPE Rata-rata ({mape_pct:.2f}%)")
ax3.axvline(median_ape, color="orange", linestyle="-.", linewidth=2, label=f"Median Error ({median_ape:.2f}%)")
ax3.set_title(f"Distribusi Persentase Kesalahan Prediksi (APE)\n({RUN_LABEL})")
ax3.set_xlabel("Persentase Kesalahan (%)")
ax3.set_ylabel("Jumlah Rumah (Data Uji)")
ax3.legend()
ax3.grid(True, alpha=0.3)
fig3.tight_layout()
fig3.savefig(os.path.join(RUN_DIR, "03_error_distribution.png"), dpi=200)

chunk_size = 25
total_pages = (len(nonzero_idx) + chunk_size - 1) // chunk_size
for page in range(total_pages):
    sub_idx = nonzero_idx[page * chunk_size : (page + 1) * chunk_size]
    sub_shap = shap_values[:, sub_idx]
    sub_X = X_sample[:, sub_idx]
    sub_names = [feature_names[i] for i in sub_idx]

    plt.figure(figsize=(10, max(5, len(sub_idx) * 0.35)))
    shap.summary_plot(sub_shap, sub_X, feature_names=sub_names, max_display=len(sub_idx), sort=False, show=False)
    plt.title(f"TreeSHAP Fitur #{page*chunk_size + 1} - #{page*chunk_size + len(sub_idx)} (Hal {page+1}/{total_pages})\n({RUN_LABEL})")
    plt.tight_layout()
    plt.savefig(os.path.join(RUN_DIR, f"04_shap_part{page+1}.png"), dpi=200)
    if page > 0:
        plt.close()

print(f"\nSemua hasil & {total_pages} halaman gambar SHAP disimpan di: {RUN_DIR}")
print("Menampilkan pop-up grafik utama... (Tutup jendela grafik untuk mengakhiri script)")
plt.show()
