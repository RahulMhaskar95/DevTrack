"""DevTrack: offline app, file and Java progress tracker for Windows. Standard library only."""
import ctypes, csv, html, io, json, os, re, secrets, sqlite3, subprocess, sys, threading, time, traceback, webbrowser
from ctypes import wintypes as W
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
DB, CFG = os.path.join(HERE, "devtrack.db"), os.path.join(HERE, "config.json")
PORT = 8765
DEFAULTS = {"watch_folders": ["~/IdeaProjects", "~/eclipse-workspace", "~/git"],
            "idle_minutes": 5, "ignore_apps": ["LockApp"], "java_goal_minutes": 30}
TOKEN = secrets.token_hex(16)
STARTUP = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup", "devtrack.bat")

def save_conf():
    with open(CFG + ".tmp", "w", encoding="utf-8") as f: json.dump(conf, f, indent=2)
    os.replace(CFG + ".tmp", CFG)

conf, warning = dict(DEFAULTS), ""
try:
    if os.path.exists(CFG):
        with open(CFG, encoding="utf-8-sig") as f: conf.update(json.load(f))
    else: save_conf()
except (OSError, ValueError):
    warning = "config.json could not be read, so default settings are in use."
conf["paused"] = False

def set_autostart(on):
    if on:
        exe = sys.executable.replace("python.exe", "pythonw.exe")
        with open(STARTUP, "w", encoding="mbcs") as f:
            f.write(f'@start "" "{exe}" "{os.path.abspath(__file__)}" --background\n')
    elif os.path.exists(STARTUP): os.remove(STARTUP)

EXT = "java|kt|xml|properties|ya?ml|json|gradle|sql|py|js|ts|jsx|tsx|html|css|md|txt|docx?|xlsx?|pptx?|pdf|c|cpp|cs|sh|bat"
SKIP = {".git", "node_modules", "target", "build", "out", "bin", ".idea", ".gradle", ".settings"}
BROWSERS = {"chrome", "msedge", "firefox", "brave", "opera"}

def q(sql, args=()):
    c = sqlite3.connect(DB, timeout=10)
    try:
        with c: return c.execute(sql, args).fetchall()
    finally: c.close()

q("CREATE TABLE IF NOT EXISTS usage(day,app,project,file,secs, PRIMARY KEY(day,app,project,file))")
q("CREATE TABLE IF NOT EXISTS hourly_usage(day,hour,secs, PRIMARY KEY(day,hour))")
q("CREATE TABLE IF NOT EXISTS edits(day,path,saves,lines, PRIMARY KEY(day,path))")

q("PRAGMA journal_mode=WAL")
q("CREATE TABLE IF NOT EXISTS files(path PRIMARY KEY, mtime, lines)")
q("CREATE TABLE IF NOT EXISTS folders(path PRIMARY KEY)")
q("CREATE TABLE IF NOT EXISTS topics(day,path,topic, PRIMARY KEY(day,path,topic))")
q("CREATE TABLE IF NOT EXISTS notes(day PRIMARY KEY, text)")
q("CREATE TABLE IF NOT EXISTS commits(hash PRIMARY KEY, day, repo, subject)")

def parse(app, title):
    """Return (project, file) from a window title."""
    if app.lower() in BROWSERS: return "", ""
    parts = re.split(r"\s+[-–—|]\s+", re.sub(r"\[.*?\]", "", title).strip())
    file = project = ""
    for p in parts:
        m = re.match(rf"[●*\s]*([^\[\]<>:\"|?]+?\.(?:{EXT}))(?![\w.])", re.split(r"[\\/]", p)[-1], re.I)
        if m: file = m[1].strip(); break
    a = app.lower()
    if a.startswith(("idea", "pycharm", "studio")) and len(parts) > 1: project = parts[0]
    elif a == "code" and len(parts) > 2: project = parts[-2]
    elif a in ("eclipse", "springtoolsuite4"):
        project = next((p.split("/")[0] for p in parts if "/" in p), "")
    return project.strip(), file

def active_window():
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    u.GetForegroundWindow.restype = W.HWND
    u.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
    u.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
    k.OpenProcess.restype = W.HANDLE
    k.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, ctypes.POINTER(W.DWORD)]
    k.CloseHandle.argtypes = [W.HANDLE]
    hwnd = u.GetForegroundWindow()
    if not hwnd: return None
    title = ctypes.create_unicode_buffer(1024)
    u.GetWindowTextW(hwnd, title, 1024)
    pid = W.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    name, h = "Unknown", k.OpenProcess(0x1000, False, pid.value)
    if h:
        buf, size = ctypes.create_unicode_buffer(1024), W.DWORD(1024)
        if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            name = os.path.splitext(os.path.basename(buf.value))[0]
        k.CloseHandle(h)
    return name, title.value

def idle_seconds():
    class LII(ctypes.Structure): _fields_ = [("cbSize", W.UINT), ("dwTime", W.DWORD)]
    info = LII(ctypes.sizeof(LII))
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))
    return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000

def log_error():
    with open(os.path.join(HERE, "error.log"), "a") as f: f.write(traceback.format_exc())

def track():
    last = time.monotonic()
    while True:
        time.sleep(2)
        now = time.monotonic()
        dt, last = min(now - last, 5), now
        try:
            w = active_window()
            if conf["paused"] or not w or w[0] in conf["ignore_apps"] or idle_seconds() > conf["idle_minutes"] * 60: continue
            project, file = parse(*w)
            local = datetime.now()
            q("INSERT INTO usage VALUES(?,?,?,?,?) ON CONFLICT DO UPDATE SET secs=secs+excluded.secs",
              (str(local.date()), w[0], project, file, dt))
            q("INSERT INTO hourly_usage VALUES(?,?,?) ON CONFLICT DO UPDATE SET secs=secs+excluded.secs",
              (str(local.date()), local.hour, dt))
        except Exception: log_error()

TOPICS = {
    "Collections": r"\b(List|Map|Set|Queue|Deque)<", "Streams": r"\.stream\(", "Lambdas": r"->",
    "OOP": r"\b(extends|implements|interface|abstract)\b", "Generics": r"(class|interface)\s+\w+<|static\s+<",
    "Exceptions": r"\bcatch\s*\(", "Concurrency": r"\b(Thread|ExecutorService|CompletableFuture|synchronized)\b",
    "Spring": r"@(RestController|Service|Autowired|SpringBootApplication|Repository)\b",
    "Database": r"@Entity\b|\b(JdbcTemplate|PreparedStatement|JpaRepository)\b", "Testing": r"@(Test|ParameterizedTest)\b"}

def snapshot(folder, repositories):
    for root, dirs, files in os.walk(folder):
        if ".git" in dirs or ".git" in files: repositories.add(root)
        dirs[:] = [d for d in dirs if d not in SKIP]
        for n in files:
            if re.search(rf"\.(?:{EXT})$", n, re.I):
                p = os.path.join(root, n)
                try: s = os.stat(p)
                except OSError: continue
                if s.st_size < 1_000_000: yield p, s.st_mtime

def scan():
    repositories = set()
    for folder in list(conf["watch_folders"]):
        base = os.path.abspath(os.path.expanduser(folder))
        if not os.path.isdir(base): continue
        first = not q("SELECT 1 FROM folders WHERE path=?", (base,))
        known = {p: (m, n) for p, m, n in q("SELECT * FROM files")}
        for p, m in snapshot(base, repositories):
            old = known.get(p)
            if old and old[0] == m: continue
            try:
                with open(p, encoding="utf-8", errors="ignore") as f: text = f.read()
            except OSError: continue
            n = sum(1 for line in text.splitlines() if line.strip())
            if not first:
                day = str(date.fromtimestamp(m))
                q("INSERT INTO edits VALUES(?,?,1,?) ON CONFLICT DO UPDATE SET saves=saves+1, lines=lines+excluded.lines",
                  (day, p, n - (old[1] if old else 0)))
                if p.lower().endswith(".java"):
                    for topic, rx in TOPICS.items():
                        if re.search(rx, text): q("INSERT OR IGNORE INTO topics VALUES(?,?,?)", (day, p, topic))
            q("INSERT OR REPLACE INTO files VALUES(?,?,?)", (p, m, n))
        q("INSERT OR IGNORE INTO folders VALUES(?)", (base,))
    for repo in sorted(repositories):
        result = subprocess.run(
            ["git", "-C", repo, "log", "--all", "--since=30 days ago",
             "--format=%H%x1f%cs%x1f%s"],
            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace")
        rows = []
        for line in result.stdout.splitlines():
            commit, day, subject = line.split("\x1f", 2)
            rows.append((commit, day, os.path.basename(repo), subject))
        if rows:
            with sqlite3.connect(DB, timeout=10) as c:
                c.executemany("INSERT OR IGNORE INTO commits VALUES(?,?,?,?)", rows)

def watch():
    while True:
        try: scan()
        except Exception: log_error()
        time.sleep(30)

def fmt(s): return f"{int(s//3600)}h {int(s%3600//60):02d}m"

def table(title, rows):
    top = max([r[1] for r in rows], default=1) or 1
    body = "".join(f"<tr><td>{html.escape(str(n))}<i style='width:{s/top*100:.0f}%'></i></td><td>{fmt(s)}</td></tr>" for n, s in rows)
    return f"<section><h2>{title}</h2><table>{body or '<tr><td>Nothing tracked yet</td></tr>'}</table></section>"

def hourly_chart(rows):
    hours = dict(rows)
    peak = max(hours.values(), default=0)
    bars = "".join(
        f"<div class=hour title='{hour:02}:00 · {fmt(hours.get(hour, 0))}' "
        f"aria-label='{hour:02}:00, {fmt(hours.get(hour, 0))}'>"
        f"<i style='height:{round(hours.get(hour, 0) / peak * 100) if peak else 0}%'></i>"
        f"<small>{hour:02}</small></div>"
        for hour in range(24))
    return f"<div class=hourly>{bars}</div>"

def button(action, label):
    return f"<form method=post action={action}><input type=hidden name=token value={TOKEN}><button>{label}</button></form>"

def extras(since, java):
    week = lambda a: sum(java.get(str(date.today() - timedelta(i)), 0) for i in range(a, a + 7))
    topics = q("SELECT topic, COUNT(DISTINCT path) FROM topics WHERE day>=? GROUP BY topic ORDER BY 2 DESC", (since,))
    rows = "".join(f"<tr><td>{t}</td><td>{n} files</td></tr>" for t, n in topics) or "<tr><td>Save a .java file in a watched folder to see topics</td></tr>"
    untouched = ", ".join(t for t in TOPICS if t not in dict(topics))
    note = q("SELECT text FROM notes WHERE day=?", (str(date.today()),))
    past = "".join(f"<p><b>{d}</b> {html.escape(t)}</p>" for d, t in q("SELECT * FROM notes WHERE text!='' ORDER BY day DESC LIMIT 7"))
    hidden = f"<input type=hidden name=token value={TOKEN}>"
    return f"""<section><h2>Java progress</h2><p>Last 7 days: {fmt(week(0))}. The 7 days before: {fmt(week(7))}.</p>
<table>{rows}</table><p>Not seen in this period: {untouched or 'none'}</p></section>
<section><h2>What did you learn today?</h2><form method=post action=/note>{hidden}<textarea name=text rows=3 maxlength=2000>{html.escape(note[0][0] if note else '')}</textarea><button>Save note</button></form>{past}</section>
<details><summary>Settings</summary><form method=post action=/settings>{hidden}<p>Project folders, one per line</p>
<textarea name=folders rows=4>{html.escape(chr(10).join(conf["watch_folders"]))}</textarea>
<p>Daily Java goal (minutes) <input type=number name=goal min=1 max=600 value={int(conf["java_goal_minutes"])}></p>
<p>Pause after idle (minutes) <input type=number name=idle min=1 max=120 value={int(conf["idle_minutes"])}></p>
<p><label><input type=checkbox name=auto {'checked' if os.path.exists(STARTUP) else ''}> Start with Windows</label></p><button>Save settings</button></form>{button('/quit', 'Quit DevTrack')}</details>"""

def page(days):
    since = str(date.today() - timedelta(days - 1))
    top = lambda col: q(f"SELECT {col}, SUM(secs) s FROM usage WHERE day>=? AND {col}!='' GROUP BY 1 ORDER BY s DESC LIMIT 15", (since,))
    total = q("SELECT COALESCE(SUM(secs),0) FROM usage WHERE day>=?", (since,))[0][0]
    hourly = q("SELECT hour, SUM(secs) FROM hourly_usage WHERE day>=? GROUP BY hour", (since,))
    java = dict(q("SELECT day, SUM(secs) FROM usage WHERE lower(file) LIKE '%.java' GROUP BY day"))
    goal = conf["java_goal_minutes"] * 60
    d, streak = date.today(), 0
    if java.get(str(d), 0) < goal: d -= timedelta(1)
    while java.get(str(d), 0) >= goal: streak, d = streak + 1, d - timedelta(1)
    heat = ""
    for i in range(13, -1, -1):
        day = date.today() - timedelta(i)
        s = java.get(str(day), 0)
        level = 0 if s < 60 else 1 if s < goal else 2 if s < 4 * goal else 3
        heat += f"<b class='l{level}' title='{day}: {fmt(s)} Java'>{day.day}</b>"
    edits = q("SELECT path, SUM(saves), SUM(lines) FROM edits WHERE day>=? GROUP BY path ORDER BY 2 DESC LIMIT 20", (since,))
    saved = "".join(f"<tr><td title='{html.escape(p)}'>{html.escape(os.path.basename(p))}</td><td>{s} saves, {n:+} lines</td></tr>" for p, s, n in edits)
    commit_count = q("SELECT COUNT(*) FROM commits WHERE day>=?", (since,))[0][0]
    commit_rows = q("SELECT day, repo, subject FROM commits WHERE day>=? ORDER BY day DESC, rowid DESC LIMIT 15", (since,))
    commit_html = "".join(f"<tr><td>{html.escape(d)} · {html.escape(r)}</td><td>{html.escape(s)}</td></tr>" for d, r, s in commit_rows)
    jt = sum(v for k, v in java.items() if k >= since)
    nav = " ".join(f"<a href='/?days={n}'>{t}</a>" for n, t in ((1, "Today"), (7, "7 days"), (30, "30 days")))
    return f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>DevTrack</title>
<style>body{{background:#020617;color:#e2e8f0;font:15px system-ui;max-width:900px;margin:auto;padding:20px}}a{{color:#ff8a3d;margin-right:12px}}
h1{{font-size:44px;margin:16px 0 4px;color:#ff8a3d}}h2{{font-size:17px;margin-top:28px}}table{{width:100%;border-collapse:collapse}}
td{{padding:6px 0;border-bottom:1px solid #1e293b;overflow-wrap:anywhere}}td+td{{text-align:right;white-space:nowrap;padding-left:12px}}i{{display:block;height:4px;background:#ff8a3d}}
.heat{{display:grid;grid-template-columns:repeat(14,1fr);gap:4px;margin-top:16px}}b{{text-align:center;padding:8px 0;border-radius:4px;background:#1e293b;font-weight:400}}
.hourly{{display:grid;grid-template-columns:repeat(24,minmax(0,1fr));gap:3px;height:110px;align-items:end;margin:12px 0}}
.hour{{height:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;min-width:0}}
.hour i{{display:block;width:100%;max-width:22px;background:#ff8a3d;border-radius:3px 3px 0 0}}
.hour small{{font-size:9px;color:#94a3b8;margin-top:4px}}
textarea{{width:100%;box-sizing:border-box}}textarea,input,button{{background:#0f172a;color:#e2e8f0;border:1px solid #334155;border-radius:6px;padding:6px 10px;font:inherit;margin:4px 0}}summary{{cursor:pointer;margin-top:28px}}
.l1{{background:#7c2d12}}.l2{{background:#c2410c}}.l3{{background:#ff8a3d;color:#1c0d02}}</style>
<p>{html.escape(warning)}</p>{button("/pause", "Resume tracking" if conf["paused"] else "Pause tracking")}<p>{"Tracking is paused." if conf["paused"] else ""}</p><nav>{nav}<a href=/export.csv>Export CSV</a></nav><h1>{fmt(jt)} of Java</h1>
<p>{fmt(total)} total screen time. Java streak: {streak} days (goal {conf["java_goal_minutes"]} min a day).</p><div class=heat>{heat}</div>
<section><h2>Hourly activity</h2><p>Screen time by local hour for this period. Hourly history starts when this version runs.</p>{hourly_chart(hourly)}</section>
{table("Apps", top("app"))}{table("Projects", top("project"))}{table("Files", q("SELECT file||'  in '||app, SUM(secs) s FROM usage WHERE day>=? AND file!='' GROUP BY file,app ORDER BY s DESC LIMIT 25",(since,)))}
<section><h2>Git commits</h2><p>{commit_count} local commits in this period.</p><table>{commit_html or '<tr><td>No recent commits found in watched folders</td></tr>'}</table></section>
<section><h2>Files saved in watched folders</h2><table>{saved or '<tr><td>No saves seen yet</td></tr>'}</table></section>{extras(since, java)}
<script>let dirty=0;addEventListener('input',()=>dirty=1);setInterval(()=>dirty||document.querySelector('details[open]')||location.reload(),30000)</script>"""

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def local(self):
        return self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if not self.local() or not 0 < size < 50000: return self.send_error(403)
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(size).decode()).items()}
        if form.get("token") != TOKEN: return self.send_error(403, "Reload the dashboard and try again")
        try:
            if self.path == "/pause": conf["paused"] = not conf["paused"]
            elif self.path == "/note":
                q("INSERT OR REPLACE INTO notes VALUES(?,?)", (str(date.today()), form.get("text", "")[:2000]))
            elif self.path == "/settings":
                conf["watch_folders"] = [x.strip().strip('"') for x in form.get("folders", "").splitlines() if x.strip()]
                conf["java_goal_minutes"] = max(1, int(form.get("goal", 30)))
                conf["idle_minutes"] = max(1, int(form.get("idle", 5)))
                save_conf()
                set_autostart("auto" in form)
            elif self.path == "/quit":
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"DevTrack has stopped. You can close this tab.")
                return threading.Thread(target=self.server.shutdown).start()
        except Exception:
            log_error()
            return self.send_error(500, "Could not save. See error.log")
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def do_GET(self):
        if not self.local():
            return self.send_error(403)
        url = urlparse(self.path)
        if url.path == "/export.csv":
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(["day", "app", "project", "file", "seconds"])
            w.writerows(q("SELECT * FROM usage ORDER BY day"))
            body, kind = out.getvalue(), "text/csv"
        else:
            days = parse_qs(url.query).get("days", ["1"])[0]
            body, kind = page(int(days) if days in ("1", "7", "30") else 1), "text/html"
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode("utf-8", "replace"))

class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # stops a second copy from double counting

if __name__ == "__main__":
    show = lambda: "--background" in sys.argv or webbrowser.open(f"http://127.0.0.1:{PORT}")
    try: server = Server(("127.0.0.1", PORT), Handler)
    except OSError:
        show()
        sys.exit()
    threading.Thread(target=track, daemon=True).start()
    threading.Thread(target=watch, daemon=True).start()
    show()
    server.serve_forever()
