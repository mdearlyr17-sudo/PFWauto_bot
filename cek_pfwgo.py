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

TARGET_CLAIM = 6000
TARGET_STOP = 6500
DURASI_SESI_DETIK = 37 * 60  # 37 menit per sesi
INTERVAL_CEK_DETIK = 30      # Gerak layar & cek angka tiap 30 detik
STATE_FILE = os.environ.get("STATE_FILE", "last_notified.txt").strip()
ACCOUNT_NAME = os.environ.get("ACCOUNT_NAME", "Akun 1").strip()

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

def tutup_semua_popup(page):
    for _ in range(4):
        btn_tutup = page.get_by_text(re.compile(r"^\s*tutup\s*$", re.I)).locator("visible=true")
        if btn_tutup.count() == 0:
            break
        try:
            btn_tutup.last.click(timeout=2500)
            print(f"[{ACCOUNT_NAME}] Menutup popup di layar...")
            page.wait_for_timeout(800)
        except Exception:
            try:
                btn_tutup.first.click(timeout=2500)
                print(f"[{ACCOUNT_NAME}] Menutup popup di layar...")
                page.wait_for_timeout(800)
            except Exception:
                break

    page.evaluate("""() => {
        const overlays = document.querySelectorAll('.app-download-mask, .app-download-modal');
        overlays.forEach(el => {
            el.style.setProperty('display', 'none', 'important');
            el.style.setProperty('pointer-events', 'none', 'important');
        });
    }""")

def proses_login(page):
    teks = page.inner_text("body")
    if "Selamat datang kembali" in teks or "Kata sandi" in teks:
        print(f"[{ACCOUNT_NAME}] Sesi login habis, mencoba auto-login...")
        if not PFWGO_PHONE or not PFWGO_PASS:
            raise RuntimeError(f"[{ACCOUNT_NAME}] Sesi login habis dan Secret PHONE / PASS belum diisi.")
        inputs = page.locator("input:visible")
        inputs.nth(0).fill(PFWGO_PHONE)
        inputs.nth(1).fill(PFWGO_PASS)
        page.get_by_text("Masuk", exact=True).locator("visible=true").first.click()
        page.wait_for_timeout(6000)

def ambil_total_vp(page):
    """Membaca angka VP di pojok kanan atas layar (misal: 47.936,6)."""
    try:
        teks_body = page.inner_text("body")
        bagian_atas = teks_body.split("Langkah Hari Ini")[0] if "Langkah Hari Ini" in teks_body else teks_body[:400]
        cocok = re.search(r"(\d{1,3}(?:\.\d{3})*,\d+)", bagian_atas)
        if cocok:
            return cocok.group(1)
        cocok_alt = re.search(r"(\d{1,3}(?:,\d{3})*\.\d+)", bagian_atas)
        if cocok_alt:
            return cocok_alt.group(1)
    except Exception as e:
        print(f"[{ACCOUNT_NAME}] Gagal membaca total VP di pojok kanan atas: {e}")
    return "-"

def vp_bisa_ditebus_nol(page):
    """Mengembalikan True jika 'VP yang dapat ditebus' bernilai 0."""
    try:
        teks = page.inner_text("body")
        cocok = re.search(
            r"VP yang dapat ditebus\s*[\d.,]+\s*[xX×]\s*[\d.,]+\s*=\s*([\d.,]+)",
            teks,
            re.I,
        )
        if cocok:
            digit = re.sub(r"[^\d]", "", cocok.group(1))
            return bool(digit) and int(digit) == 0
    except Exception as e:
        print(f"[{ACCOUNT_NAME}] Gagal cek VP yang dapat ditebus: {e}")
    return False

def coba_auto_claim(page):
    tutup_semua_popup(page)
    print(f"[{ACCOUNT_NAME}] Mencoba klik tombol 'Tukarkan VP'...")

    btn_tukar = page.locator("uni-button.exchange-btn, .exchange-btn").locator("visible=true").first
    if btn_tukar.count() == 0:
        btn_tukar = page.get_by_text(re.compile(r"tukarkan\s*vp", re.I)).locator("visible=true").first

    btn_tukar.scroll_into_view_if_needed(timeout=5000)
    btn_tukar.click(timeout=5000)
    page.wait_for_timeout(2500)

    teks_popup1 = page.inner_text("body")
    if "Penukaran VP Terkonfirmasi" in teks_popup1 or "ingin menukarkan" in teks_popup1:
        print(f"[{ACCOUNT_NAME}] Popup konfirmasi muncul, menekan tombol 'Oke'...")
        btn_konfirmasi = page.get_by_text(re.compile(r"^\s*oke\s*$", re.I)).locator("visible=true").first
        btn_konfirmasi.click(timeout=5000)
        page.wait_for_timeout(3000)

    teks_popup2 = page.inner_text("body")
    if "Penukaran berhasil" not in teks_popup2:
        raise RuntimeError("Popup 'Penukaran berhasil' tidak muncul setelah konfirmasi.")

    vp_cocok = re.search(r"Penukaran berhasil\s*([\d.,]+\s*VP)", teks_popup2, re.I)
    if not vp_cocok:
        vp_cocok = re.search(r"([\d.,]+\s*VP)", teks_popup2, re.I)
    info_vp = vp_cocok.group(1) if vp_cocok else "VP harian"

    btn_oke_akhir = page.get_by_text(re.compile(r"^\s*oke\s*$", re.I)).locator("visible=true").first
    btn_oke_akhir.click(timeout=5000)
    page.wait_for_timeout(3000)

    tutup_semua_popup(page)
    total_vp = ambil_total_vp(page)
    return info_vp, total_vp

hari_ini = tanggal_wib()
status_hari_ini = ""
if os.path.exists(STATE_FILE):
    with open(STATE_FILE, "r") as f:
        status_hari_ini = f.read().strip()

if status_hari_ini == f"STOP:{hari_ini}":
    print(f"[{ACCOUNT_NAME}] Target hari ini sudah selesai & diklaim. Bot auto-stop sampai besok.")
    exit(0)

sudah_notif = status_hari_ini == f"NOTIFIED:{hari_ini}"

with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=True,
        args=["--disable-blink-features=AutomationControlled"],
    )
    context = browser.new_context(
        viewport={"width": 390, "height": 844},
        user_agent="Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.6099.144 Mobile Safari/537.36",
        is_mobile=True,
        has_touch=True,
        timezone_id="Asia/Jakarta",
    )

    init_scripts = ["Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"]
    if STORAGE_JSON:
        try:
            storage_data = json.loads(STORAGE_JSON)
            print(f"[{ACCOUNT_NAME}] Secret STORAGE terbaca ({len(storage_data)} key).")
            set_items = "".join(
                f"window.localStorage.setItem({json.dumps(k)}, {json.dumps(v)});"
                for k, v in storage_data.items()
            )
            init_scripts.append(
                f"if (!window.sessionStorage.getItem('__pfw_init')) {{"
                f"window.sessionStorage.setItem('__pfw_init', '1');"
                f"{set_items}"
                f"}}"
            )
        except Exception as e:
            print(f"[{ACCOUNT_NAME}] Lewati suntik LocalStorage: {e}")
    else:
        print(f"[{ACCOUNT_NAME}] Secret STORAGE kosong, akan pakai auto-login jika diminta.")
    context.add_init_script("".join(init_scripts))

    page = context.new_page()

    # Log diagnosa Console (khusus simulator H5 & error) + error HTTP
    page.on(
        "console",
        lambda msg: print(f"[CONSOLE {msg.type}] {msg.text}")
        if msg.type == "error" or any(k in msg.text for k in ["H5模拟器", "GET_USER_DATA", "App ", "step", "Step", "步"])
        else None,
    )
    page.on("pageerror", lambda err: print(f"[PAGEERROR] {err}"))
    page.on(
        "response",
        lambda res: print(f"[HTTP {res.status}] {res.url}")
        if res.status >= 400 and "favicon" not in res.url
        else None,
    )

    page.goto("https://pfwgo.com/#/", wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(4000)

    try:
        proses_login(page)
        page.wait_for_selector("text=Langkah Hari Ini", timeout=25000)
        tutup_semua_popup(page)

        info_diag = page.evaluate("""() => ({
            visibility: document.visibilityState,
            tz: Intl.DateTimeFormat().resolvedOptions().timeZone,
            lsKeys: Object.keys(localStorage)
        })""")
        print(f"[{ACCOUNT_NAME}] Diag: visibility={info_diag['visibility']}, tz={info_diag['tz']}, lsKeys={info_diag['lsKeys']}")
        print(f"[{ACCOUNT_NAME}] Berhasil masuk beranda (Mode Mobile). Memulai sesi aktif selama 37 menit...")

        mulai = time.time()
        putaran = 0
        langkah_awal = None
        sudah_reload_pancingan = False

        while (time.time() - mulai) < DURASI_SESI_DETIK:
            putaran += 1
            hari_ini = tanggal_wib()

            page.mouse.move(random.randint(80, 300), random.randint(150, 600))
            page.evaluate("window.scrollBy(0, 140)")
            page.wait_for_timeout(1000)
            page.evaluate("window.scrollBy(0, -140)")

            proses_login(page)
            tutup_semua_popup(page)

            teks_layar = page.inner_text("body")
            cocok = re.search(r"Langkah Hari Ini\s*([\d.,]+)", teks_layar)

            if cocok:
                angka_bersih = re.sub(r"[^\d]", "", cocok.group(1))
                langkah = int(angka_bersih) if angka_bersih else 0

                if langkah_awal is None:
                    langkah_awal = langkah

                if putaran == 6 and langkah == langkah_awal and not sudah_reload_pancingan:
                    print(f"[{ACCOUNT_NAME}] Langkah belum bergerak di menit ke-3, simpan screenshot & reload...")
                    try:
                        page.screenshot(path="debug_layar.png", full_page=True)
                    except Exception as se:
                        print(f"[{ACCOUNT_NAME}] Gagal ambil screenshot: {se}")
                    page.reload(wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_timeout(4000)
                    tutup_semua_popup(page)
                    sudah_reload_pancingan = True
                    continue

                if putaran == 1 or putaran % 4 == 0:
                    menit_jalan = int((time.time() - mulai) // 60)
                    print(f"[{ACCOUNT_NAME}] [Menit ke-{menit_jalan}] Langkah terbaca: {langkah}")

                if langkah >= TARGET_CLAIM:
                    if vp_bisa_ditebus_nol(page):
                        page.wait_for_timeout(2000)  # Pastikan bukan 0 sementara saat halaman baru dimuat
                        if vp_bisa_ditebus_nol(page):
                            total_vp = ambil_total_vp(page)
                            print(f"[{ACCOUNT_NAME}] Langkah {langkah}, VP yang dapat ditebus = 0 (sudah diklaim). Auto-stop.")
                            kirim_telegram(
                                f"ℹ️ [{ACCOUNT_NAME}] Sudah ter-claim hari ini!\n"
                                f"Langkah: {langkah:,}\n"
                                f"VP yang dapat ditebus: 0\n"
                                f"Total VP sekarang: {total_vp} 🔥"
                            )
                            with open(STATE_FILE, "w") as f:
                                f.write(f"STOP:{hari_ini}")
                            break

                    try:
                        hasil_vp, total_vp = coba_auto_claim(page)
                        print(f"[{ACCOUNT_NAME}] Auto-claim sukses ({hasil_vp}) di {langkah} langkah! Total VP: {total_vp}")
                        kirim_telegram(
                            f"✅ [{ACCOUNT_NAME}] Auto-claim berhasil!\n"
                            f"Langkah: {langkah:,}\n"
                            f"Reward diklaim: {hasil_vp}\n"
                            f"Total VP sekarang: {total_vp} 🔥"
                        )
                        with open(STATE_FILE, "w") as f:
                            f.write(f"STOP:{hari_ini}")
                        break
                    except Exception as claim_err:
                        print(f"[{ACCOUNT_NAME}] Percobaan auto-claim belum berhasil: {claim_err}")
                        if not sudah_notif:
                            kirim_telegram(
                                f"🎉 [{ACCOUNT_NAME}] Langkah sudah {langkah:,}, tapi auto-claim gagal klik otomatis.\n"
                                f"Silakan buka https://pfwgo.com untuk claim manual."
                            )
                            with open(STATE_FILE, "w") as f:
                                f.write(f"NOTIFIED:{hari_ini}")
                            sudah_notif = True

                if langkah > TARGET_STOP:
                    print(f"[{ACCOUNT_NAME}] Langkah sudah {langkah} (> {TARGET_STOP}). Auto-stop lebih awal!")
                    with open(STATE_FILE, "w") as f:
                        f.write(f"STOP:{hari_ini}")
                    break

            time.sleep(INTERVAL_CEK_DETIK)

        print(f"[{ACCOUNT_NAME}] Sesi selesai.")

    except Exception as e:
        try:
            page.screenshot(path="debug_layar.png", full_page=True)
            cuplikan = page.inner_text("body")[:250].replace("\n", " ")
            print(f"Teks layar saat error ({page.url}): {cuplikan}")
        except Exception:
            pass
        print(f"[{ACCOUNT_NAME}] Gagal memproses halaman: {e}")
        kirim_telegram(f"⚠️ [{ACCOUNT_NAME}] Bot gagal memproses pfwgo.com:\n{e}")
        raise

    finally:
        browser.close()
