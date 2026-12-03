import requests, re, json

def extract_schema_data(text):
    data = {}
    
    # 1. Coordinates via regex on geo schema
    lat_match = re.search(r'\"@type\"\s*:\s*\"GeoCoordinates\"[^\}]*?\"latitude\"\s*:\s*(-?6\.\d+)', text)
    lng_match = re.search(r'\"@type\"\s*:\s*\"GeoCoordinates\"[^\}]*?\"longitude\"\s*:\s*(106\.\d+)', text)
    if not lat_match:
        lat_match = re.search(r'\"latitude\"\s*:\s*(-?6\.\d+)', text)
    if not lng_match:
        lng_match = re.search(r'\"longitude\"\s*:\s*(106\.\d+)', text)
        
    data['latitude'] = float(lat_match.group(1)) if lat_match else None
    data['longitude'] = float(lng_match.group(1)) if lng_match else None
    
    # 2. Address locality
    addr_match = re.search(r'\"addressLocality\"\s*:\s*\"([^\"]+)\"', text)
    data['alamat_lengkap'] = addr_match.group(1) if addr_match else None
    
    # 3. Number of Bedrooms / Bathrooms from schema
    bed_match = re.search(r'\"numberOfBedrooms\"\s*:\s*(\d+)', text)
    bath_match = re.search(r'\"numberOfBathroomsTotal\"\s*:\s*(\d+)', text)
    data['kamar_tidur_schema'] = int(bed_match.group(1)) if bed_match else None
    data['kamar_mandi_schema'] = int(bath_match.group(1)) if bath_match else None
    
    return data

url = 'https://www.rumah123.com/properti/jakarta-selatan-cilandak/turun-harga-rumah-megah-dekat-one-belpark-mall-mrt-fatmawati-hos39863555/'
from scrape_rumah123 import get_headers
res = requests.get(url, headers=get_headers(), timeout=10)
result = extract_schema_data(res.text)

print("SCHEMA EXTRACTED:")
for k, v in result.items():
    print(f"  {k}: {v}")
