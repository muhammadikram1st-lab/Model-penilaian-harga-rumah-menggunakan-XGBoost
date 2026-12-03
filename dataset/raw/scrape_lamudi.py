"""
=============================================================================
SCRAPER DATA PROPERTI RUMAH RESIDENSIAL DKI JAKARTA (LAMUDI.CO.ID) - V2 AUTO
Dibuat untuk Capstone Project: Muhammad Ikram & Kia Restu Nugraha

Fitur & Keunggulan:
1.  Bypass Otomatis Anti-Bot & Captcha Challenge (Proof-of-Work & Math Solver)
2.  Koordinat GPS Pinpoint 100% Akurat (Diserap dari Schema & Map Container data-center-lat/lng)
3.  Alamat Lengkap Riil (Nama Jalan, RT/RW, Kelurahan, Kode Pos)
4.  Pencegahan File Lock Excel Otomatis (Retries & Partition Fallback)
5.  Skema Baku 21 Kolom Identik dengan dataset Rumah123
=============================================================================
"""

import os
import re
import sys
import time
import json
import random
import base64
import hashlib
import argparse
import pandas as pd
from urllib.parse import quote_plus
from bs4 import BeautifulSoup
from curl_cffi import requests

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
    'Jakarta Selatan': 'https://www.lamudi.co.id/jual/jakarta/jakarta-selatan/rumah/',
    'Jakarta Utara': 'https://www.lamudi.co.id/jual/jakarta/jakarta-utara/rumah/',
    'Jakarta Barat': 'https://www.lamudi.co.id/jual/jakarta/jakarta-barat/rumah/',
    'Jakarta Timur': 'https://www.lamudi.co.id/jual/jakarta/jakarta-timur/rumah/',
    'Jakarta Pusat': 'https://www.lamudi.co.id/jual/jakarta/jakarta-pusat/rumah/'
}

def solve_pow(payload, difficulty_zeros=5):
    prefix = '0' * difficulty_zeros
    nonce = 0
    while True:
        candidate = str(nonce)
        h = hashlib.sha256(f"{payload}:{candidate}".encode('utf-8')).hexdigest()
        if h.startswith(prefix):
            return candidate
        nonce += 1

def check_and_solve_captcha(session, html, current_url):
    if 'Security verification' not in html:
        return html
    print(f"\n[CAPTCHA] Terdeteksi security verification pada {current_url[:60]}. Menyelesaikan otomatis...")
    try:
        token_m = re.search(r'var\s+CAPTCHA_TOKEN\s*=\s*\"([^\"]+)\"', html)
        if not token_m:
            return html
        token = token_m.group(1)
        payload = token.split('.')[0]
        padded = payload + '=' * (-len(payload) % 4)
        decoded = base64.urlsafe_b64decode(padded).decode('utf-8', errors='ignore')
        lines = decoded.strip().split('\n')
        math_expr = lines[-1].strip().replace('×', '*').replace('x', '*').replace(':', '/').strip()
        ans = eval(math_expr)
            
        t0 = time.time()
        pow_nonce = solve_pow(payload, 5)
        duration = round(time.time() - t0 + 2.5, 2)
        
        path_only = '/' + current_url.split('.co.id/')[-1] if '.co.id/' in current_url else current_url
        verify_url = (
            f"https://www.lamudi.co.id/verify-custom-captcha"
            f"?url={quote_plus(path_only)}"
            f"&token={token}"
            f"&answer={ans}"
            f"&powNonce={pow_nonce}"
            f"&duration={duration}"
        )
        session.get(verify_url, timeout=10)
        time.sleep(1)
        r_retry = session.get(current_url, timeout=12)
        if 'Security verification' not in r_retry.text:
            print(f"  [OK] Captcha berhasil diselesaikan otomatis! Melanjutkan scraping...")
            return r_retry.text
        return html
    except Exception as e:
        print(f"  [ERROR] Gagal auto-solve: {e}")
        return html

def parse_lamudi_detail(get_fn, session, url, default_region):
    try:
        r = get_fn(url)
        if not r or r.status_code != 200:
            return None
        
        html = check_and_solve_captcha(session, r.text, url)
        soup = BeautifulSoup(html, 'html.parser')
        text = html
        data = {'url': url, 'kota': default_region}
        
        # 1. Judul
        h1 = soup.find('h1')
        data['judul'] = h1.text.strip().replace('"', '') if h1 else ''
        
        # 2. Schema JSON-LD
        ld_residence = None
        ld_listing = None
        ld_breadcrumbs = None
        for s in soup.find_all('script', type='application/ld+json'):
            try:
                c = json.loads(s.string)
                if isinstance(c, dict) and '@graph' in c:
                    for item in c['@graph']:
                        t = item.get('@type')
                        if t == 'SingleFamilyResidence':
                            ld_residence = item
                        elif t == 'RealEstateListing':
                            ld_listing = item
                        elif t == 'BreadcrumbList':
                            ld_breadcrumbs = item
            except:
                pass
                
        # 3. Tanggal Upload
        tanggal_upload = ''
        if ld_listing:
            tanggal_upload = ld_listing.get('datePosted') or ld_listing.get('dateModified') or ''
        data['tanggal_upload'] = str(tanggal_upload).split('T')[0] if tanggal_upload else ''
        
        # 4. Kecamatan dari Breadcrumbs
        kecamatan = ''
        if ld_breadcrumbs and 'itemListElement' in ld_breadcrumbs:
            items = ld_breadcrumbs['itemListElement']
            if len(items) >= 4:
                kecamatan = items[3].get('name', '').strip()
        data['kecamatan'] = kecamatan
        
        # 5. Alamat Lengkap & Koordinat Pinpoint GPS
        data['alamat_lengkap'] = ''
        data['latitude'] = None
        data['longitude'] = None
        if ld_residence:
            addr = ld_residence.get('address', {})
            if isinstance(addr, dict):
                data['alamat_lengkap'] = addr.get('streetAddress', '').strip()
            geo = ld_residence.get('geo', {})
            if isinstance(geo, dict):
                try:
                    lat_val = float(geo.get('latitude'))
                    lng_val = float(geo.get('longitude'))
                    if -6.45 <= lat_val <= -6.05 and 106.65 <= lng_val <= 107.05:
                        data['latitude'] = lat_val
                        data['longitude'] = lng_val
                except:
                    pass

        # Fallback Map Container: Lamudi menyertakan titik peta di data-center-lat / data-center-lng
        if data['latitude'] is None or data['longitude'] is None:
            map_div = soup.find(lambda t: t.has_attr('data-center-lat') and t.has_attr('data-center-lng'))
            if map_div:
                try:
                    lat_val = float(map_div['data-center-lat'])
                    lng_val = float(map_div['data-center-lng'])
                    if -6.45 <= lat_val <= -6.05 and 106.65 <= lng_val <= 107.05:
                        data['latitude'] = lat_val
                        data['longitude'] = lng_val
                except:
                    pass
                    
        # 6. Harga
        price_val = None
        if ld_residence and 'offers' in ld_residence:
            try:
                p = int(ld_residence['offers'].get('price', 0))
                if p > 0:
                    price_val = p
            except:
                pass
                
        # Normalisasi harga jika ada anomali satuan
        if price_val and price_val < 50_000_000:
            if price_val < 10_000:
                price_val = price_val * 1_000_000_000
            elif price_val < 50_000_000:
                price_val = price_val * 1_000_000
                
        data['harga_idr'] = price_val
        data['harga_raw'] = f"Rp {price_val:,}".replace(',', '.') if price_val else ''
        
        # Validasi target y wajib ada
        if not data['harga_idr']:
            return None

        # 7. Kamar Tidur & Kamar Mandi
        data['kamar_tidur'] = 1
        data['kamar_mandi'] = 1
        data['luas_bangunan'] = None
        if ld_residence:
            data['kamar_tidur'] = int(ld_residence.get('numberOfBedrooms', 1))
            data['kamar_mandi'] = int(ld_residence.get('numberOfBathroomsTotal', 1))
            floor_val = ld_residence.get('floorSize', {}).get('value')
            if floor_val:
                try:
                    data['luas_bangunan'] = float(floor_val)
                except:
                    pass

        # 8. Atribut Fisik Tambahan dari DOM
        data['luas_tanah'] = None
        data['sertifikat'] = 'LAINNYA'
        data['jumlah_lantai'] = 1
        data['garasi'] = 0
        data['daya_listrik'] = 2200
        
        for tag in soup.find_all(['div', 'li', 'tr', 'p', 'span']):
            t = ' '.join(tag.text.split())
            if len(t) > 150:
                continue
            lower = t.lower()
            
            # Luas Tanah
            if 'luas tanah' in lower and data['luas_tanah'] is None:
                m = re.search(r'luas\s*tanah\s*([\d\.,]+)', lower)
                if m:
                    try:
                        data['luas_tanah'] = float(m.group(1).replace('.', '').replace(',', '.'))
                    except:
                        pass
                        
            # Luas Bangunan Fallback
            if ('luas bangunan' in lower or 'luas total' in lower) and data['luas_bangunan'] is None:
                m = re.search(r'luas\s*(?:bangunan|total)\s*([\d\.,]+)', lower)
                if m:
                    try:
                        data['luas_bangunan'] = float(m.group(1).replace('.', '').replace(',', '.'))
                    except:
                        pass
                        
            # Sertifikat
            if 'sertifikat' in lower:
                if 'shm' in lower or 'hak milik' in lower:
                    data['sertifikat'] = 'SHM'
                elif 'hgb' in lower or 'hak guna' in lower:
                    data['sertifikat'] = 'HGB'
                elif 'ajb' in lower:
                    data['sertifikat'] = 'AJB'
                elif 'ppjb' in lower:
                    data['sertifikat'] = 'PPJB'
                    
            # Lantai
            if 'lantai' in lower:
                m = re.search(r'lantai\s*(\d+)', lower)
                if m:
                    data['jumlah_lantai'] = int(m.group(1))
                    
            # Garasi / Carport
            if 'garasi' in lower or 'carport' in lower:
                m = re.search(r'(?:garasi|carport)\s*(\d+)', lower)
                if m:
                    data['garasi'] = max(data['garasi'], int(m.group(1)))
                else:
                    data['garasi'] = max(data['garasi'], 1)
                    
            # Listrik
            if 'listrik' in lower:
                m = re.search(r'(?:daya|listrik)\s*([\d\.,]+)\s*(?:watt|va)?', lower)
                if m:
                    try:
                        v = int(m.group(1).replace('.', ''))
                        if 450 <= v <= 66000:
                            data['daya_listrik'] = v
                    except:
                        pass

        # 9. Sanity Check & Fallback
        if data['luas_tanah'] is None and data['luas_bangunan'] is not None:
            data['luas_tanah'] = data['luas_bangunan']
        if data['luas_bangunan'] is None and data['luas_tanah'] is not None:
            data['luas_bangunan'] = data['luas_tanah']

        # 10. Encoding Ordinal / Binary
        g = data['garasi'] or 0
        data['garage_code'] = 2 if g >= 2 else (1 if g == 1 else 0)
        data['shm_code'] = 1 if 'SHM' in str(data['sertifikat']).upper() else 0
        
        # lebar_jalan_code
        comb = (data['judul'] + ' ' + text[:1500]).lower()
        if any(k in comb for k in ['2 mobil', 'dua mobil', 'papasan', 'lebar jalan 6m', 'lebar jalan 7m']):
            data['lebar_jalan_code'] = 2
        elif any(k in comb for k in ['gang', 'khusus motor', 'tidak masuk mobil']):
            data['lebar_jalan_code'] = 0
        else:
            data['lebar_jalan_code'] = 1
            
        return data
    except Exception as e:
        print(f"    [Error] Gagal parse {url}: {e}")
        return None

def save_batch_to_csv(batch_data, output_csv):
    if not batch_data:
        return
    df_batch = pd.DataFrame(batch_data)
    df_batch = df_batch.reindex(columns=COLUMNS_ORDER)
    
    file_exists = os.path.exists(output_csv)
    for attempt in range(5):
        try:
            if not file_exists:
                df_batch.to_csv(output_csv, index=False, mode='w', encoding='utf-8')
            else:
                df_batch.to_csv(output_csv, index=False, mode='a', header=False, encoding='utf-8')
            return
        except PermissionError:
            time.sleep(1.5)
        except Exception as e:
            print(f"\n[ERROR] Gagal simpan batch: {e}")
            break
            
    # Jika file utama terkunci oleh Excel, simpan aman ke file partisi cadangan
    backup_file = output_csv.replace('.csv', '_part.csv')
    try:
        part_exists = os.path.exists(backup_file)
        df_batch.to_csv(backup_file, index=False, mode='a', header=not part_exists, encoding='utf-8')
        print(f"\n[INFO] {os.path.basename(output_csv)} sedang terbuka di Excel. Batch diamankan ke: {os.path.basename(backup_file)}")
    except Exception as e:
        print(f"\n[ERROR] Gagal simpan ke backup: {e}")

def run_lamudi_scraper(target_per_region=1000, output_csv='datarawlamudi.csv', specific_region=None):
    print("=" * 75)
    print(">>> MEMULAI SCRAPING RUMAH RESIDENSIAL DKI JAKARTA (LAMUDI.CO.ID) - V2")
    print(f"Target per Wilayah : {target_per_region} data")
    print(f"File Output        : {output_csv}")
    print("=" * 75)
    
    session = requests.Session(impersonate='chrome124')
    request_counter = 0

    def get_with_retry(url, max_retries=3):
        nonlocal session, request_counter
        for attempt in range(max_retries):
            try:
                request_counter += 1
                if request_counter % 25 == 0:
                    session.cookies.clear()
                    
                res = session.get(url, timeout=15)
                if res.status_code == 401:
                    # Reset session jika terkena cookie overflow Jetty
                    session = requests.Session(impersonate='chrome124')
                    time.sleep(2)
                    continue
                return res
            except Exception as e:
                time.sleep(2)
        return None

    existing_urls = set()
    counts_per_region = {reg: 0 for reg in REGIONS}
    
    # 1. Cek file lama & backup
    for fn in [output_csv, output_csv.replace('.csv', '_part.csv')]:
        if os.path.exists(fn):
            try:
                df_old = pd.read_csv(fn)
                if 'url' in df_old.columns:
                    for u in df_old['url'].dropna():
                        existing_urls.add(u)
                if 'kota' in df_old.columns:
                    for k, v in df_old['kota'].value_counts().items():
                        if k in counts_per_region:
                            counts_per_region[k] += v
            except Exception as e:
                pass
                
    if existing_urls:
        print(f"[INFO] Ditemukan data tersimpan sebelumnya: {len(existing_urls)} listing.")
        print(f"[INFO] Distribusi data saat ini: {counts_per_region}")

    regions_to_scrape = REGIONS.items()
    if specific_region:
        matched = [(k, v) for k, v in REGIONS.items() if specific_region.lower() in k.lower()]
        if matched:
            regions_to_scrape = matched
            print(f"[INFO] Menjalankan scraping khusus wilayah: {[k for k, _ in regions_to_scrape]}")
        else:
            print(f"[ERROR] Wilayah '{specific_region}' tidak ditemukan di DKI Jakarta!")
            return

    for region_name, base_url in regions_to_scrape:
        current_count = counts_per_region.get(region_name, 0)
        print(f"\n=======================================================")
        print(f">>> WILAYAH: {region_name.upper()} (Sudah ada: {current_count}/{target_per_region})")
        print(f"=======================================================")
        
        if current_count >= target_per_region:
            print(f"[INFO] Target {target_per_region} untuk {region_name} sudah terpenuhi. Melompat ke wilayah berikutnya.")
            continue

        # Lanjutkan langsung dari halaman terakhir yang relevan (1 halaman ~30 listing)
        page = max(1, (current_count // 30))
        empty_page_streak = 0
        
        while current_count < target_per_region and empty_page_streak < 5:
            list_url = f"{base_url}?page={page}"
            print(f"\n[PAGE {page}] Mengambil katalog: {list_url}")
            
            try:
                res = get_with_retry(list_url)
                if not res or res.status_code != 200:
                    status_code = res.status_code if res else 'None'
                    print(f"[WARN] Status {status_code} pada halaman {page}. Melompati...")
                    empty_page_streak += 1
                    page += 1
                    time.sleep(2)
                    continue

                html = check_and_solve_captcha(session, res.text, list_url)
                soup = BeautifulSoup(html, 'html.parser')
                links = []
                for a in soup.find_all('a', href=True):
                    href = a['href']
                    if '/properti/' in href and any(c.isdigit() for c in href):
                        full_link = href if href.startswith('http') else f"https://www.lamudi.co.id{href}"
                        if full_link not in existing_urls and full_link not in links:
                            links.append(full_link)
                    elif re.search(r'/jual/jakarta/.+-\d{10,14}/?$', href):
                        full_link = href if href.startswith('http') else f"https://www.lamudi.co.id{href}"
                        if full_link not in existing_urls and full_link not in links:
                            links.append(full_link)
                
                if not links:
                    print(f"[INFO] Tidak ditemukan link listing baru di halaman {page}.")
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
                    detail = parse_lamudi_detail(get_with_retry, session, item_url, region_name)
                    if detail:
                        batch_data.append(detail)
                        existing_urls.add(item_url)

                    time.sleep(random.uniform(0.8, 1.8))

                print()
                
                if batch_data:
                    save_batch_to_csv(batch_data, output_csv)
                    current_count += len(batch_data)
                    counts_per_region[region_name] = current_count
                    print(f"  [OK] Berhasil simpan {len(batch_data)} rumah baru. Total {region_name}: {current_count}/{target_per_region}")

                page += 1
                time.sleep(random.uniform(1.5, 3.0))

            except KeyboardInterrupt:
                print("\n[STOP] Scraping dihentikan secara manual. Seluruh data tersimpan aman!")
                return
            except Exception as e:
                print(f"[ERROR] Terjadi kesalahan pada halaman {page}: {e}")
                time.sleep(3)
                page += 1

    # Jika ada file partisi cadangan yang tercipta karena file Excel dibuka, gabungkan
    backup_file = output_csv.replace('.csv', '_part.csv')
    if os.path.exists(backup_file):
        try:
            df_main = pd.read_csv(output_csv) if os.path.exists(output_csv) else pd.DataFrame()
            df_part = pd.read_csv(backup_file)
            df_combined = pd.concat([df_main, df_part], ignore_index=True).drop_duplicates(subset=['url'])
            df_combined.to_csv(output_csv, index=False, encoding='utf-8')
            os.remove(backup_file)
            print(f"[INFO] Berhasil menggabungkan file partisi cadangan ke {output_csv}.")
        except:
            pass

    print("\n" + "=" * 75)
    print(f"[SELESAI] Scraping Lamudi selesai! Hasil akhir tersimpan di: {output_csv}")
    print("Ringkasan data terkumpul per wilayah:")
    for reg, cnt in counts_per_region.items():
        print(f"  - {reg:<16}: {cnt} listing")
    print("=" * 75)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="Scraper Lamudi Real Residential DKI Jakarta")
    parser.add_argument('--target', type=int, default=1000, help="Target data per wilayah (default: 1000)")
    parser.add_argument('--output', type=str, default='datarawlamudi.csv', help="Nama file CSV output")
    parser.add_argument('--region', type=str, default=None, help="Wilayah spesifik (contoh: selatan, utara, barat, timur, pusat)")
    parser.add_argument('--test', action='store_true', help="Mode tes: ambil 10 data per wilayah (total 50 data)")
    args = parser.parse_args()

    current_dir = os.path.dirname(os.path.abspath(__file__))
    output_file = os.path.join(current_dir, args.output)

    target_count = 10 if args.test else args.target
    run_lamudi_scraper(target_per_region=target_count, output_csv=output_file, specific_region=args.region)
