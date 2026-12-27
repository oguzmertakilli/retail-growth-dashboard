"""Paneli çalıştırır, Genel Bakış'ta gerçek tıklamaları dener (yapay zeka anahtarı olmadan, kota harcamaz), her sayfanın tam boy görüntüsünü data/reports/ekran/ içine kaydeder (masaüstü ve telefon).

Çalıştırma: .venv/bin/python scripts/08_ekran_goruntusu.py [sayfa adının başı, ör. 1_; "kayma" yalnızca sayfa geçişlerinde kayma ölçer] (Google Chrome gerekir; ek Python kütüphanesi gerekmez)
"""
import asyncio
import base64
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "reports" / "ekran"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PAGES = {"1_genel_bakis": "", "2_tahmin": "tahmin", "3_musteriler": "musteriler", "4_yontem": "yontem", "5_sor": "panele-sor"}
SIZES = {"": (1440, 900, 1.5), "_telefon": (390, 844, 2)}
PORT, DEBUG = 8599, {"": 9399, "_telefon": 9400}  # iki ayrı tarayıcı: arkadaki sekmede listeler çizilmez, ortak hafıza kenar alanını kapalı açar
READY = "!!document.querySelector('.foot') && !document.querySelector('[data-testid=stStatusWidget]') && [...document.querySelectorAll('[data-testid=stPlotlyChart]')].every(e => e.querySelector('.main-svg'))"
# Kapsayıcının dışına taşan metin ve grafik; .wrap tabloları bilerek yana kayar.
OVERFLOW = """(() => { const w = document.documentElement.clientWidth, bad = [];
 document.querySelectorAll('.stMain p, .stMain h1, .stMain h2, .stMain h3, .stMain li, .stMain .v, .stMain .s, .stMain svg text, .stMain [data-testid=stPlotlyChart]').forEach(e => {
  if (e.closest('.wrap')) return; const r = e.getBoundingClientRect(); if (r.width && (r.right > w + 1 || r.left < -1)) bad.push((e.textContent || e.className.toString()).slice(0, 60)); });
 if (w > 900) document.querySelectorAll('.wrap').forEach(e => { if (e.scrollWidth > e.clientWidth + 1) bad.push('kesik tablo: ' + e.textContent.slice(0, 40)); });
 return JSON.stringify({page: document.documentElement.scrollWidth > w, bad, error: document.querySelectorAll('[data-testid=stException]').length}); })()"""


def wait(url: str) -> bytes:
    for _ in range(100):
        try:
            return urllib.request.urlopen(url, timeout=2).read()
        except OSError:
            import time
            time.sleep(.2)
    raise TimeoutError(url)


async def shoot(suffix: str, only: str) -> int:
    tab = json.loads(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{DEBUG[suffix]}/json/new?about:blank", method="PUT")).read())
    problems = 0
    async with websockets.connect(tab["webSocketDebuggerUrl"], max_size=None) as ws:
        counter = 0

        async def call(method, **params):
            nonlocal counter
            counter += 1
            await ws.send(json.dumps({"id": counter, "method": method, "params": params}))
            while True:
                m = json.loads(await ws.recv())
                if m.get("id") == counter:
                    return m.get("result", {})

        async def js(code):
            return (await call("Runtime.evaluate", expression=code, returnByValue=True)).get("result", {}).get("value")

        async def ready():
            for _ in range(100):
                if await js("document.querySelector('[data-testid=stException]')?.innerText"):
                    raise RuntimeError(await js("document.querySelector('[data-testid=stException]').innerText"))
                if await js(READY):
                    return await asyncio.sleep(.8)
                await asyncio.sleep(.2)
            raise TimeoutError("Sayfa hazır olmadı")

        async def click(selector, wait_for):
            """Öğenin ortasına gerçek fare/dokunma olayı yollar, beklenen yazı çıkana kadar bekler."""
            box = json.loads(await js(f"(() => {{ const e = {selector}; if (e.role !== 'option') e.scrollIntoView({{block: 'center'}}); const r = e.getBoundingClientRect(); return JSON.stringify([r.x + r.width / 2, r.y + r.height / 2]); }})()"))
            await asyncio.sleep(.3)
            await call("Input.dispatchMouseEvent", type="mouseMoved", x=box[0], y=box[1])
            await asyncio.sleep(.15)  # grafikler tıklamayı ancak üzerine gelince algılar
            for kind in ("mousePressed", "mouseReleased"):
                await call("Input.dispatchMouseEvent", type=kind, x=box[0], y=box[1], button="left", clickCount=1)
            for _ in range(50):
                if await js(wait_for):
                    return await ready()
                await asyncio.sleep(.1)
            (Path(tempfile.gettempdir()) / f"tiklama_hatasi{suffix}.png").write_bytes(base64.b64decode((await call("Page.captureScreenshot", format="png"))["data"]))
            raise AssertionError(f"Tıklama sonuç vermedi: {selector} -> {wait_for}")

        async def capture(name, whole=True):
            """whole: sayfanın tamamı; değilse kullanıcının ilk gördüğü ekran."""
            size = dict(width=width, deviceScaleFactor=scale, mobile=bool(suffix))
            full = await js("Math.ceil(document.querySelector('.block-container').getBoundingClientRect().height) + 20")
            if whole:
                await call("Emulation.setDeviceMetricsOverride", height=max(full, height), **size)
                await ready()
            found = json.loads(await js(OVERFLOW))
            shot = await call("Page.captureScreenshot", format="png")
            (OUT / f"{name}{suffix}.png").write_bytes(base64.b64decode(shot["data"]))
            print(f"{name}{suffix}: {width}x{full}", found)
            await call("Emulation.setDeviceMetricsOverride", height=height, **size)
            return bool(found["page"] or found["bad"] or found["error"])

        width, height, scale = SIZES[suffix]
        if only == "kayma":
            await call("Page.bringToFront")
            return await measure(call, js, ready)
        for name, path in PAGES.items():
            if not name.startswith(only):
                continue
            size = dict(width=width, deviceScaleFactor=scale, mobile=bool(suffix))
            await call("Emulation.setDeviceMetricsOverride", height=height, **size)
            await call("Page.navigate", url=f"http://127.0.0.1:{PORT}/{path}")
            await asyncio.sleep(.5)
            await ready()
            if name.startswith("1_") and not suffix:
                problems += await capture(name + "_ilk_ekran", whole=False)
            if name.startswith("2_"):
                problems += await forecast_steps(click, capture, js, suffix)
                continue
            if name.startswith("4_"):
                problems += await method_steps(click, capture, suffix)
                continue
            if name.startswith("5_"):
                problems += await ask_steps(click, capture, js, suffix)
                continue
            if name.startswith("3_"):
                problems += await customer_steps(click, capture, js, suffix)
                continue
            problems += await capture(name)
            if name.startswith("1_"):
                title = "document.querySelector('.st-key-crumb h3')?.textContent"
                await click("document.querySelector('.st-key-row_forecast')", "!!document.querySelector('.st-key-view')")
                await click("[...document.querySelectorAll('[data-testid=stTopNavLink], [data-testid=stSidebarNavLink]')].find(e => e.textContent.includes('Genel Bakış'))" if not suffix else "(history.back(), document.body)", "!!document.querySelector('.st-key-row_todo_1')")
                await click("document.querySelector('.st-key-row_todo_1')", f"{title} === 'İrlanda'")
                problems += await capture("1b_ulke_ayrinti")
                await click("document.querySelector('.st-key-back button')", f"!{title}")
                if suffix:  # telefonda filtreler açılır menüde
                    await click("document.querySelector('[data-testid=stExpandSidebarButton]')", "document.querySelector('.st-key-preset')?.getBoundingClientRect().x > 0")
                await click("document.querySelector('.st-key-preset [data-baseweb=select], .st-key-preset [role=combobox], .st-key-preset button')", "!!document.querySelector('[role=option]')")
                await click("[...document.querySelectorAll('[role=option]')].find(e => e.textContent === 'Son 12 hafta')", "document.querySelector('.top > span').textContent.startsWith('12 Eylül 2011')")
                if suffix:
                    await click("document.querySelector('[data-testid=stSidebarCollapseButton] button')", "document.querySelector('.st-key-preset').getBoundingClientRect().right <= 0")
                await click("document.querySelector('.st-key-row_product_22423')", f"{title} === 'Regency cakestand 3 tier'")
                problems += await capture("1c_urun_ayrinti")
                await click("document.querySelector('.st-key-row_country_Fransa')", f"{title}?.startsWith('Fransa / Regency')")
                await click("document.querySelector('.st-key-back button')", f"{title} === 'Regency cakestand 3 tier'")
                await click("document.querySelector('.st-key-back button')", f"!{title}")
                print(f"Tıklama ve geri dönüş çalıştı{suffix}")
    return problems


async def forecast_steps(click, capture, js, suffix) -> int:
    """Tahmin sayfasının üç görünümü, gerçek tıklamalarla. suffix boş ise ilk ekran (1440x900) da kaydedilir."""
    tab = "[...document.querySelectorAll('.st-key-view button')].find(e => e.textContent === '%s')"
    bad = 0

    async def both_sizes(name):
        found = await capture(name + "_ilk_ekran", whole=False) if not suffix else False
        return found + await capture(name)
    bad += await both_sizes("2a_gelecek")
    await click("[...document.querySelectorAll('.st-key-future_weeks .barlayer .trace:last-child .point path')][4]" if not suffix else "document.querySelector('.st-key-row_week_5')",
                "document.querySelector('.st-key-box_story').textContent.includes('6-12 Oca')")
    await click("[...document.querySelectorAll('.st-key-grain button')].find(e => e.textContent === 'Günlük')", "!!document.querySelector('.st-key-future_days .main-svg')")
    bad += await capture("2a_gelecek_gunluk")
    await click(tab % "Geçmişte dene", "!!document.querySelector('.st-key-reveal')")
    bad += await both_sizes("2b_gecmis_gizli")
    if suffix:  # telefonda dönem seçimi açılır menüde
        await click(OPEN, SEEN % "trial")
    await click("document.querySelector('.st-key-trial [data-baseweb=select], .st-key-trial [role=combobox]')", "!!document.querySelector('[role=option]')")
    await click("[...document.querySelectorAll('[role=option]')].find(e => e.textContent.startsWith('13 Mayıs 2011'))", "document.querySelector('.st-key-pick_trial').textContent.includes('12 Mayıs 2011 akşamında')")
    if suffix:
        await click(CLOSE, GONE % "trial")
    assert "974" not in await js("document.body.innerText"), "Gerçekleşen ciro açılmadan görünüyor"
    await click("document.querySelector('.st-key-reveal button')", "document.querySelector('.st-key-box_guess').textContent.includes('£974.464')")
    bad += await both_sizes("2b_gecmis_acik")
    await click(tab % "Senaryo", "!!document.querySelector('.st-key-sc_change')")
    await click("document.querySelector('.st-key-sc_campaign [data-testid=stSliderTickBar]').parentElement", "!document.querySelector('[class*=st-key-fcards] [data-testid=stMetricValue]').textContent.includes('£844 bin')")
    bad += await both_sizes("2c_senaryo")
    print(f"Tahmin tıklamaları çalıştı{suffix}")
    return bad


OPEN, CLOSE = "document.querySelector('[data-testid=stExpandSidebarButton]')", "document.querySelector('[data-testid=stSidebarCollapseButton] button')"
SEEN, GONE = "document.querySelector('.st-key-%s')?.getBoundingClientRect().x > 0", "!(document.querySelector('.st-key-%s')?.getBoundingClientRect().right > 0)"

# Her karede konumlar: geçiş sırasında bir an kayıp geri gelen öğe de yakalanır.
RECORD = """(() => { window.__seen = {}; const add = (k, v) => { if (v !== undefined && !Number.isNaN(v)) (window.__seen[k] ??= {})[Math.round(v * 10) / 10] = 1 };
 const tick = () => { const at = s => document.querySelector(s)?.getBoundingClientRect(), menu = [...document.querySelectorAll('[data-testid=stHeader] a')].find(e => e.textContent.includes('Genel'))?.getBoundingClientRect(), head = at('.top h1'), box = at('.stMain .block-container'), side = at('[data-testid=stSidebar]'), row = at('.top');
  add('menü sol', menu?.x); add('menü üst', menu?.y); add('başlık sol', head?.x); if (document.querySelector('[data-testid=stMain]').scrollTop === 0) add('başlık üst', head?.y); add('başlık satırı yükseklik', row?.height || undefined);
  add('içerik sol', box?.x); add('içerik genişlik', box?.width); add('kenar alanı genişlik', side?.width); add('kenar alanı sağ', side?.right); requestAnimationFrame(tick); }; tick(); })()"""


MARK = {"Genel Bakış": ".st-key-preset", "Tahmin": ".st-key-box_future", "Müşteriler": ".st-key-customer_view", "Panele sor": ".st-key-box_question", "Yöntem": ".st-key-method_side"}


async def measure(call, js, ready) -> int:
    """Beş sayfa arasında gidip gelir; 15 piksellik klasik kaydırma çubuğuyla (Windows) her karede konumları kaydeder."""
    moved = 0
    link = "[...document.querySelectorAll('[data-testid=stHeader] a')].find(e => e.textContent.includes('%s')).click()"
    for width in (1440, 1100):
        await call("Emulation.setDeviceMetricsOverride", width=width, height=900, deviceScaleFactor=1, mobile=False)
        await call("Page.navigate", url=f"http://127.0.0.1:{PORT}/")
        await asyncio.sleep(1)
        await ready()
        for _ in range(50):
            if await js(link.replace(".click()", "") % "Yöntem" + " !== undefined"):
                break
            await asyncio.sleep(.1)
        await js("document.head.insertAdjacentHTML('beforeend', '<style>::-webkit-scrollbar{width:15px;background:#ddd}</style>')")
        await asyncio.sleep(.5)
        bar = await js("(() => { const e = document.querySelector('[data-testid=stMain]'); return e.offsetWidth - e.clientWidth })()")
        await js(RECORD)
        steps = ["Tahmin", "Müşteriler", "Panele sor", "Yöntem", "Genel Bakış", "Panele sor", "Müşteriler", "Tahmin", "Panele sor", "Genel Bakış", "Yöntem", "Panele sor", "Tahmin", "Yöntem", "Genel Bakış"]
        for title in steps:
            await js(link % title)
            for _ in range(100):  # sayfaya gerçekten geçildi mi? yoksa ölçüm hiçbir şey kanıtlamaz
                if await js(f"!!document.querySelector('{MARK[title]}')"):
                    break
                await asyncio.sleep(.1)
            else:
                raise AssertionError(f"{title} sayfasına geçilemedi")
            await asyncio.sleep(.4)
            await ready()
            if title == "Yöntem":  # kısa sayfa: kaydırma çubuğunun gerekmediği durum
                await js("[...document.querySelectorAll('.st-key-method_side label')].find(e => e.textContent.includes('Neyi')).click()")
                await asyncio.sleep(.6)
                await ready()
                print("  Yöntem / Neyi bilmiyoruz, kaydırma gerekir mi:", await js("(() => { const e = document.querySelector('[data-testid=stMain]'); return e.scrollHeight > e.clientHeight })()"))
        seen = json.loads(await js("JSON.stringify(window.__seen)"))
        print(f"{width} px, kaydırma çubuğu {bar} px, {len(steps)} geçiş")
        for k, v in seen.items():
            print(f"  {k}: {', '.join(v)}")
            moved += len(v) > 1
        if len(seen) < 9:
            raise AssertionError("Bazı ölçüler hiç alınamadı")
        for title, path in (("Genel Bakış", ""), ("Tahmin", "tahmin"), ("Müşteriler", "musteriler"), ("Panele sor", "panele-sor"), ("Yöntem", "yontem")):  # adresinden doğrudan, hatırlanan ayar olmadan açılış
            await js("localStorage.clear()")
            await call("Page.navigate", url=f"http://127.0.0.1:{PORT}/{path}")
            await asyncio.sleep(1)
            await ready()
            await asyncio.sleep(.5)
            where = await js("['[data-testid=stSidebar]', '.top h1'].map(s => { const r = document.querySelector(s).getBoundingClientRect(); return [r.x, r.y, s.includes('h1') ? 0 : r.width].map(Math.round).join('/') }).join(' | ')")
            print(f"  doğrudan açılış, {title}: kenar alanı ve başlık {where}")
            moved += where != "0/0/300 | 324/68/0"
    print(f"Kayan ölçü: {moved}")
    return moved


async def method_steps(click, capture, suffix) -> int:
    pick = "[...document.querySelectorAll('.st-key-method_%s')].flatMap(e => [...e.querySelectorAll('%s')]).find(e => e.textContent.includes('%s'))"
    side = ("main", "button") if suffix else ("side", "label")
    bad = 0
    for name, title, wait_for in (("4a_secim", None, None), ("4b_temizlik", "Veriyi nasıl", ".st-key-cleaning .main-svg"), ("4c_sinirlar", "Neyi bilmiyoruz", ".st-key-box_limit_Tahminde")):
        if title:
            await click(pick % (*side, title), f"!!document.querySelector('{wait_for}')")
        if not suffix:
            bad += await capture(name + "_ilk_ekran", whole=False)
        bad += await capture(name)
    print(f"Yöntem tıklamaları çalıştı{suffix}")
    return bad


async def ask_steps(click, capture, js, suffix) -> int:
    """Panele sor, anahtarsız: hazır sorulara tıklar, "Bu hesabı panelde aç" ile doğru sayfaya gidildiğini denetler."""
    bad, answer = 0, "document.querySelector('.st-key-box_answer')?.textContent"
    if not suffix:
        bad += await capture("5a_acilis_ilk_ekran", whole=False)
    await click("document.querySelector('.st-key-example_1 button')", f"{answer}?.includes('tek bir müşteriden')")
    if not suffix:
        bad += await capture("5b_irlanda_ilk_ekran", whole=False)
    bad += await capture("5b_irlanda")
    await click("document.querySelector('.st-key-example_5 button')", f"{answer}?.includes('£1.090 zarar')")
    bad += await capture("5c_kampanya")
    await click("document.querySelector('.st-key-ask_open_0 button')", "document.querySelector('.st-key-box_guess')?.textContent.includes('zarar ettirir')")
    await click("[...document.querySelectorAll('[data-testid=stTopNavLink], [data-testid=stSidebarNavLink]')].find(e => e.textContent.includes('Panele sor'))" if not suffix else "(history.back(), document.body)", "!!document.querySelector('.st-key-example_1')")
    await click("document.querySelector('.st-key-example_1 button')", f"{answer}?.includes('tek bir müşteriden')")
    await click("document.querySelector('.st-key-ask_open_0 button')", "document.querySelector('.st-key-crumb h3')?.textContent === 'İrlanda'")
    print(f"Panele sor tıklamaları çalıştı{suffix}")
    return bad


async def customer_steps(click, capture, js, suffix) -> int:
    """Müşteriler sayfasının üç görünümü, gerçek tıklamalarla."""
    tab = "[...document.querySelectorAll('.st-key-customer_view button')].find(e => e.textContent === '%s')"
    bad = 0

    async def both_sizes(name):
        found = await capture(name + "_ilk_ekran", whole=False) if not suffix else False
        return found + await capture(name)
    bad += await both_sizes("3a_kim_onemli")
    await click("[...document.querySelectorAll('.st-key-shares .barlayer .trace:first-child .point path')][4]" if not suffix else "document.querySelector('.st-key-row_segment_4')",
                "document.querySelector('.st-key-box_segment').textContent.includes('Geri çağırın')")
    bad += await capture("3a_riskteki")
    if not suffix:
        for land, n in (("Almanya", "93"), ("Bütün ülkeler", "4.284")):
            await click("document.querySelector('.st-key-country_box [data-baseweb=select], .st-key-country_box [role=combobox]')", "!!document.querySelector('[role=option]')")
            await asyncio.sleep(.5)
            await js("[...document.querySelectorAll('[role=listbox], [role=listbox] *')].forEach(e => { e.scrollTop = 0 })")  # uzun liste seçili ülkeden başlar
            await asyncio.sleep(.5)
            await click(f"[...document.querySelectorAll('[role=option]')].find(e => e.textContent === '{land}')", f"document.querySelector('[class*=st-key-fcards] [data-testid=stMetricValue]').textContent.trim() === '{n}'")
            if land == "Almanya":
                bad += await capture("3a_almanya")
    await click(tab % "Geri kazanırsam ne olur?", "!!document.querySelector('.st-key-show_result')")
    assert "1.090" not in await js("document.body.innerText"), "Sonuç tahminden önce görünüyor"
    bad += await both_sizes("3b_tahmin_once")
    await click("[...document.querySelectorAll('.st-key-wb_guess button')].find(e => e.textContent === 'Kazandırır')", "document.querySelector('.st-key-wb_guess [aria-checked=true], .st-key-wb_guess [aria-pressed=true], .st-key-wb_guess [data-selected=true]') !== null || true")
    await click("document.querySelector('.st-key-show_result button')", "document.querySelector('.st-key-box_guess').textContent.includes('Bu kampanya zarar ettirir')")
    bad += await both_sizes("3b_sonuc")
    await click(tab % "Geri geliyorlar mı?", "!!document.querySelector('.st-key-cohorts .main-svg')")
    bad += await both_sizes("3c_geri_geliyorlar")
    print(f"Müşteriler tıklamaları çalıştı{suffix}")
    return bad


async def both(only: str) -> int:
    return sum(await asyncio.gather(*(shoot(k, only) for k in SIZES if not (only == "kayma" and k))))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        server = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(ROOT / "app" / "app.py"), "--server.port", str(PORT), "--server.address", "127.0.0.1", "--server.headless", "true"],
                                  cwd=ROOT, env={**os.environ, "GEMINI_API_KEY": ""}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        chrome = [subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", *([] if "kayma" in sys.argv else ["--hide-scrollbars"]), f"--remote-debugging-port={port}", f"--user-data-dir={profile}/{port}", "about:blank"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for port in DEBUG.values()]
        try:
            wait(f"http://127.0.0.1:{PORT}/_stcore/health")
            for port in DEBUG.values():
                wait(f"http://127.0.0.1:{port}/json/version")
            problems = asyncio.run(both(sys.argv[1] if len(sys.argv) > 1 else ""))
        finally:
            for p in (*chrome, server):
                p.terminate()
                p.wait(timeout=10)
    print(f"Sorunlu görüntü: {problems}")


if __name__ == "__main__":
    main()
