import datetime
import json
import os
import re
import requests
from playwright.sync_api import sync_playwright

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["MY_CHAT_ID"]
STORAGE_JSON = os.environ["PFWGO_STORAGE"]

TARGET_LANGKAH = 6000
STATE_FILE = "last_notified.txt"

wib = datetime.timezone(datetime.timedelta(hours=7))
hari_ini = str(datetime.datetime.now(wib).date())

def kirim_telegram(pesan):
    requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
        json={"chat_id": CHAT_ID, "text": pesan},
    )

# Lewati pengecekan jika hari ini sudah pernah dikirimi notifikasi
if os.path.exists(STATE_FILE):
    with open(STATE_FILE, "r") as f:
        if f.read().strip() == hari_ini:
            print("Hari ini sudah kirim notifikasi. Skip.")
            exit(0)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )

    # Suntikkan sesi login Local Storage sebelum web dibuka
    storage_data = json.loads(STORAGE_JSON)
    init_js = "".join(
        f"window.localStorage.setItem({json.dumps(k)}, {json.dumps(v)});"
        for k, v in storage_data.items()
    )
    context.add_init_script(init_js)

    page = context.new_page()
    page.goto("https://pfwgo.com/#/", wait_until="domcontentloaded", timeout=30000)

    try:
        page.wait_for_selector("text=Langkah Hari Ini", timeout=20000)
        page.wait_for_timeout(3000)  # Tunggu 3 detik sampai angka dekripsi selesai muncul

        teks_layar = page.inner_text("body")
        cocok = re.search(r"Langkah Hari Ini\s*(\d+)", teks_layar)

        if cocok:
            langkah = int(cocok.group(1))
            print(f"Langkah terbaca: {langkah}")

            if langkah >= TARGET_LANGKAH:
                kirim_telegram(
                    f"🎉 Target tercapai! Langkah kamu sudah {langkah:,}.\n"
                    f"Langsung buka https://pfwgo.com buat claim sekarang!"
                )
                with open(STATE_FILE, "w") as f:
                    f.write(hari_ini)
        else:
            print("Teks ditemukan, tapi angka langkah gagal terbaca.")

    except Exception as e:
        print(f"Gagal memuat beranda: {e}")
        kirim_telegram(
            "⚠️ Robot gagal membuka beranda pfwgo.com (kemungkinan sesi login habis). "
            "Update Secret PFWGO_STORAGE di GitHub."
        )
        with open(STATE_FILE, "w") as f:
            f.write(hari_ini)

    finally:
        browser.close()
