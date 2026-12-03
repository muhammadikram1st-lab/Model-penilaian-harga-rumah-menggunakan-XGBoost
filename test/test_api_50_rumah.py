import os
import requests
import pandas as pd
from sklearn.model_selection import train_test_split

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(BASE_DIR, "..", "dataset", "dataset_ready", "dataset_finalnyafinalbanget.csv")
OUTPUT_CSV = os.path.join(BASE_DIR, "hasil_uji_50_rumah.csv")
API_URL = "http://localhost:8000/predict"

# 1. Rekonstruksi Hold-Out Test Set (20% data unseen yang tidak pernah dipakai saat training)
df = pd.read_csv(DATA_PATH)
df["harga_per_m2"] = df["harga_idr"] / df["luas_tanah"]
df = df[(df["harga_per_m2"] >= 3_000_000) & (df["harga_per_m2"] <= 150_000_000)].copy()

def filter_iqr_group(g):
    if len(g) < 10:
        return g
    q1 = g["harga_per_m2"].quantile(0.25)
    q3 = g["harga_per_m2"].quantile(0.75)
    iqr = q3 - q1
    return g[(g["harga_per_m2"] >= max(3_000_000, q1 - 1.5 * iqr)) & (g["harga_per_m2"] <= q3 + 1.5 * iqr)]

df = df.groupby("kecamatan", group_keys=False).apply(filter_iqr_group).reset_index(drop=True)
_, test_df = train_test_split(df, test_size=0.2, random_state=42)

# Ambil 10 rumah acak dari masing-masing 5 kota DKI Jakarta (total 50 rumah unseen, seed berbeda dari tes 10 rumah)
samples = []
for kota in ["Jakarta Pusat", "Jakarta Utara", "Jakarta Barat", "Jakarta Selatan", "Jakarta Timur"]:
    sub = test_df[test_df["kota"] == kota]
    samples.append(sub.sample(n=min(10, len(sub)), random_state=2026))
df_50 = pd.concat(samples, ignore_index=True)

print(f"=== PENGUJIAN KE-2: 50 RUMAH UNSEEN (10 PER KOTA DKI JAKARTA) ===")
print(f"Target API: {API_URL}\n")
results = []

for idx, row in df_50.iterrows():
    payload = {
        "kota": str(row["kota"]),
        "kecamatan": str(row["kecamatan"]),
        "latitude": float(row["latitude"]),
        "longitude": float(row["longitude"]),
        "luas_tanah": float(row["luas_tanah"]),
        "luas_bangunan": float(row["luas_bangunan"]),
        "kamar_tidur": int(row["kamar_tidur"]),
        "kamar_mandi": int(row["kamar_mandi"]),
        "daya_listrik": int(row["daya_listrik"]) if pd.notna(row["daya_listrik"]) and row["daya_listrik"] >= 450 else 2200,
        "garage_code": int(row["garage_code"]),
        "shm_code": int(row["shm_code"]),
        "lebar_jalan_code": int(row["lebar_jalan_code"]),
        "jumlah_lantai": int(row["jumlah_lantai"]),
        "harga_penawaran_idr": float(row["harga_idr"]),
    }

    try:
        resp = requests.post(API_URL, json=payload, timeout=20)
        resp.raise_for_status()
        out = resp.json()

        aktual = float(row["harga_idr"])
        pred = float(out["estimasi_harga_idr"])
        base_dki = float(out["harga_dasar_jakarta_idr"])
        err_pct = round(abs(aktual - pred) / aktual * 100, 2)
        top_shap = out["penjelasan_shap_lokal"][0]
        waktu = out["info_teknis"]["waktu_proses_detik"]
        status = out["evaluasi_penawaran"]["status"]

        print(f"[{idx+1:2d}/50] {row['kota']:15s} | {row['kecamatan']:18s} | Aktual: Rp {aktual/1e9:5.2f}M | Pred: Rp {pred/1e9:5.2f}M | Err: {err_pct:5.2f}% | {waktu:.2f}s")

        results.append({
            "no": idx + 1,
            "kota": row["kota"],
            "kecamatan": row["kecamatan"],
            "luas_tanah": int(row["luas_tanah"]),
            "luas_bangunan": int(row["luas_bangunan"]),
            "harga_dasar_dki_idr": int(base_dki),
            "harga_aktual_idr": int(aktual),
            "harga_prediksi_idr": int(pred),
            "error_persen": err_pct,
            "status_kewajaran": status,
            "waktu_respon_detik": waktu,
            "shap_teratas": f"{top_shap['faktor']} ({top_shap['pengaruh_persen']:+.1f}%)",
        })
    except Exception as e:
        print(f"[{idx+1:2d}/50] ERROR: {e}")

if results:
    df_res = pd.DataFrame(results)
    df_res.to_csv(OUTPUT_CSV, index=False)

    under_15 = (df_res["error_persen"] <= 15).sum()
    between_15_25 = ((df_res["error_persen"] > 15) & (df_res["error_persen"] <= 25)).sum()
    over_25 = (df_res["error_persen"] > 25).sum()

    print("\n" + "=" * 70)
    print(f"RINGKASAN PENGUJIAN 50 RUMAH UNSEEN ({len(df_res)}/50 berhasil)")
    print("=" * 70)
    print(f"Rata-rata Error (MAPE)   : {df_res['error_persen'].mean():.2f}%")
    print(f"Median Error (MdAPE)     : {df_res['error_persen'].median():.2f}%")
    print(f"Error <= 15%             : {under_15} rumah ({under_15/len(df_res)*100:.1f}%)")
    print(f"Error 15% - 25%          : {between_15_25} rumah ({between_15_25/len(df_res)*100:.1f}%)")
    print(f"Error > 25%              : {over_25} rumah ({over_25/len(df_res)*100:.1f}%)")
    print(f"Rata-rata Waktu Respon   : {df_res['waktu_respon_detik'].mean():.2f} detik")
    print(f"Hasil lengkap disimpan ke: {OUTPUT_CSV}")
