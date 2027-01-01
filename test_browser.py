import json
import re
from playwright.sync_api import sync_playwright

URL = "file:///tmp/apbuild/index.html"
SRC = open("/tmp/apbuild/index.html", encoding="utf-8").read()

CASES = [
    ("Voice notes", "It proves a file was sent", "The app accessed the mic", 1),
    ("Scanner", "Only this time", "While using the app", 0),
    ("Weather", "Precise", "Approximate", 1),
]

fails = []
def check(cond, msg):
    print(("PASS  " if cond else "FAIL  ") + msg)
    if not cond:
        fails.append(msg)

# --- static source audit -------------------------------------------------
check(not re.search(r"getUserMedia|geolocation|permissions\.query|navigator\.", SRC),
      "source has no sensor/permission API calls")
check(not re.search(r"fetch\(|XMLHttpRequest|WebSocket|sendBeacon|localStorage|sessionStorage|document\.cookie", SRC),
      "source has no network or storage APIs")
check(not re.search(r"<img|<iframe|<video|<audio|<link[^>]+stylesheet|<script[^>]+src=", SRC),
      "no external resource elements")
hrefs = re.findall(r'href="([^"]+)"', SRC)
check(all(h.startswith(("data:", "#", "https://")) for h in hrefs), "hrefs are data/# / https only: %s" % hrefs)
check("<form" not in SRC and "<input" not in SRC, "no form or input elements")
check('<meta name="referrer" content="no-referrer">' in SRC, "referrer policy meta present")

ext = []
errors = []
console_errors = []

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 320, "height": 640}, device_scale_factor=2)
    pg = ctx.new_page()
    pg.add_init_script("""
      window.__sensor = [];
      for (const [obj, key] of [[navigator,'geolocation'],[navigator,'mediaDevices'],[navigator,'permissions']]) {
        try { Object.defineProperty(obj, key, {get(){ window.__sensor.push(key); return undefined; }}); } catch(e) {}
      }
    """)
    def route(r, req):
        if req.url.startswith("file://"):
            r.continue_()
        else:
            ext.append(req.url)
            r.abort()
    pg.route("**/*", route)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: console_errors.append(m.type + ": " + m.text) if m.type == "error" else None)

    pg.goto(URL)
    pg.wait_for_timeout(200)

    check(ext == [], "zero external requests before any click: %s" % ext)
    check(errors == [], "no page errors: %s" % errors)
    check(console_errors == [], "no console errors: %s" % console_errors)
    check(pg.evaluate("window.__sensor.length") == 0, "no sensor/permission object touched")

    # structure / a11y
    check(pg.evaluate("document.querySelector('h1').textContent") == "What used my microphone?", "h1 present")
    check(pg.get_attribute("#answer", "role") == "status" and pg.get_attribute("#answer", "aria-live") == "polite",
          "#answer is a polite status region")
    check(pg.get_attribute("#topic", "id") and pg.evaluate("document.querySelector('label[for=topic]') !== null"),
          "select has a real label")
    check(pg.inner_text("#answer") == "", "answer starts empty")
    check(pg.get_attribute("#first", "aria-pressed") == "false" and pg.get_attribute("#second", "aria-pressed") == "false",
          "both choices start unpressed")

    # keyboard-only tab order
    order = []
    for _ in range(7):
        pg.keyboard.press("Tab")
        order.append(pg.evaluate("document.activeElement.id || document.activeElement.tagName"))
    check(order[:4] == ["topic", "first", "second", "reset"], "tab order starts select, choice 1, choice 2, reset: %s" % order)
    check(all(t in ("topic", "first", "second", "reset", "A") for t in order), "every tab stop is a real control: %s" % order)

    # keyboard case switching + every choice path
    pg.evaluate("document.getElementById('reset').click()")
    for i, (appname, opt0, opt1, correct) in enumerate(CASES):
        # navigate to case i with arrow keys only
        pg.focus("#topic")
        pg.evaluate("document.getElementById('topic').selectedIndex = 0; document.getElementById('topic').onchange()")
        for _ in range(i):
            pg.keyboard.press("ArrowDown")
        pg.wait_for_timeout(80)
        check(pg.inner_text("#app").startswith(appname), "case %d selected by keyboard: %s" % (i, pg.inner_text("#app")))
        check(pg.inner_text("#first") == opt0 and pg.inner_text("#second") == opt1, "case %d options: %s / %s" % (i, opt0, opt1))
        check(pg.inner_text("#answer") == "", "case %d change clears previous answer" % i)

        for choice in (0, 1):
            # reset state for this choice via keyboard
            pg.evaluate("document.getElementById('reset').click()")
            pg.focus("#topic")
            pg.evaluate("document.getElementById('topic').selectedIndex = 0; document.getElementById('topic').onchange()")
            for _ in range(i):
                pg.keyboard.press("ArrowDown")
            pg.wait_for_timeout(50)
            sel = "first" if choice == 0 else "second"
            key = "Enter" if choice == 0 else "Space"
            pg.focus("#" + sel)
            pg.keyboard.press(key)
            pg.wait_for_timeout(50)
            txt = pg.inner_text("#answer")
            want = "Good choice." if choice == correct else "Try again."
            check(txt.startswith(want), "case %d %s via %s -> %r" % (i, sel, key, txt[:40]))
            check(pg.get_attribute("#" + sel, "aria-pressed") == "true", "case %d %s aria-pressed true" % (i, sel))
            other = "second" if choice == 0 else "first"
            check(pg.get_attribute("#" + other, "aria-pressed") == "false", "case %d %s aria-pressed false" % (i, other))

            # retry with the other choice, keyboard only
            pg.focus("#" + other)
            pg.keyboard.press("Enter")
            pg.wait_for_timeout(50)
            txt2 = pg.inner_text("#answer")
            want2 = "Good choice." if choice != correct else "Try again."
            check(txt2.startswith(want2), "case %d retry on %s -> %r" % (i, other, txt2[:40]))
            check(pg.get_attribute("#" + other, "aria-pressed") == "true" and
                  pg.get_attribute("#" + sel, "aria-pressed") == "false", "case %d retry swaps pressed state" % i)

            # reset with keyboard from the reset button
            pg.focus("#reset")
            pg.keyboard.press("Space")
            pg.wait_for_timeout(50)
            check(pg.inner_text("#answer") == "", "case %d reset clears the answer" % i)
            check(pg.evaluate("document.getElementById('topic').selectedIndex") == 0, "case %d reset returns to first case" % i)
            check(pg.evaluate("document.activeElement.id") == "topic", "case %d reset moves focus to the case picker" % i)

    # 320px layout: no horizontal overflow anywhere
    def overflow_report():
        return pg.evaluate("""() => {
          const vw = document.documentElement.clientWidth;
          const bad = [];
          for (const el of document.querySelectorAll('*')) {
            const r = el.getBoundingClientRect();
            if (r.width === 0 && r.height === 0) continue;
            if (r.right > vw + 0.5 || r.left < -0.5) bad.push(el.tagName + (el.id ? '#' + el.id : '') + ' right=' + r.right.toFixed(1));
            if (el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).overflowX !== 'visible') bad.push('scroll:' + el.tagName + (el.id ? '#' + el.id : ''));
          }
          return {vw, docScroll: document.scrollingElement.scrollWidth, bodyScroll: document.body.scrollWidth, bad: bad.slice(0, 8)};
        }""")
    for state in ("default", "answer-shown", "longest-case"):
        if state == "answer-shown":
            pg.evaluate("document.getElementById('second').click()")
        if state == "longest-case":
            pg.evaluate("document.getElementById('topic').selectedIndex = 0; document.getElementById('topic').onchange(); document.getElementById('second').click()")
        rep = overflow_report()
        check(rep["docScroll"] <= rep["vw"] and rep["bodyScroll"] <= rep["vw"] and not rep["bad"],
              "320px no overflow (%s): %s" % (state, rep))

    # text is readable at 320: nothing clipped in buttons
    clipped = pg.evaluate("""() => [...document.querySelectorAll('button,select,article,h1,h2,p')]
        .filter(e => e.scrollHeight > e.clientHeight + 1 || e.scrollWidth > e.clientWidth + 1)
        .map(e => e.id || e.tagName)""")
    check(clipped == [], "no clipped controls at 320px: %s" % clipped)

    pg.screenshot(path="/downloads/android-practice-320.png", full_page=True)

    # desktop view
    ctx2 = b.new_context(viewport={"width": 1280, "height": 900})
    pg2 = ctx2.new_page()
    ext2 = []
    pg2.route("**/*", lambda r, q: (ext2.append(q.url), r.abort()) if not q.url.startswith("file://") else r.continue_())
    pg2.goto(URL)
    pg2.click("#first")
    pg2.wait_for_timeout(100)
    check(ext2 == [], "desktop: zero external requests: %s" % ext2)
    check(pg2.evaluate("document.scrollingElement.scrollWidth") <= 1280, "desktop: no horizontal overflow")
    pg2.screenshot(path="/downloads/android-practice-desktop.png", full_page=True)

    # links navigate only when selected
    ctx3 = b.new_context(viewport={"width": 320, "height": 640})
    pg3 = ctx3.new_page()
    ext3 = []
    pg3.route("**/*", lambda r, q: (ext3.append(q.url), r.abort()) if not q.url.startswith("file://") else r.continue_())
    pg3.goto(URL)
    pg3.wait_for_timeout(200)
    check(ext3 == [], "before any link click: still zero external requests")
    pg3.evaluate("document.querySelector('footer a').click()")
    pg3.wait_for_timeout(400)
    check(len(ext3) == 1 and "support.google.com" in ext3[0], "first footer link fires exactly one request on click: %s" % ext3)

    b.close()

print()
print("RESULT:", "ALL PASS" if not fails else "FAILURES: %d" % len(fails))
for f in fails:
    print(" -", f)
raise SystemExit(1 if fails else 0)
