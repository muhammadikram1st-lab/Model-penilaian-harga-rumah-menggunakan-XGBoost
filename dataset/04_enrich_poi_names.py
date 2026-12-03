import os
import time
import requests
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
POI_PATH = os.path.join(BASE_DIR, "dataset_ready", "data_poi_jakarta.csv")
NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"
HEADERS = {
    "User-Agent": "CapstoneValuasiJakarta/1.0 (student research project)"
}

df = pd.read_csv(POI_PATH)

mask = df["nama"].astype(str).str.strip().str.lower() == df["kategori"].astype(str).str.strip().str.lower()
target_indices = df[mask].index.tolist()
print(f"Total baris tanpa nama spesifik: {len(target_indices)} dari {len(df)} baris")

if len(target_indices) == 0:
    print("Semua baris sudah memiliki nama spesifik!")
    exit(0)

updated = 0
for count, idx in enumerate(target_indices, start=1):
    lat = df.at[idx, "latitude"]
    lon = df.at[idx, "longitude"]
    kat = df.at[idx, "kategori"]

    try:
        resp = requests.get(
            NOMINATIM_URL,
            params={"format": "json", "lat": lat, "lon": lon, "zoom": 18, "addressdetails": 1},
            headers=HEADERS,
            timeout=15,
        )
        if resp.status_code == 200:
            data = resp.json()
            addr = data.get("address", {})
            nama_baru = (
                data.get("name")
                or addr.get("waterway")
                or addr.get("road")
                or addr.get("suburb")
                or addr.get("village")
            )
            if nama_baru:
                df.at[idx, "nama"] = str(nama_baru).strip()
                updated += 1
                print(f"[{count}/{len(target_indices)}] {kat} -> {nama_baru}")
            else:
                print(f"[{count}/{len(target_indices)}] {kat} -> (tidak ditemukan)")
        else:
            print(f"[{count}/{len(target_indices)}] HTTP {resp.status_code}")
    except Exception as e:
        print(f"[{count}/{len(target_indices)}] ERROR: {e}")

    # Simpan progres tiap 25 baris agar aman jika terputus
    if count % 25 == 0:
        df.to_csv(POI_PATH, index=False)

    time.sleep(1.1)  # Aturan batas aman Nominatim (1 req/detik)

df.to_csv(POI_PATH, index=False)
print(f"\nSelesai! Berhasil melengkapi {updated} nama lokasi ke {POI_PATH}")
