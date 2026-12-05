"""Serve site/ locally and check it in Chromium: screenshots, console errors, overflow, fonts.

python shot.py            -> shots/desktop.png, shots/desktop_full.png, shots/mobile.png, shots/mobile_full.png
"""
import functools, http.server, os, sys, threading

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SITE, SHOTS = os.path.join(HERE, "site"), os.path.join(HERE, "shots")


def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    handler = functools.partial(Quiet, directory=SITE)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main():
    os.makedirs(SHOTS, exist_ok=True)
    srv = serve()
    url = "http://127.0.0.1:%d/" % srv.server_address[1] + (sys.argv[1] if len(sys.argv) > 1 else "")
    ok = True
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--mute-audio"])
        for name, vw, vh, mobile in (("desktop", 1440, 900, False), ("mobile", 390, 844, True)):
            ctx = b.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=2 if mobile else 1,
                                is_mobile=mobile, has_touch=mobile)
            page = ctx.new_page()
            errors = []
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url, wait_until="networkidle")
            page.wait_for_selector(".fd")
            page.evaluate("document.fonts.ready")
            info = page.evaluate("""() => ({
                sw: document.documentElement.scrollWidth, vw: innerWidth,
                geist: document.fonts.check('16px Geist'), mono: document.fonts.check('16px "Geist Mono"'),
                h1: document.querySelector('h1').textContent,
                broken: [...document.images].filter(i => i.complete && i.naturalWidth === 0).map(i => i.src)})""")
            page.screenshot(path=os.path.join(SHOTS, name + ".png"))
            page.screenshot(path=os.path.join(SHOTS, name + "_full.png"), full_page=True)
            print(name, info, "console errors:", errors)
            ok &= info["sw"] <= info["vw"] and info["geist"] and info["mono"] and not errors
            ctx.close()
        b.close()
    srv.shutdown()
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
