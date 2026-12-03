import os
import math
import time
import requests
import numpy as np
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
READY_DIR = os.path.join(BASE_DIR, "dataset_ready")

RUMAH_PATH = os.path.join(READY_DIR, "data_rumah_clean.csv")
POI_PATH = os.path.join(READY_DIR, "data_poi_jakarta.csv")
CHECKPOINT_PATH = os.path.join(READY_DIR, "_osrm_coord_cache_v2.csv")
OUTPUT_PATH = os.path.join(READY_DIR, "dataset_finalnyafinalbanget.csv")

OSRM_TABLE_URL = "http://router.project-osrm.org/table/v1/driving/{coords}?sources=0&annotations=distance"
TOP_K = 5
RADII_KM = [1, 3, 5]

def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))

# 1. Load data rumah & POI
df_rumah = pd.read_csv(RUMAH_PATH)
df_poi = pd.read_csv(POI_PATH)

categories = sorted(df_poi["kategori"].unique())
poi_by_cat = {
    cat: df_poi[df_poi["kategori"] == cat][["latitude", "longitude"]].to_records(index=False).tolist()
    for cat in categories
}

# 2. Ambil koordinat unik rumah
unique_coords = df_rumah[["latitude", "longitude"]].drop_duplicates().reset_index(drop=True)
print(f"Total rumah: {len(df_rumah)} | Koordinat unik: {len(unique_coords)}")
print(f"Kategori POI ({len(categories)}): {categories}")

# 3. Load checkpoint jarak OSRM jika sudah pernah jalan
cache = {}
if os.path.exists(CHECKPOINT_PATH):
    df_cache = pd.read_csv(CHECKPOINT_PATH)
    dist_cols_exist = [f"jarak_{c}_km" for c in categories if f"jarak_{c}_km" in df_cache.columns]
    for _, row in df_cache.iterrows():
        key = (round(row["latitude"], 6), round(row["longitude"], 6))
        cache[key] = {c: row[c] for c in dist_cols_exist}
    print(f"Checkpoint OSRM ditemukan: {len(cache)} koordinat sudah dihitung (skip).")

def compute_osrm_for_coord(lat, lon):
    result = {"latitude": lat, "longitude": lon}
    dest_coords = []
    cat_slices = {}
    fallback_km = {}

    for cat in categories:
        dists = [(haversine_km(lat, lon, p_lat, p_lon), p_lat, p_lon) for p_lat, p_lon in poi_by_cat[cat]]
        dists.sort(key=lambda x: x[0])
        top_candidates = dists[:TOP_K]
        start_idx = len(dest_coords) + 1
        for _, p_lat, p_lon in top_candidates:
            dest_coords.append(f"{p_lon},{p_lat}")
        cat_slices[cat] = (start_idx, start_idx + len(top_candidates))
        fallback_km[cat] = round(top_candidates[0][0] * 1.25, 3)

    url = OSRM_TABLE_URL.format(coords=";".join([f"{lon},{lat}"] + dest_coords))
    osrm_ok = False
    for _ in range(2):
        try:
            resp = requests.get(url, timeout=20)
            if resp.status_code == 200:
                distances = resp.json().get("distances", [[]])[0]
                if len(distances) == len(dest_coords) + 1:
                    for cat in categories:
                        s, e = cat_slices[cat]
                        valid_m = [d for d in distances[s:e] if d is not None]
                        result[f"jarak_{cat}_km"] = round(min(valid_m) / 1000.0, 3) if valid_m else fallback_km[cat]
                    osrm_ok = True
                    break
        except Exception:
            time.sleep(0.5)

    if not osrm_ok:
        for cat in categories:
            result[f"jarak_{cat}_km"] = fallback_km[cat]

    return result

todo = [
    (row["latitude"], row["longitude"])
    for _, row in unique_coords.iterrows()
    if (round(row["latitude"], 6), round(row["longitude"], 6)) not in cache
]
print(f"Sisa koordinat OSRM yang perlu dihitung: {len(todo)}")

if todo:
    results_list = [{"latitude": k[0], "longitude": k[1], **v} for k, v in cache.items()]
    done_count = 0
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {executor.submit(compute_osrm_for_coord, lat, lon): (lat, lon) for lat, lon in todo}
        for fut in as_completed(futures):
            results_list.append(fut.result())
            done_count += 1
            if done_count % 50 == 0 or done_count == len(todo):
                print(f"Progres OSRM (Top-{TOP_K}): {done_count}/{len(todo)} koordinat unik...")
                pd.DataFrame(results_list).to_csv(CHECKPOINT_PATH, index=False)

# 4. Hitung jumlah fasilitas dalam radius 1km, 3km, 5km untuk SEMUA kategori (cepat pakai NumPy)
print("Menghitung kepadatan fasilitas radius 1km, 3km, dan 5km untuk semua kategori...")
h_lat = np.radians(unique_coords["latitude"].values)[:, None]
h_lon = np.radians(unique_coords["longitude"].values)[:, None]

for cat in categories:
    sub = df_poi[df_poi["kategori"] == cat]
    p_lat = np.radians(sub["latitude"].values)[None, :]
    p_lon = np.radians(sub["longitude"].values)[None, :]
    dlat = p_lat - h_lat
    dlon = p_lon - h_lon
    a = np.sin(dlat / 2.0) ** 2 + np.cos(h_lat) * np.cos(p_lat) * np.sin(dlon / 2.0) ** 2
    dist_km = 2.0 * 6371.0 * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))
    for r in RADII_KM:
        unique_coords[f"jumlah_{cat}_{r}km"] = (dist_km <= r).sum(axis=1)

# 5. Gabungkan jarak OSRM + kepadatan radius ke seluruh 8.283 baris rumah
df_osrm = pd.read_csv(CHECKPOINT_PATH)
df_osrm["lat_key"] = df_osrm["latitude"].round(6)
df_osrm["lon_key"] = df_osrm["longitude"].round(6)
osrm_cols = [f"jarak_{c}_km" for c in categories]
df_osrm = df_osrm.drop_duplicates(subset=["lat_key", "lon_key"])[["lat_key", "lon_key"] + osrm_cols]
df_osrm = df_osrm.rename(columns={f"jarak_{c}_km": f"jarak_terdekat_{c}_km" for c in categories})

unique_coords["lat_key"] = unique_coords["latitude"].round(6)
unique_coords["lon_key"] = unique_coords["longitude"].round(6)
radius_cols = [f"jumlah_{c}_{r}km" for c in categories for r in RADII_KM]
df_rad = unique_coords.drop_duplicates(subset=["lat_key", "lon_key"])[["lat_key", "lon_key"] + radius_cols]

df_rumah["lat_key"] = df_rumah["latitude"].round(6)
df_rumah["lon_key"] = df_rumah["longitude"].round(6)

df_final = (
    df_rumah.merge(df_osrm, on=["lat_key", "lon_key"], how="left")
    .merge(df_rad, on=["lat_key", "lon_key"], how="left")
    .drop(columns=["lat_key", "lon_key"])
)
df_final.to_csv(OUTPUT_PATH, index=False)

print(f"\nSelesai! Dataset final ({len(df_final)} baris, {len(df_final.columns)} kolom) disimpan ke:")
print(OUTPUT_PATH)
