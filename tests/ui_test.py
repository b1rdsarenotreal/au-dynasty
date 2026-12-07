"""Browser test: python3 tests/ui_test.py [screenshot-dir]

Uploads every fixture backup through the page (unzipped to a temp folder),
visits every page, checks the champions, a school page and the cup, restores
from a history backup, and checks that nothing errors and phones don't
scroll sideways.
"""
import json, http.server, socketserver, threading, sys, functools, pathlib, gzip, tempfile, json
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
if OUT: OUT.mkdir(parents=True, exist_ok=True)

class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

srv = socketserver.TCPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
U = f"http://127.0.0.1:{srv.server_address[1]}/index.html"
errors = []

tmp = pathlib.Path(tempfile.mkdtemp())
files = []
for f in sorted((ROOT / "tests" / "fixtures").glob("*.json.gz")):
    out = tmp / f.name.replace(".gz", "")
    out.write_bytes(gzip.decompress(f.read_bytes()))
    files.append(str(out))
champs = {}
for p in files:
    d = json.loads(pathlib.Path(p).read_text())
    champs[pathlib.Path(p).name] = d["seasons"]["2031"]["post"]["champion"]

def shot(pg, name):
    if OUT: pg.screenshot(path=str(OUT / f"{name}.png"), full_page=True)

def visit(pg, h, name=None):
    pg.goto(U + h); pg.wait_for_timeout(300)
    t = pg.locator("#app").inner_text()
    assert "Something went wrong" not in t, f"{h}: {t[:300]}"
    if name: shot(pg, name)
    return t

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1360, "height": 900})
    pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    pg.on("console", lambda m: m.type == "error" and "ERR_" not in m.text and "fonts.g" not in m.text and errors.append(f"console: {m.text}"))
    pg.on("dialog", lambda d: d.accept())
    t = visit(pg, "#/home", "a-empty")
    assert "Upload dynasty backups" in t

    # Upload all thirteen dynasties at once.
    pg.set_input_files("#up-file", files)
    pg.wait_for_function("document.querySelector('#app').innerText.includes('Latest national champions')", timeout=20000)
    t = visit(pg, "#/home", "b-home")
    assert "14 sports" in t and "All-Sports Cup" in t
    for c in champs.values(): assert c in t, c

    t = visit(pg, "#/champions", "c-champions")
    for name in ["Women's Volleyball", "Men's Volleyball", "Softball", "Baseball", "Women's Soccer", "Men's Soccer", "Field Hockey", "Women's Basketball", "Men's Basketball", "Women's Lacrosse", "Men's Lacrosse", "Women's Ice Hockey", "Men's Ice Hockey", "Football"]: assert name in t, name
    pg.click('[data-cs="m-hockey"]'); pg.wait_for_timeout(200)
    t = pg.locator("#app").inner_text()
    assert "Frozen Four" in t
    pg.click('[data-cs="w-soccer"]'); pg.wait_for_timeout(200)
    t = pg.locator("#app").inner_text()
    assert "conference champions" in t and "College Cup" in t
    shot(pg, "c-champions-soccer")

    # National tournament brackets: every sport's 2031 tournament, with its champion.
    ids = {"volleyball-women": "w-volleyball", "volleyball-men": "m-volleyball", "softball-softball": "softball", "softball-baseball": "baseball", "soccer-women": "w-soccer", "soccer-men": "m-soccer", "fhockey-women": "field-hockey", "basketball-women": "w-basketball", "basketball-men": "m-basketball", "lacrosse-women": "w-lacrosse", "lacrosse-men": "m-lacrosse", "hockey-women": "w-hockey", "hockey-men": "m-hockey", "football": "football"}
    for fname, champ in champs.items():
        sid = ids[fname.replace(".json", "")]
        t = visit(pg, f"#/tournament/{sid}/2031", f"t-{sid}")
        assert "AAU NATIONAL TOURNAMENT" in t.upper() and champ in t, (sid, t[:200])
        assert pg.locator(".nt-champion").count() == 1, sid
        if sid in ("w-basketball", "w-soccer", "w-volleyball"):
            assert pg.locator(".nt-corner .nt-bracket").count() == 4, sid
        if sid in ("m-hockey", "w-hockey", "m-lacrosse", "field-hockey"):
            assert pg.locator(".nt-corner").count() == 0 and pg.locator(".nt-center .nt-bracket").count() == 1, f"{sid}: a field of 12 or fewer is one bracket"
        if sid == "softball":
            assert pg.locator(".nt-corner .de-bracket").count() == 8, "eight regionals in the corners, drawn as double-elimination brackets"
            assert pg.locator(".nt-center .de-bracket").count() == 2, "both World Series brackets drawn"

    # Conference pages: the list, a conference's all-sports page, and one
    # sport's season with standings and the conference tournament bracket.
    t = visit(pg, "#/conferences", "k-conferences")
    assert pg.locator(".conf-card").count() >= 8, "a card per conference"
    t = visit(pg, "#/conference/Big%20Ten", "k-bigten")
    assert "Latest champions" in t and "Members" in t, t[:300]
    t = visit(pg, "#/conference/Big%20Ten/w-basketball/2031", "k-bigten-wbb")
    assert "Standings" in t and "Conference tournament" in t and pg.locator(".nt-bracket").count() == 1, t[:300]
    t = visit(pg, "#/conference/Big%20Ten/softball/2031", "k-bigten-sb")
    assert "Standings" in t

    # Everything survives a reload: saved to IndexedDB as plain data (a
    # sport's calendar function used to make that save fail).
    pg.reload(); pg.wait_for_timeout(800)
    t = visit(pg, "#/tournament/m-hockey/2031")
    assert pg.locator(".nt-bracket").count() == 1 and champs["hockey-men.json"] in t, "bracket after a reload"
    assert pg.evaluate("localStorage.getItem('aau-history')") is None, "saved to IndexedDB, not the small localStorage"


    # Badges show names in capitals, so compare without case.
    t = visit(pg, "#/schools", "d-schools").lower()
    assert "stanford" in t and "caltech" in t
    pg.fill("#sc-find", "stan"); pg.wait_for_timeout(200)
    t = pg.locator("#app").inner_text().lower()
    assert "stanford" in t and "caltech" not in t
    pg.click('[data-ui="schoolSort"][data-v="conf"]'); pg.wait_for_timeout(200)
    assert pg.locator(".conf-group-head").count() >= 1
    pg.click('[data-ui="schoolView"][data-v="table"]'); pg.wait_for_timeout(200)
    assert "stanford" in pg.locator("#app").inner_text().lower()
    pg.click('[data-ui="schoolView"][data-v="badges"]'); pg.fill("#sc-find", ""); pg.wait_for_timeout(200)
    champ = champs["softball-softball.json"]
    t = visit(pg, f"#/school/{champ}", "e-school")
    assert "Softball" in t and "National champion" in t and "All-Sports Cup" in t

    t = visit(pg, "#/cup", "f-cup")
    assert "Scoring" in t and "Cup winners" in t
    pg.click('[data-cg="men"]'); pg.wait_for_timeout(200)
    t = pg.locator("#app").inner_text()
    assert "Men's standings" in t and "Field Hockey" not in t.split("Cup winners")[0]
    pg.click('[data-cv="conferences"]'); pg.wait_for_timeout(200)
    assert "Big Ten" in pg.locator("#app").inner_text()
    shot(pg, "f-cup-conf")

    # The history survives a reload; a history backup restores it elsewhere.
    t = visit(pg, "#/data", "g-data")
    assert t.count("Remove") == 14
    with pg.expect_download() as dl: pg.click("#d-export")
    path = tmp / "history.json"; dl.value.save_as(path)
    pg.click("#d-reset"); pg.wait_for_timeout(300)
    assert "Nothing uploaded yet" in pg.locator("#app").inner_text()
    pg.set_input_files("#d-import", str(path)); pg.wait_for_timeout(800)
    t = visit(pg, "#/data")
    assert t.count("Remove") == 14, "restored from the history backup"

    # The hub reads the sport apps' saves from this browser (same site):
    # put the men's basketball fixture where AAU Basketball keeps it, with
    # its last season not started (so the calendar shows games to play).
    bb = json.loads(pathlib.Path([f for f in files if f.endswith("basketball-men.json")][0]).read_text())
    last = max(bb["seasons"], key=int)
    for g in bb["seasons"][last]["games"]:
        if g.get("week", 0) > 3: g.update(final=False, homeR=None, awayR=None, homeLine=[], awayLine=[])
    pg.evaluate("""async txt => { await new Promise((res, rej) => { const r = indexedDB.open('aau-basketball', 1); r.onupgradeneeded = () => r.result.createObjectStore('kv'); r.onsuccess = () => { const t = r.result.transaction('kv', 'readwrite'); t.objectStore('kv').put(JSON.parse(txt), 'aau-basketball-league-men'); t.oncomplete = () => { r.result.close(); res(); }; t.onerror = rej; }; r.onerror = rej; }); }""", json.dumps(bb))
    pg.goto(U + "#/home"); pg.reload(); pg.wait_for_function("document.querySelector('#app').innerText.toUpperCase().includes('NEXT UP')", timeout=15000)
    t = visit(pg, "#/home", "i-home-live")
    assert "Across the AAU" in t and "NEXT UP" in t.upper(), t[:400]
    t = visit(pg, "#/calendar", "j-calendar")
    assert pg.locator(".dc").count() > 0 and pg.locator(".dc-score").first.inner_text().strip() != "", t[:300]
    pg.click(".cal-jump a:has-text(\"Next to play\")"); pg.wait_for_timeout(400)
    t = pg.locator("#app").inner_text()
    assert "UPCOMING" in t and "MEN'S BASKETBALL" in t.upper(), "the first day with games to play: " + t[:300]
    shot(pg, "j2-next")
    t = visit(pg, "#/sports", "k-sports")
    href = pg.locator(".sp-card:has(h2:text-is(\"Men's Basketball\"))").locator("a.btn").first.get_attribute("href")
    assert href == "../uaa-basketball/#/home", href
    pg.evaluate("localStorage.setItem('aau-basketball-side', 'women'); document.addEventListener('click', e => e.preventDefault(), true)")
    pg.locator(".sp-card:has(h2:text-is(\"Men's Basketball\"))").locator("a.btn").first.dispatch_event("click")
    assert pg.evaluate("localStorage.getItem('aau-basketball-side')") == "men", "opening the app picks its side"
    # Apps with no save aren't given empty databases.
    names = pg.evaluate("indexedDB.databases().then(l => l.map(d => d.name))")
    assert "aau-soccer" not in names and "aau-diamond" not in names, names

    # Realignment: a conference added, a school dragged in from the tray and
    # one moved with its menu, then saved for the apps.
    pg.goto(U + "#/realign"); pg.reload(); pg.wait_for_selector(".ra-conf", timeout=15000)
    pg.click("#ra-newconf"); pg.click('[data-conf="Greater South Conference"]')
    pg.evaluate('''() => { const dt = new DataTransfer(), src = document.querySelector('.ra-tray [data-school="Saint Louis"]'), dst = document.querySelector('[data-drop="Greater South Conference"]');
      src.dispatchEvent(new DragEvent('dragstart', { dataTransfer: dt, bubbles: true })); dst.dispatchEvent(new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true })); }''')
    pg.select_option('[data-move="Kansas"]', "Greater South Conference")
    gsc = pg.eval_on_selector_all('[data-drop="Greater South Conference"] .ra-chip', "els => els.map(e => e.dataset.school)")
    assert gsc == ["Kansas", "Saint Louis"], gsc
    pg.click("#ra-save"); pg.wait_for_selector("text=In the sports apps")
    # Kept in its own database (the site's localStorage may be full).
    plan = pg.evaluate("new Promise(res => { const r = indexedDB.open('aau-realignment'); r.onsuccess = () => { const g = r.result.transaction('kv').objectStore('kv').get('plan'); g.onsuccess = () => res(g.result); }; })")
    assert plan["schools"]["Saint Louis"] == "Greater South Conference" and "Saint Louis" in plan["joins"], plan["joins"]
    assert plan["conferences"]["Greater South Conference"]["logo"] == "img/conf/gsc.svg"
    assert "In the sports apps" in pg.locator("#app").inner_text()

    # The bracket editor: pool play from a template, a test run, saved to
    # the library the sport apps read.
    pg.goto(U + "#/brackets"); pg.wait_for_selector("#bk-new")
    pg.click("#bk-new"); pg.select_option("#bn-tpl", "pool-semis"); pg.wait_for_timeout(150)
    pg.fill("#bn-teams", "8"); pg.dispatch_event("#bn-teams", "change"); pg.wait_for_timeout(150)
    pg.click("#bn-make"); pg.wait_for_selector(".bk-box")
    pg.click("#bk-test"); pg.wait_for_selector("text=wins the title")
    pg.click("#bk-save"); pg.wait_for_timeout(400)
    lib = pg.evaluate("new Promise(res => { const r = indexedDB.open('aau-brackets'); r.onsuccess = () => { const g = r.result.transaction('kv').objectStore('kv').get('library'); g.onsuccess = () => res(g.result); }; })")
    assert len(lib) == 1 and lib[0]["teams"] == 8 and len(lib[0]["pools"]) == 2, lib
    assert pg.locator(".bk-lib-item").count() == 1
    shot(pg, "brackets")
    # Series, re-seeding and home fields: single elimination for 8, re-seeded,
    # the semifinals a best-of-three series at the higher seed's field.
    pg.click("#bk-new"); pg.select_option("#bn-tpl", "single"); pg.wait_for_timeout(150)
    pg.check("#bn-reseed"); pg.select_option("[data-rbest='1']", "3"); pg.select_option("[data-rsite='1']", "home")
    pg.click("#bn-make"); pg.wait_for_selector(".bk-box")
    assert pg.locator(".bk-box .bk-home").count() == 6, "six semifinal series games at home fields"
    assert "Best seed left" in pg.locator(".bk-board").inner_text()
    pg.click("#bk-test"); pg.wait_for_selector("text=wins the title")
    pg.click("#bk-save"); pg.wait_for_timeout(400)
    lib = pg.evaluate("new Promise(res => { const r = indexedDB.open('aau-brackets'); r.onsuccess = () => { const g = r.result.transaction('kv').objectStore('kv').get('library'); g.onsuccess = () => res(g.result); }; })")
    sb = lib[1]
    assert sum(1 for g in sb["games"] if g.get("series")) == 6 and sum(1 for g in sb["games"] if g.get("site") == "home") == 6, sb["games"]
    assert any("rs" in (g.get("a") or {}) for g in sb["games"]), "re-seeded semifinals"
    shot(pg, "brackets-series")
    pg.set_viewport_size({"width": 390, "height": 800})
    for h in ["#/home", "#/calendar", "#/sports", "#/champions", "#/schools", "#/cup", "#/realign", f"#/school/{champ}"]:
        visit(pg, h)
        assert not pg.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1"), f"{h} scrolls sideways on a phone"
    shot(pg, "h-mobile")
    b.close()

srv.shutdown()
if errors:
    print("\n".join(errors)); sys.exit(1)
print("ui test passed")
