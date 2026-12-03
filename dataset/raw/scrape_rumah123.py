"""
=============================================================================
SCRAPER DATA PROPERTI RUMAH RESIDENSIAL DKI JAKARTA (RUMAH123) - V3 (PRODUCTION)
Dibuat untuk Capstone Project: Muhammad Ikram & Kia Restu Nugraha

Fitur & Kolom Baku (Fixed Schema):
1.  url
2.  judul
3.  tanggal_upload (datePosted / update terakhir)
4.  kota (5 Wilayah DKI Jakarta)
5.  kecamatan
6.  alamat_lengkap (diisi jika ada nama jalan/komplek, kosong jika tidak)
7.  latitude (koordinat GPS jika tersedia)
8.  longitude (koordinat GPS jika tersedia)
9.  harga_idr (nilai numerik integer)
10. harga_raw (teks asli di web)
11. luas_tanah (m2)
12. luas_bangunan (m2)
13. kamar_tidur (integer)
14. kamar_mandi (integer)
15. daya_listrik (VA, e.g. 2200)
16. garasi (jumlah kapasitas mobil)
17. garage_code (0 = 0 mobil, 1 = 1 mobil, 2 = >=2 mobil)
18. sertifikat (SHM, HGB, dll)
19. shm_code (1 jika SHM, 0 jika bukan)
20. lebar_jalan_code (0 = Gang motor, 1 = 1 mobil, 2 = >= 2 mobil)
21. jumlah_lantai (integer)
=============================================================================
"""

import os
import re
import sys
import time
import json
import random
import argparse
import requests
import pandas as pd
from bs4 import BeautifulSoup

USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Edge/124.0.0.0',
]

COLUMNS_ORDER = [
    'url',
    'judul',
    'tanggal_upload',
    'kota',
    'kecamatan',
    'alamat_lengkap',
    'latitude',
    'longitude',
    'harga_idr',
    'harga_raw',
    'luas_tanah',
    'luas_bangunan',
    'kamar_tidur',
    'kamar_mandi',
    'daya_listrik',
    'garasi',
    'garage_code',
    'sertifikat',
    'shm_code',
    'lebar_jalan_code',
    'jumlah_lantai'
]

REGIONS = {
    'Jakarta Selatan': 'jakarta-selatan',
    'Jakarta Utara': 'jakarta-utara',
    'Jakarta Barat': 'jakarta-barat',
    'Jakarta Timur': 'jakarta-timur',
    'Jakarta Pusat': 'jakarta-pusat'
}

def get_headers():
    return {
        'User-Agent': random.choice(USER_AGENTS),
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
        'Accept-Language': 'id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7',
        'Referer': 'https://www.rumah123.com/',
        'Connection': 'keep-alive',
    }

def clean_price(text):
    if not text:
        return None
    cleaned = text.replace('.', '').replace(',', '.')
    m_match = re.search(r'([\d\.]+)\s*Miliar', cleaned, re.I)
    if m_match:
        try:
            return int(float(m_match.group(1)) * 1_000_000_000)
        except:
            pass
    j_match = re.search(r'([\d\.]+)\s*Juta', cleaned, re.I)
    if j_match:
        try:
            return int(float(j_match.group(1)) * 1_000_000)
        except:
            pass
    num_match = re.search(r'(\d+)', cleaned)
    if num_match:
        try:
            val = int(num_match.group(1))
            if val > 50_000_000:
                return val
        except:
            pass
    return None

def clean_num(text):
    if not text:
        return None
    m = re.search(r'(\d+[\d\.,]*)', str(text))
    if m:
        val = m.group(1).replace('.', '').replace(',', '.')
        try:
            return float(val) if '.' in val else int(val)
        except:
            return None
    return None

def parse_location_from_url(url):
    match = re.search(r'/properti/(jakarta-[^/]+)/', url)
    if not match:
        return None, None
    slug = match.group(1).lower()
    parts = slug.split('-')
    if len(parts) >= 3 and parts[0] == 'jakarta':
        city = f"Jakarta {parts[1].capitalize()}"
        district = ' '.join(p.capitalize() for p in parts[2:])
        return city, district
    elif len(parts) == 2 and parts[0] == 'jakarta':
        city = f"Jakarta {parts[1].capitalize()}"
        return city, None
    return None, None

def extract_address_from_text(title, desc):
    combined = f"{title} {desc}"
    if not combined:
        return ''
    false_starts = {
        'lebar', 'depan', 'akses', 'lingkungan', 'bisa', 'masuk', 'row', 'tol',
        'raya utama', 'raya prov', 'utama', 'lingkungan', 'muat', 'dua', 'tiga',
        '2', '3', '4', 'mobil', 'motor', 'buntu', 'one', 'gate', 'system', 'kavling',
        'raya', 'ini', 'itu', 'kami', 'anda'
    }
    
    matches = re.finditer(r'\b(Jl\.?\s*|Jalan\s+|Komplek\s+|Komp\.?\s*|Perumahan\s+)([A-Z][a-zA-Z0-9\.\s\-\/]{2,40})', combined)
    for match in matches:
        prefix = match.group(1).strip()
        name = match.group(2).strip()
        first_word = name.split()[0].lower() if name.split() else ''
        if first_word in false_starts:
            continue
        name = re.split(r'\b(dekat|di\s+|lt|lb|luas|harga|dijual|siap|shm|murah|bangunan|kamar|bebas|posisi|hadap|lokasi|kawasan|area|jakarta)\b', name, flags=re.I)[0].strip()
        name = re.sub(r'[\-\_\=\.\,\:]+$', '', name).strip()
        if len(name) >= 3 and first_word not in false_starts:
            return f"{prefix} {name}".strip()
    return ''

def parse_property_detail(url):
    try:
        res = requests.get(url, headers=get_headers(), timeout=12)
        if res.status_code != 200:
            return None
        
        soup = BeautifulSoup(res.text, 'html.parser')
        text = res.text
        data = {'url': url}
        
        # 1. Judul
        h1 = soup.find('h1')
        data['judul'] = h1.text.strip().replace('"', '') if h1 else ''
        
        # 2. Lokasi Kota & Kecamatan dari URL
        city, district = parse_location_from_url(url)
        data['kota'] = city
        data['kecamatan'] = district
        
        # 3. Baca JSON-LD Schema (Sumber paling akurat dari Rumah123)
        ld_listing = None
        ld_main = None
        for s in soup.find_all('script', type='application/ld+json'):
            try:
                content = json.loads(s.string)
                if isinstance(content, dict) and '@graph' in content:
                    for it in content['@graph']:
                        types = it.get('@type', [])
                        if isinstance(types, str):
                            types = [types]
                        if 'RealEstateListing' in types:
                            ld_listing = it
                            ld_main = it.get('mainEntity', {})
                            break
            except:
                pass
        
        # 4. Tanggal Upload / Update
        tanggal_upload = None
        if ld_listing:
            tanggal_upload = ld_listing.get('datePosted') or ld_listing.get('dateModified')
        if not tanggal_upload:
            m_date = re.search(r'\"datePosted\"\s*:\s*\"([^\"]+)\"', text)
            if m_date:
                tanggal_upload = m_date.group(1)
        if tanggal_upload and 'T' in str(tanggal_upload):
            tanggal_upload = str(tanggal_upload).split('T')[0]
        data['tanggal_upload'] = tanggal_upload or ''

        # 5. Koordinat GPS (Latitude & Longitude)
        data['latitude'] = None
        data['longitude'] = None
        if ld_main and 'geo' in ld_main and isinstance(ld_main['geo'], dict):
            geo = ld_main['geo']
            data['latitude'] = geo.get('latitude')
            data['longitude'] = geo.get('longitude')
        
        if data['latitude'] is None or data['longitude'] is None:
            lat_m = re.search(r'\"@type\"\s*:\s*\"GeoCoordinates\"[^\}]*?\"latitude\"\s*:\s*(-?6\.\d+)', text)
            lng_m = re.search(r'\"@type\"\s*:\s*\"GeoCoordinates\"[^\}]*?\"longitude\"\s*:\s*(106\.\d+)', text)
            if not lat_m:
                lat_m = re.search(r'\"latitude\"\s*:\s*(-?6\.\d+)', text)
            if not lng_m:
                lng_m = re.search(r'\"longitude\"\s*:\s*(106\.\d+)', text)
            data['latitude'] = float(lat_m.group(1)) if lat_m else None
            data['longitude'] = float(lng_m.group(1)) if lng_m else None

        # Filter koordinat: Jika di luar rentang Jabodetabek/DKI Jakarta, set None
        if data['latitude'] and not (-6.45 <= data['latitude'] <= -6.05):
            data['latitude'] = None
        if data['longitude'] and not (106.65 <= data['longitude'] <= 107.05):
            data['longitude'] = None

        # 6. Alamat Lengkap
        # Jika ada streetAddress di schema, gunakan. Jika tidak, cari pola nama jalan dari deskripsi/judul.
        alamat_lengkap = ""
        if ld_main and 'address' in ld_main and isinstance(ld_main['address'], dict):
            addr_obj = ld_main['address']
            street = addr_obj.get('streetAddress', '').strip()
            if street and len(street) > 3:
                alamat_lengkap = street
            # Fallback periksa district jika dari URL kosong
            if not data['kecamatan'] and addr_obj.get('addressLocality'):
                loc = addr_obj.get('addressLocality')
                if ',' in loc:
                    data['kecamatan'] = loc.split(',')[0].strip()

        # Deskripsi properti
        desc = ld_main.get('description', '') if ld_main else ''
        if not desc:
            meta_desc = soup.find('meta', attrs={'name': 'description'})
            desc = meta_desc['content'] if meta_desc and 'content' in meta_desc.attrs else ''

        if not alamat_lengkap:
            alamat_lengkap = extract_address_from_text(data['judul'], desc)
        
        # User constraint: Jika tidak ada alamat lengkap yang spesifik, kosongkan string ""
        data['alamat_lengkap'] = alamat_lengkap

        # 7. Harga
        data['harga_idr'] = None
        data['harga_raw'] = ''
        if ld_main and 'offers' in ld_main and isinstance(ld_main['offers'], dict):
            offers = ld_main['offers']
            p_val = offers.get('price')
            if p_val:
                try:
                    data['harga_idr'] = int(p_val)
                    data['harga_raw'] = f"Rp {data['harga_idr']:,}".replace(',', '.')
                except:
                    pass

        if not data['harga_idr']:
            schema_price = re.search(r'\"price\"\s*:\s*\"?(\d{9,12})\"?', text)
            if schema_price:
                data['harga_idr'] = int(schema_price.group(1))
                data['harga_raw'] = f"Rp {data['harga_idr']:,}".replace(',', '.')

        if not data['harga_idr']:
            for el in soup.find_all(lambda t: t.name in ['div', 'span', 'p'] and 'Rp' in t.text and len(t.text) < 50):
                p = clean_price(el.text)
                if p and p >= 50_000_000:
                    data['harga_idr'] = p
                    data['harga_raw'] = el.text.strip().replace('"', '')
                    break
        
        # Jika harga tidak valid, abaikan listing ini (karena harga adalah target y)
        if not data['harga_idr']:
            return None

        # 8. Kamar Tidur & Kamar Mandi dari Schema
        if ld_main:
            if 'numberOfBedrooms' in ld_main:
                data['kamar_tidur'] = ld_main.get('numberOfBedrooms')
            if 'numberOfBathroomsTotal' in ld_main:
                data['kamar_mandi'] = ld_main.get('numberOfBathroomsTotal')
            if 'floorSize' in ld_main and isinstance(ld_main['floorSize'], dict):
                data['luas_bangunan'] = ld_main['floorSize'].get('value')

        # 9. Parsing Atribut Fisik Tambahan dari DOM
        for el in soup.find_all(['div', 'li', 'tr', 'section']):
            t = ' '.join(el.text.split())
            if len(t) > 300:
                continue
            lower = t.lower()
            
            # Luas Tanah
            if 'luas tanah' in lower and 'luas_tanah' not in data:
                m = re.search(r'Luas\s*Tanah\s*([\d\.,]+)', t, re.I)
                if m:
                    data['luas_tanah'] = clean_num(m.group(1))
            
            # Luas Bangunan
            if 'luas bangunan' in lower and 'luas_bangunan' not in data:
                m = re.search(r'Luas\s*Bangunan\s*([\d\.,]+)', t, re.I)
                if m:
                    data['luas_bangunan'] = clean_num(m.group(1))
                    
            # Kamar Tidur
            if 'kamar tidur' in lower and 'pembantu' not in lower and 'kamar_tidur' not in data:
                m = re.search(r'Kamar\s*Tidur\s*(\d{1,2})', t, re.I)
                if m:
                    data['kamar_tidur'] = int(m.group(1))
                    
            # Kamar Mandi
            if 'kamar mandi' in lower and 'pembantu' not in lower and 'kamar_mandi' not in data:
                m = re.search(r'Kamar\s*Mandi\s*(\d{1,2})', t, re.I)
                if m:
                    data['kamar_mandi'] = int(m.group(1))
                    
            # Garasi
            if 'garasi' in lower and 'garasi' not in data:
                m = re.search(r'Garasi\s*(\d{1,2})', t, re.I)
                if m:
                    data['garasi'] = int(m.group(1))
                    
            # Sertifikat
            if 'sertifikat' in lower and 'sertifikat' not in data:
                m = re.search(r'Sertifikat\s*(SHM|HGB|PPJB|AJB|Girik|Lainnya)', t, re.I)
                if m:
                    data['sertifikat'] = m.group(1).upper()
                    
            # Daya Listrik
            if 'daya listrik' in lower and 'daya_listrik' not in data:
                m = re.search(r'Daya\s*Listrik\s*([\d\.,]+)', t, re.I)
                if m:
                    data['daya_listrik'] = clean_num(m.group(1))
                    
            # Jumlah Lantai
            if 'jumlah lantai' in lower and 'jumlah_lantai' not in data:
                m = re.search(r'Jumlah\s*Lantai\s*(\d{1,2})', t, re.I)
                if m:
                    data['jumlah_lantai'] = int(m.group(1))

        # Default Values & Sanity Checks
        data.setdefault('luas_tanah', None)
        data.setdefault('luas_bangunan', None)
        data.setdefault('kamar_tidur', 1)
        data.setdefault('kamar_mandi', 1)
        data.setdefault('daya_listrik', 2200)
        data.setdefault('garasi', 0)
        data.setdefault('sertifikat', 'LAINNYA')
        data.setdefault('jumlah_lantai', 1)

        # Sanity check kamar mandi/tidur jika anomali gabungan string > 15
        if data['kamar_mandi'] and data['kamar_mandi'] > 15:
            data['kamar_mandi'] = int(str(data['kamar_mandi'])[-1]) or 1
        if data['kamar_tidur'] and data['kamar_tidur'] > 20:
            data['kamar_tidur'] = int(str(data['kamar_tidur'])[-1]) or 1

        # 10. Encoding Ordinal / Binary Sesuai Rancangan Sistem
        # garage_code: 0 = 0 mobil, 1 = 1 mobil, 2 = >=2 mobil
        g_val = data['garasi'] or 0
        data['garage_code'] = 2 if g_val >= 2 else (1 if g_val == 1 else 0)
        
        # shm_code: 1 jika SHM, 0 jika lainnya
        sertif_str = str(data['sertifikat']).upper()
        data['shm_code'] = 1 if 'SHM' in sertif_str else 0

        # lebar_jalan_code: 0 = Gang motor, 1 = 1 mobil, 2 = >= 2 mobil / papasan
        desc_lower = (data['judul'] + ' ' + desc + ' ' + text[:1500]).lower()
        if any(k in desc_lower for k in ['2 mobil', 'dua mobil', 'papasan', 'lebar jalan 6m', 'lebar jalan 7m', 'lebar jalan 8m']):
            data['lebar_jalan_code'] = 2
        elif any(k in desc_lower for k in ['gang', 'akses motor', 'tidak masuk mobil', 'khusus motor']):
            data['lebar_jalan_code'] = 0
        else:
            data['lebar_jalan_code'] = 1

        return data
    except Exception as e:
        print(f"    [Error] Gagal ekstrak detail {url}: {e}")
        return None

def save_batch_to_csv(batch_data, output_csv):
    if not batch_data:
        return
    df_batch = pd.DataFrame(batch_data)
    df_batch = df_batch.reindex(columns=COLUMNS_ORDER)
    
    file_exists = os.path.exists(output_csv)
    # Gunakan retry untuk menghindari file lock dari Excel
    for attempt in range(3):
        try:
            if not file_exists:
                df_batch.to_csv(output_csv, index=False, mode='w', encoding='utf-8')
            else:
                df_batch.to_csv(output_csv, index=False, mode='a', header=False, encoding='utf-8')
            return
        except PermissionError:
            print(f"\n[PERINGATAN] File {output_csv} terkunci oleh Excel! Menunggu 3 detik (Percobaan {attempt+1}/3)...")
            time.sleep(3)
        except Exception as e:
            print(f"\n[ERROR] Gagal menyimpan batch: {e}")
            break

def run_scraper(target_per_region=1000, output_csv='datarawrumah123.csv', specific_region=None):
    print("=" * 75)
    print(">>> MEMULAI SCRAPING RUMAH RESIDENSIAL DKI JAKARTA (RUMAH123.COM)")
    print(f"Target per Wilayah : {target_per_region} data")
    print(f"File Output        : {output_csv}")
    print("=" * 75)
    
    existing_urls = set()
    counts_per_region = {reg: 0 for reg in REGIONS}
    
    if os.path.exists(output_csv):
        try:
            df_old = pd.read_csv(output_csv)
            if 'url' in df_old.columns:
                existing_urls = set(df_old['url'].dropna().tolist())
                print(f"[INFO] Ditemukan file lama dengan {len(existing_urls)} total data properti.")
            if 'kota' in df_old.columns:
                for k, v in df_old['kota'].value_counts().items():
                    if k in counts_per_region:
                        counts_per_region[k] = v
                print(f"[INFO] Distribusi data saat ini: {counts_per_region}")
        except Exception as e:
            print(f"[WARN] Tidak dapat membaca file lama: {e}")

    regions_to_scrape = REGIONS.items()
    if specific_region:
        matched = [(k, v) for k, v in REGIONS.items() if specific_region.lower() in k.lower() or specific_region.lower() in v.lower()]
        if matched:
            regions_to_scrape = matched
            print(f"[INFO] Menjalankan scraping khusus wilayah: {[k for k, _ in regions_to_scrape]}")
        else:
            print(f"[ERROR] Wilayah '{specific_region}' tidak ditemukan di DKI Jakarta!")
            return

    for region_name, region_slug in regions_to_scrape:
        current_count = counts_per_region.get(region_name, 0)
        print(f"\n=======================================================")
        print(f">>> WILAYAH: {region_name.upper()} (Sudah ada: {current_count}/{target_per_region})")
        print(f"=======================================================")
        
        if current_count >= target_per_region:
            print(f"[INFO] Target {target_per_region} untuk {region_name} sudah terpenuhi. Melompat ke wilayah berikutnya.")
            continue

        page = 1
        empty_page_streak = 0
        
        while current_count < target_per_region and empty_page_streak < 3:
            list_url = f"https://www.rumah123.com/jual/{region_slug}/rumah/?page={page}"
            print(f"\n[PAGE {page}] Mengambil katalog: {list_url}")
            
            try:
                res = requests.get(list_url, headers=get_headers(), timeout=12)
                if res.status_code != 200:
                    print(f"[WARN] Status {res.status_code} pada halaman {page}. Melompati...")
                    empty_page_streak += 1
                    page += 1
                    time.sleep(2)
                    continue

                soup = BeautifulSoup(res.text, 'html.parser')
                links = []
                for a in soup.find_all('a', href=True):
                    href = a['href']
                    # Rumah123 rumah berkode 'hos'
                    if '/properti/' in href and 'hos' in href:
                        full_link = href if href.startswith('http') else f"https://www.rumah123.com{href}"
                        if full_link not in existing_urls and full_link not in links:
                            links.append(full_link)
                
                if not links:
                    print(f"[INFO] Tidak ditemukan link rumah baru di halaman {page}.")
                    empty_page_streak += 1
                    page += 1
                    continue
                else:
                    empty_page_streak = 0

                print(f"  -> Ditemukan {len(links)} listing baru di halaman {page}.")

                batch_data = []
                for idx, item_url in enumerate(links, 1):
                    if current_count + len(batch_data) >= target_per_region:
                        break

                    print(f"  [{idx}/{len(links)}] Scraping ({current_count + len(batch_data) + 1}/{target_per_region}): {item_url[:65]}...", end='\r')
                    detail = parse_property_detail(item_url)
                    if detail:
                        batch_data.append(detail)
                        existing_urls.add(item_url)

                    time.sleep(random.uniform(0.7, 1.6))

                print() # baris baru
                
                if batch_data:
                    save_batch_to_csv(batch_data, output_csv)
                    current_count += len(batch_data)
                    counts_per_region[region_name] = current_count
                    print(f"  [OK] Berhasil simpan {len(batch_data)} rumah baru. Total {region_name}: {current_count}/{target_per_region}")

                page += 1
                time.sleep(random.uniform(1.2, 2.5))

            except KeyboardInterrupt:
                print("\n[STOP] Scraping dihentikan secara manual. Seluruh data tersimpan aman!")
                return
            except Exception as e:
                print(f"[ERROR] Terjadi kesalahan pada halaman {page}: {e}")
                time.sleep(3)
                page += 1

    print("\n" + "=" * 75)
    print(f"[SELESAI] Scraping selesai! Hasil akhir tersimpan di: {output_csv}")
    print("Ringkasan data terkumpul per wilayah:")
    for reg, cnt in counts_per_region.items():
        print(f"  - {reg:<16}: {cnt} listing")
    print("=" * 75)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="Scraper Rumah123 Real Residential DKI Jakarta")
    parser.add_argument('--target', type=int, default=1000, help="Target data per wilayah (default: 1000)")
    parser.add_argument('--output', type=str, default='datarawrumah123.csv', help="Nama file CSV output")
    parser.add_argument('--region', type=str, default=None, help="Wilayah spesifik (contoh: selatan, utara, barat, timur, pusat)")
    parser.add_argument('--test', action='store_true', help="Mode tes: ambil 10 data per wilayah (total 50 data)")
    args = parser.parse_args()

    current_dir = os.path.dirname(os.path.abspath(__file__))
    output_file = os.path.join(current_dir, args.output)

    target_count = 10 if args.test else args.target
    run_scraper(target_per_region=target_count, output_csv=output_file, specific_region=args.region)
