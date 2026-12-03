import os
import requests
import pandas as pd
from sklearn.model_selection import train_test_split

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(BASE_DIR, "..", "dataset", "dataset_ready", "dataset_finalnyafinalbanget.csv")
OUTPUT_CSV = os.path.join(BASE_DIR, "hasil_uji_10_rumah.csv")
API_URL = "http://localhost:8000/predict"

# 1. Rekonstruksi persis data uji (20% unseen data yang tidak pernah dipakai saat training)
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

# Ambil 2 rumah acak dari masing-masing 5 kota DKI Jakarta (total 10 rumah unseen)
samples = []
for kota in ["Jakarta Pusat", "Jakarta Utara", "Jakarta Barat", "Jakarta Selatan", "Jakarta Timur"]:
    sub = test_df[test_df["kota"] == kota]
    if len(sub) >= 2:
        samples.append(sub.sample(n=2, random_state=99))
df_10 = pd.concat(samples, ignore_index=True)

print(f"Menguji 10 rumah unseen (2 per kota DKI Jakarta) ke API: {API_URL}\n")
results = []

for idx, row in df_10.iterrows():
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
        err_pct = round(abs(aktual - pred) / aktual * 100, 2)
        top_shap = out["penjelasan_shap_lokal"][0]
        waktu = out["info_teknis"]["waktu_proses_detik"]
        status = out["evaluasi_penawaran"]["status"]

        print(f"[{idx+1:2d}] {row['kota']} - {row['kecamatan']} (LT {int(row['luas_tanah'])}/LB {int(row['luas_bangunan'])})")
        print(f"     Aktual  : Rp {aktual:>14,.0f}")
        print(f"     Prediksi: Rp {pred:>14,.0f} | Error: {err_pct:5.2f}% | {status} | {waktu}s")
        print("     Rincian Pengaruh Faktor (TreeSHAP):")
        for s in out["penjelasan_shap_lokal"][:8]:
            tanda = "+" if s["estimasi_pengaruh_idr"] >= 0 else "-"
            print(f"       - {s['faktor']:30s}: {tanda}Rp {abs(s['estimasi_pengaruh_idr']):>13,.0f} ({s['pengaruh_persen']:+.2f}%)")
        print()

        results.append({
            "no": idx + 1,
            "kota": row["kota"],
            "kecamatan": row["kecamatan"],
            "luas_tanah": int(row["luas_tanah"]),
            "luas_bangunan": int(row["luas_bangunan"]),
            "harga_aktual_idr": int(aktual),
            "harga_prediksi_idr": int(pred),
            "error_persen": err_pct,
            "status_kewajaran": status,
            "waktu_respon_detik": waktu,
            "shap_teratas": f"{top_shap['faktor']} ({top_shap['pengaruh_persen']:+.1f}%)",
        })
    except Exception as e:
        print(f"[{idx+1:2d}] ERROR: {e}")

if results:
    df_res = pd.DataFrame(results)
    df_res.to_csv(OUTPUT_CSV, index=False)
    print("=" * 65)
    print(f"Rata-rata Error 10 Rumah Uji : {df_res['error_persen'].mean():.2f}%")
    print(f"Median Error 10 Rumah Uji    : {df_res['error_persen'].median():.2f}%")
    print(f"Rata-rata Waktu Respon API   : {df_res['waktu_respon_detik'].mean():.2f} detik")
    print(f"Hasil tabel disimpan ke      : {OUTPUT_CSV}")
