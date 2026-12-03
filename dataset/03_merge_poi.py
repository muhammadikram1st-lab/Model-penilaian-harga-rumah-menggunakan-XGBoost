import os
import glob
import zipfile
import xml.etree.ElementTree as ET
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(BASE_DIR, "raw")
RAW_OSM_DIR = os.path.join(RAW_DIR, "dataOSM")
OUTPUT_PATH = os.path.join(BASE_DIR, "dataset_ready", "data_poi_jakarta.csv")

def read_xlsx_simple(path):
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path) as z:
        ss = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            ss = ["".join(si.itertext()) for si in root.findall(f"{ns}si")]
        ws = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        rows = ws.findall(f".//{ns}row")
        data = []
        for r in rows:
            vals = []
            for c in r.findall(f"{ns}c"):
                v = c.find(f"{ns}v")
                val = v.text if v is not None else ""
                if c.get("t") == "s" and val.isdigit():
                    val = ss[int(val)]
                vals.append(val)
            data.append(vals)
    return pd.DataFrame(data[1:], columns=data[0])

all_frames = []

# 1. Baca semua CSV OSM (kecuali halte_transjakarta & stasiun_mrt karena kita pakai versi resmi Satu Data Jakarta)
skip_osm = {"halte_transjakarta.csv", "stasiun_mrt.csv"}
for f in sorted(glob.glob(os.path.join(RAW_OSM_DIR, "*.csv"))):
    fname = os.path.basename(f)
    if fname in skip_osm:
        print(f"Skip OSM {fname} (diganti data resmi Satu Data Jakarta)")
        continue
    df = pd.read_csv(f)
    all_frames.append(df[["kategori", "nama", "latitude", "longitude"]])

# 2. Halte TransJakarta (Satu Data Jakarta)
tj_path = os.path.join(RAW_DIR, "data-halte-transjakarta-komponen-data.xlsx")
if os.path.exists(tj_path):
    df_tj = read_xlsx_simple(tj_path)
    df_tj_clean = pd.DataFrame({
        "kategori": "halte_transjakarta",
        "nama": df_tj["nama_halte"],
        "latitude": pd.to_numeric(df_tj["koordinat_x"], errors="coerce"),
        "longitude": pd.to_numeric(df_tj["koordinat_y"], errors="coerce"),
    }).dropna()
    all_frames.append(df_tj_clean)
    print(f"Tambah Halte TransJakarta resmi: {len(df_tj_clean)} titik")

# 3. Stasiun MRT (Satu Data Jakarta)
mrt_path = os.path.join(RAW_DIR, "data-stasiun-mass-rapid-transit-(mrt)-komponen-data.xlsx")
if os.path.exists(mrt_path):
    df_mrt = read_xlsx_simple(mrt_path)
    df_mrt_clean = pd.DataFrame({
        "kategori": "stasiun_mrt",
        "nama": df_mrt["nama_stasiun"],
        "latitude": pd.to_numeric(df_mrt["koordinat_x"], errors="coerce"),
        "longitude": pd.to_numeric(df_mrt["koordinat_y"], errors="coerce"),
    }).dropna()
    all_frames.append(df_mrt_clean)
    print(f"Tambah Stasiun MRT resmi: {len(df_mrt_clean)} titik")

# 4. Puskesmas -> digabung ke rumah_sakit (Satu Data Jakarta)
pusk_path = os.path.join(RAW_DIR, "data-fasilitas-kesehatan-pusat-kesehatan-masyarakat-(puskesmas)-komponen-data.xlsx")
if os.path.exists(pusk_path):
    df_p = read_xlsx_simple(pusk_path)
    df_p_clean = pd.DataFrame({
        "kategori": "rumah_sakit",
        "nama": df_p["nama_puskesmas"],
        "latitude": pd.to_numeric(df_p["latitude_puskesmas"], errors="coerce"),
        "longitude": pd.to_numeric(df_p["longitude_puskesmas"], errors="coerce"),
    }).dropna()
    all_frames.append(df_p_clean)
    print(f"Tambah Puskesmas resmi ke rumah_sakit: {len(df_p_clean)} titik")

# 5. Titik Rawan Banjir (Satu Data Jakarta) -> normalkan koordinat (/ 1e6 jika > 90 atau < -90)
banjir_path = os.path.join(RAW_DIR, "data-titik-rawan-bencana_banjir-komponen-data.xlsx")
if os.path.exists(banjir_path):
    df_b = read_xlsx_simple(banjir_path)
    lat = pd.to_numeric(df_b["latitude"], errors="coerce")
    lon = pd.to_numeric(df_b["longitude"], errors="coerce")
    def norm_lat(x):
        if pd.isna(x): return x
        while abs(x) > 10: x /= 10.0
        return x
    def norm_lon(x):
        if pd.isna(x): return x
        while abs(x) > 180: x /= 10.0
        return x
    lat = lat.apply(norm_lat)
    lon = lon.apply(norm_lon)
    df_b_clean = pd.DataFrame({
        "kategori": "titik_banjir",
        "nama": "Rawan Banjir - " + df_b["kelurahan"].astype(str),
        "latitude": lat,
        "longitude": lon,
    }).dropna()
    all_frames.append(df_b_clean)
    print(f"Tambah Titik Rawan Banjir resmi: {len(df_b_clean)} titik")

# Gabung & cleansing
df_final = pd.concat(all_frames, ignore_index=True)
df_final = df_final.dropna(subset=["latitude", "longitude"])
df_final = df_final[
    (df_final["latitude"].between(-6.45, -6.05)) &
    (df_final["longitude"].between(106.55, 107.05))
]
df_final = df_final.drop_duplicates(subset=["kategori", "latitude", "longitude"])
df_final.to_csv(OUTPUT_PATH, index=False)

print(f"\nSelesai! Total {len(df_final)} titik POI bersih disimpan ke: {OUTPUT_PATH}")
print("\nRingkasan per Kategori:")
print(df_final["kategori"].value_counts())
