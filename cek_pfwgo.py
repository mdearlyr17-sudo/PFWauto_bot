import datetime
import json
import os
import random
import re
import time
import requests
from playwright.sync_api import sync_playwright

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"].strip()
CHAT_ID = os.environ["MY_CHAT_ID"].strip()
STORAGE_JSON = os.environ.get("PFWGO_STORAGE", "").strip()
PFWGO_PHONE = os.environ.get("PFWGO_PHONE", "").strip()
PFWGO_PASS = os.environ.get("PFWGO_PASS", "").strip()

TARGET_NOTIF = 6000
TARGET_STOP = 6500
DURASI_SESI_DETIK = 37 * 60  # 37 menit per sesi
INTERVAL_CEK_DETIK = 30      # Gerak layar & cek angka tiap 30 detik
STATE_FILE = "last_notified.txt"

wib = datetime.timezone(datetime.timedelta(hours=7))

def tanggal_wib():
    return str(datetime.datetime.now(wib).date())

def kirim_telegram(pesan):
    res = requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
        json={"chat_id": CHAT_ID, "text": pesan},
        timeout=15,
    )
    if not res.ok:
        raise RuntimeError(f"Gagal kirim ke Telegram: {res.text}")

def proses_login(page):
    teks = page.inner_text("body")
    if "Selamat datang kembali" in teks or "Kata sandi" in teks:
        print("Sesi login habis, mencoba auto-login...")
        if not PFWGO_PHONE or not PFWGO_PASS:
            raise RuntimeError("Sesi login habis dan Secret PFWGO_PHONE / PFWGO_PASS belum diisi.")
        inputs = page.locator("input:visible")
        inputs.nth(0).fill(PFWGO_PHONE)
        inputs.nth(1).fill(PFWGO_PASS)
        page.get_by_text("Masuk", exact=True).first.click()
        page.wait_for_timeout(5000)

hari_ini = tanggal_wib()
status_hari_ini = ""
if os.path.exists(STATE_FILE):
    with open(STATE_FILE, "r") as f:
        status_hari_ini = f.read().strip()

if status_hari_ini == f"STOP:{hari_ini}":
    print("Langkah hari ini sudah > 6.500. Bot auto-stop sampai besok.")
    exit(0)

sudah_notif = status_hari_ini == f"NOTIFIED:{hari_ini}"

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(
        viewport={"width": 1280, "height": 720},
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    )

    if STORAGE_JSON:
        try:
            storage_data = json.loads(STORAGE_JSON)
            init_js = "".join(
                f"window.localStorage.setItem({json.dumps(k)}, {json.dumps(v)});"
                for k, v in storage_data.items()
            )
            context.add_init_script(init_js)
        except Exception as e:
            print(f"Lewati suntik LocalStorage: {e}")

    page = context.new_page()
    page.goto("https://pfwgo.com/#/", wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(4000)

    try:
        proses_login(page)
        page.wait_for_selector("text=Langkah Hari Ini", timeout=20000)
        print("Berhasil masuk beranda. Memulai sesi aktif selama 37 menit...")

        mulai = time.time()
        putaran = 0

        while (time.time() - mulai) < DURASI_SESI_DETIK:
            putaran += 1
            hari_ini = tanggal_wib()

            # Simulasi aktivitas pengguna agar tab tidak dianggap idle
            page.mouse.move(random.randint(150, 500), random.randint(150, 450))
            page.evaluate("window.scrollBy(0, 150)")
            page.wait_for_timeout(1000)
            page.evaluate("window.scrollBy(0, -150)")

            # Antisipasi jika tiba-tiba logout di tengah sesi
            proses_login(page)

            teks_layar = page.inner_text("body")
            cocok = re.search(r"Langkah Hari Ini\s*([\d.,]+)", teks_layar)

            if cocok:
                angka_bersih = re.sub(r"[^\d]", "", cocok.group(1))
                langkah = int(angka_bersih) if angka_bersih else 0

                if putaran == 1 or putaran % 4 == 0:
                    menit_jalan = int((time.time() - mulai) // 60)
                    print(f"[Menit ke-{menit_jalan}] Langkah terbaca: {langkah}")

                if langkah >= TARGET_NOTIF and not sudah_notif:
                    kirim_telegram(
                        f"🎉 Target tercapai! Langkah kamu sudah {langkah:,}.\n"
                        f"Langsung buka https://pfwgo.com buat claim sekarang!"
                    )
                    with open(STATE_FILE, "w") as f:
                        f.write(f"NOTIFIED:{hari_ini}")
                    sudah_notif = True

                if langkah > TARGET_STOP:
                    print(f"Langkah sudah {langkah} (> {TARGET_STOP}). Auto-stop lebih awal!")
                    with open(STATE_FILE, "w") as f:
                        f.write(f"STOP:{hari_ini}")
                    break

            time.sleep(INTERVAL_CEK_DETIK)

        print("Sesi selesai.")

    except Exception as e:
        print(f"Gagal memproses halaman: {e}")
        kirim_telegram(f"⚠️ Bot gagal memproses pfwgo.com:\n{e}")
        raise

    finally:
        browser.close()
