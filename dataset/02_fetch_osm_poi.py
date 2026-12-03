import os
import time
import requests
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_OSM_DIR = os.path.join(BASE_DIR, "raw", "dataOSM")
os.makedirs(RAW_OSM_DIR, exist_ok=True)

OVERPASS_URLS = [
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
]
HEADERS = {
    "User-Agent": "CapstoneValuasiJakarta/1.0 (student research project)",
    "Accept": "application/json",
}

BBOX = "-6.42,106.60,-6.05,107.02"

QUERIES = {
    "stasiun_krl": f'[out:json][timeout:60];(node["railway"="station"]["operator"~"KAI|Commuter|Kereta",i]({BBOX});node["railway"="station"]["network"~"KRL|Commuter",i]({BBOX});node["railway"="station"][!"station"]({BBOX}););out center;',
    "stasiun_mrt": f'[out:json][timeout:60];(node["station"="subway"]({BBOX});node["railway"="station"]["network"~"MRT",i]({BBOX});node["name"~"MRT",i]["railway"="station"]({BBOX}););out center;',
    "stasiun_lrt": f'[out:json][timeout:60];(node["station"="light_rail"]({BBOX});node["railway"="station"]["network"~"LRT",i]({BBOX});node["name"~"LRT",i]["railway"="station"]({BBOX}););out center;',
    "halte_transjakarta": f'[out:json][timeout:60];(node["highway"="bus_stop"]["network"~"TransJakarta",i]({BBOX});node["amenity"="bus_station"]["name"~"Halte|TransJakarta",i]({BBOX});node["public_transport"="platform"]["network"~"TransJakarta",i]({BBOX}););out center;',
    "gerbang_tol": f'[out:json][timeout:60];(node["barrier"="toll_booth"]({BBOX});node["highway"="toll_gantry"]({BBOX}););out center;',
    "sekolah_kampus": f'[out:json][timeout:60];(node["amenity"~"school|university|college"]({BBOX});way["amenity"~"school|university|college"]({BBOX}););out center;',
    "rumah_sakit": f'[out:json][timeout:60];(node["amenity"~"hospital|clinic"]({BBOX});way["amenity"~"hospital|clinic"]({BBOX}););out center;',
    "mall_pasar": f'[out:json][timeout:60];(node["shop"="mall"]({BBOX});way["shop"="mall"]({BBOX});node["amenity"="marketplace"]({BBOX});way["amenity"="marketplace"]({BBOX}););out center;',
    "sungai_danau": f'[out:json][timeout:60];(way["waterway"="river"]({BBOX});way["natural"="water"]["water"~"lake|reservoir"]({BBOX}););out center;',
    "spbu": f'[out:json][timeout:60];(node["amenity"="fuel"]({BBOX});way["amenity"="fuel"]({BBOX}););out center;',
}

for kategori, query in QUERIES.items():
    out_file = os.path.join(RAW_OSM_DIR, f"{kategori}.csv")
    if os.path.exists(out_file):
        print(f"Skip {kategori}.csv (sudah ada).")
        continue

    print(f"Menarik data: {kategori} ...", end=" ", flush=True)
    success = False
    for url in OVERPASS_URLS:
        try:
            resp = requests.post(url, data={"data": query}, headers=HEADERS, timeout=90)
            resp.raise_for_status()
            data = resp.json().get("elements", [])
            rows = []
            for el in data:
                lat = el.get("lat") or el.get("center", {}).get("lat")
                lon = el.get("lon") or el.get("center", {}).get("lon")
                if lat and lon:
                    rows.append({
                        "kategori": kategori,
                        "nama": el.get("tags", {}).get("name", kategori),
                        "latitude": lat,
                        "longitude": lon,
                    })
            df_cat = pd.DataFrame(rows).drop_duplicates(subset=["latitude", "longitude"])
            df_cat.to_csv(out_file, index=False)
            print(f"dapat {len(df_cat)} titik -> {kategori}.csv")
            success = True
            break
        except Exception:
            continue
    if not success:
        print("GAGAL di semua server.")
    time.sleep(2)

# Bandara (statis)
bandara_file = os.path.join(RAW_OSM_DIR, "bandara.csv")
if not os.path.exists(bandara_file):
    pd.DataFrame([
        {"kategori": "bandara", "nama": "Bandara Internasional Soekarno-Hatta", "latitude": -6.125556, "longitude": 106.655833},
        {"kategori": "bandara", "nama": "Bandara Halim Perdanakusuma", "latitude": -6.266667, "longitude": 106.890833},
    ]).to_csv(bandara_file, index=False)
    print("bandara.csv dibuat (2 titik).")
