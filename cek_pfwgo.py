import datetime
import json
import os
import re
import requests
from playwright.sync_api import sync_playwright

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"].strip()
CHAT_ID = os.environ["MY_CHAT_ID"].strip()
STORAGE_JSON = os.environ.get("PFWGO_STORAGE", "").strip()
PFWGO_PHONE = os.environ.get("PFWGO_PHONE", "").strip()
PFWGO_PASS = os.environ.get("PFWGO_PASS", "").strip()

TARGET_NOTIF = 6000
TARGET_STOP = 6500
STATE_FILE = "last_notified.txt"

wib = datetime.timezone(datetime.timedelta(hours=7))
hari_ini = str(datetime.datetime.now(wib).date())

def kirim_telegram(pesan):
    res = requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
        json={"chat_id": CHAT_ID, "text": pesan},
        timeout=15,
    )
    if not res.ok:
        raise RuntimeError(f"Gagal kirim ke Telegram: {res.text}")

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
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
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
        teks_awal = page.inner_text("body")
        if "Selamat datang kembali" in teks_awal or "Kata sandi" in teks_awal:
            print("Sesi login habis, mencoba auto-login...")
            if not PFWGO_PHONE or not PFWGO_PASS:
                raise RuntimeError("Sesi login habis dan Secret PFWGO_PHONE / PFWGO_PASS belum diisi.")

            inputs = page.locator("input:visible")
            inputs.nth(0).fill(PFWGO_PHONE)
            inputs.nth(1).fill(PFWGO_PASS)
            page.get_by_text("Masuk", exact=True).first.click()
            page.wait_for_timeout(5000)

        page.wait_for_selector("text=Langkah Hari Ini", timeout=20000)
        page.wait_for_timeout(35000)

        teks_layar = page.inner_text("body")
        cocok = re.search(r"Langkah Hari Ini\s*([\d.,]+)", teks_layar)

        if cocok:
            angka_bersih = re.sub(r"[^\d]", "", cocok.group(1))
            langkah = int(angka_bersih) if angka_bersih else 0
            print(f"Langkah terbaca di layar: {langkah}")

            if langkah >= TARGET_NOTIF and not sudah_notif:
                kirim_telegram(
                    f"🎉 Target tercapai! Langkah kamu sudah {langkah:,}.\n"
                    f"Langsung buka https://pfwgo.com buat claim sekarang!"
                )
                with open(STATE_FILE, "w") as f:
                    f.write(f"NOTIFIED:{hari_ini}")

            if langkah > TARGET_STOP:
                print(f"Langkah sudah {langkah} (> {TARGET_STOP}). Mengaktifkan auto-stop hari ini.")
                with open(STATE_FILE, "w") as f:
                    f.write(f"STOP:{hari_ini}")
        else:
            print("Teks ditemukan, tapi angka gagal terbaca.")

    except Exception as e:
        print(f"Gagal memproses halaman: {e}")
        kirim_telegram(f"⚠️ Bot gagal masuk ke beranda pfwgo.com:\n{e}")
        raise

    finally:
        browser.close()
