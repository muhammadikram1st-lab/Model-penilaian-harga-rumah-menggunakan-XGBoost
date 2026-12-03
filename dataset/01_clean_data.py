import os
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(BASE_DIR, "raw")
READY_DIR = os.path.join(BASE_DIR, "dataset_ready")
os.makedirs(READY_DIR, exist_ok=True)

lamudi_path = os.path.join(RAW_DIR, "datarawlamudi.csv")
rumah123_path = os.path.join(RAW_DIR, "datarawrumah123.csv")
output_path = os.path.join(READY_DIR, "data_rumah_clean.csv")

# 1. Load & Gabung Data
df_lamudi = pd.read_csv(lamudi_path)
df_lamudi["sumber"] = "lamudi"

df_r123 = pd.read_csv(rumah123_path)
df_r123["sumber"] = "rumah123"

df = pd.concat([df_lamudi, df_r123], ignore_index=True)
print(f"Total data mentah gabungan: {len(df)} baris")

# 2. Pastikan kolom numerik bertipe angka
num_cols = [
    "latitude", "longitude", "harga_idr", "luas_tanah", "luas_bangunan",
    "kamar_tidur", "kamar_mandi", "daya_listrik", "garage_code",
    "shm_code", "lebar_jalan_code", "jumlah_lantai"
]
for col in num_cols:
    df[col] = pd.to_numeric(df[col], errors="coerce")

# 3. Hapus baris dengan nilai kosong pada fitur utama
required_cols = ["latitude", "longitude", "harga_idr", "luas_tanah", "luas_bangunan", "kota", "kecamatan"]
df = df.dropna(subset=required_cols)
print(f"Setelah hapus missing values utama: {len(df)} baris")

# 4. Filter koordinat khusus daratan DKI Jakarta
# Batas kasar DKI Jakarta (lat: -6.38 s/d -6.08, lon: 106.68 s/d 106.98)
df = df[
    (df["latitude"].between(-6.38, -6.08)) &
    (df["longitude"].between(106.68, 106.98))
]
print(f"Setelah filter koordinat DKI Jakarta: {len(df)} baris")

# 4b. Filter buang iklan non-rumah tapak residensial (sewa, lelang, kost, ruko, kavling, apartemen)
exclude_keywords = [
    "sewa", "disewakan", "kontrak", "over kredit", "lelang",
    "kavling", "ruko", "apartemen", "kost", "kosan", "kos-kosan"
]
pattern = "|".join(exclude_keywords)
mask_non_house = df["judul"].astype(str).str.lower().str.contains(pattern, regex=True, na=False)
print(f"Dibuang iklan non-rumah/sewa/lelang/kost: {mask_non_house.sum()} baris")
df = df[~mask_non_house].copy()
print(f"Setelah filter jenis properti (murni rumah jual): {len(df)} baris")

# 5. Filter nilai logis (hapus outlier ekstrem / salah ketik)
df = df[
    (df["harga_idr"] >= 150_000_000) & (df["harga_idr"] <= 100_000_000_000) &
    (df["luas_tanah"] >= 18) & (df["luas_tanah"] <= 3000) &
    (df["luas_bangunan"] >= 18) & (df["luas_bangunan"] <= 3000) &
    (df["kamar_tidur"] >= 1) & (df["kamar_tidur"] <= 20) &
    (df["kamar_mandi"] >= 1) & (df["kamar_mandi"] <= 20)
]
print(f"Setelah filter nilai logis (harga & fisik): {len(df)} baris")

# 6. Hapus duplikat berdasarkan koordinat + luas_tanah + luas_bangunan + harga_idr
df = df.drop_duplicates(subset=["latitude", "longitude", "luas_tanah", "luas_bangunan", "harga_idr"])
print(f"Setelah hapus duplikat: {len(df)} baris")

# 7. Simpan hasil bersih
df.to_csv(output_path, index=False)
print(f"\nSelesai! Data bersih disimpan ke: {output_path}")
print("\nSebaran per Kota:")
print(df["kota"].value_counts())
