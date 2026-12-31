"""Drives Infuse over MCP exactly as a coding agent does. Usage: run.py PATH_TO_INFUSE"""
import atexit, json, os, pathlib, subprocess, sys, tempfile, time, concurrent.futures, urllib.request, urllib.error

exe = sys.argv[1]
MAC = sys.platform == "darwin"
def keychain(verb, folder):
    """Looks at or deletes a workspace's Keychain entry, without printing its value."""
    return subprocess.run(["security", f"{verb}-generic-password", "-s", "Infuse", "-a", os.path.realpath(folder)], capture_output=True).returncode == 0
def workspace():
    folder = tempfile.mkdtemp()
    if MAC: atexit.register(keychain, "delete", folder)
    return folder
home = workspace(); docs = os.path.join(home, "docs")
PORT, MOCK, API = "4280", "4281", "4290"
pg = dict(PGUSER="infuse", PGPASSWORD="infuse-test", PGPORT="5544", PGDATABASE="shop")
env = {**os.environ, "INFUSE_HOME": home, "INFUSE_PORT": PORT, "INFUSE_MOCK_PORT": MOCK}
cli = lambda *a, inp="": subprocess.run([exe, *a], env=env, input=inp, text=True, capture_output=True, check=True).stdout
cli("connect", "shop", f"postgres://infuse@127.0.0.1:{pg['PGPORT']}/shop", inp=pg["PGPASSWORD"])
cli("docs-dir", docs)
cli("secret", "local", "api_key", inp="sk-very-secret-123")

api = None
mcp = subprocess.Popen([exe, "mcp"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
def stop():
    mcp.kill(); api and api.kill()
    # The bridge started Infuse itself, so it is known only by its port.
    for pid in subprocess.run(["lsof", "-ti", f"tcp:{PORT}", "-sTCP:LISTEN"], text=True, capture_output=True).stdout.split(): os.kill(int(pid), 15)
atexit.register(stop)
n = 0
def rpc(method, params, note=False):
    global n
    msg = {"jsonrpc": "2.0", "method": method, "params": params}
    if not note: n += 1; msg["id"] = n
    mcp.stdin.write(json.dumps(msg) + "\n"); mcp.stdin.flush()
    if not note:
        r = json.loads(mcp.stdout.readline()); assert r["id"] == n, r
        assert "result" in r, r
        return r["result"]
def tool(tool_name, /, ok=True, **args):
    r = rpc("tools/call", {"name": tool_name, "arguments": args}); t = r["content"][0]["text"]
    assert bool(r.get("isError")) != ok, (tool_name, t)
    return json.loads(t)
passed = 0
def check(what, cond, info=""):
    global passed
    print(("PASS " if cond else "FAIL ") + what, "" if cond else info); passed += bool(cond)
    if not cond: finish(1)
def finish(code):
    sys.exit(code)

init = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "e2e", "version": "1"}})
rpc("notifications/initialized", {}, note=True)
check("MCP handshake", init["serverInfo"]["name"] == "infuse")
check("19 tools listed", len(rpc("tools/list", {})["tools"]) == 19)
r = tool("configure_keycloak", realm="shop", audience="orders-api", clients=[{"id": "web", "secret": "s3cret-web"}, {"id": "public"}],
     users=[{"username": "ada", "password": "pw-ada", "roles": ["customer"], "email": "ada@example.com"}, {"username": "bob", "password": "pw-bob", "roles": []}])
check("engine started by the bridge", r["issuer"] == f"http://localhost:{MOCK}/realms/shop", r)
api = subprocess.Popen([sys.executable, str(pathlib.Path(__file__).with_name("sample_api.py"))], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    env={**os.environ, **pg, "KEYCLOAK_ISSUER": r["issuer"], "PAYMENTS_URL": f"http://localhost:{MOCK}", "API_PORT": API}); time.sleep(2)
tool("set_environment", name="local", variables={"api": f"http://localhost:{API}"})
tool("run_sql", connection="shop", sql="TRUNCATE orders RESTART IDENTITY")

order = {"type": "request", "name": "Create the order", "method": "POST", "url": "{{api}}/orders", "headers": {"Authorization": "Bearer {{token}}", "X-Trace": "{{api_key}}"}, "body": {"item": "tea", "qty": 2}}
tool("save_test", name="create order", description="A customer can order", steps=[
    {"type": "reset_mocks", "name": "Start clean"},
    {"type": "mock", "name": "Payments accept the charge", "mock": "charge", "method": "POST", "path": "/v1/charges", "response": {"status": 200, "body": {"ok": True}}},
    {"type": "request", "name": "Sign in", "method": "POST", "url": "{{mock_url}}/realms/shop/protocol/openid-connect/token", "body_type": "form",
     "body": {"grant_type": "password", "client_id": "web", "client_secret": "s3cret-web", "username": "ada", "password": "pw-ada"}, "expect": {"status": 200}, "save": {"token": "body.access_token"}},
    {**order, "expect": {"status": 201, "body.status": "new", "body.id": {"exists": True}}, "save": {"order_id": "$.body.id"}},
    {"type": "sql", "name": "The order is stored", "connection": "shop", "sql": "SELECT id, customer, item, qty, status FROM orders WHERE id = $1", "params": ["{{order_id}}"], "expect": {"row_count": 1, "rows[0].customer": "ada", "rows[0].qty": 2}},
    {"type": "mock_calls", "name": "Payments were charged once", "mock": "charge", "expect": {"count": 1, "calls[0].body.customer": "ada"}}])
run = tool("run_test", name="create order")
check("POST /orders flow", run["passed"], json.dumps(run, indent=1))
again = tool("run_test", name="create order"); check("the test reruns", again["passed"], again)

tok = lambda **a: tool("issue_token", realm="shop", client_id="web", **a)["access_token"]
status = lambda t: tool("send_request", **{k: v for k, v in order.items() if k not in ("type", "name")}, variables={"token": t})["status"]
check("issued token accepted", status(tok(username="ada")) == 201)
check("expired token refused", status(tok(username="ada", expires_in=-60)) == 401)
good = tok(username="ada"); h, p, s = good.split("."); check("tampered token refused", status(f"{h}.{p[:-4]}AAAA.{s}") == 401)
check("missing role refused", status(tok(username="bob")) == 403)
tool("set_mock", name="declined", method="POST", path="/v1/charges", body={"customer": "ada"}, response={"status": 402, "body": {"error": "declined"}})
check("the more specific mock wins", status(good) == 402)
tool("reset_mocks", remove_mocks=True, mock="declined")

base = f"http://localhost:{MOCK}/realms/shop/protocol/openid-connect"
form = lambda path, **b: tool("send_request", method="POST", url=base + path, body_type="form", body=b)
check("wrong password refused", form("/token", grant_type="password", client_id="public", username="ada", password="no")["status"] == 401)
check("wrong client secret refused", form("/token", grant_type="client_credentials", client_id="web", client_secret="no")["status"] == 401)
check("client credentials work", form("/token", grant_type="client_credentials", client_id="web", client_secret="s3cret-web")["status"] == 200)
t = form("/token", grant_type="password", client_id="public", username="ada", password="pw-ada")["body"]
check("refresh works", form("/token", grant_type="refresh_token", client_id="public", refresh_token=t["refresh_token"])["status"] == 200)
check("access token is not a refresh token", form("/token", grant_type="refresh_token", client_id="public", refresh_token=t["access_token"])["status"] == 400)
check("introspection", form("/token/introspect", client_id="public", token=t["access_token"])["body"]["active"] is True and form("/token/introspect", client_id="public", token="x.y.z")["body"]["active"] is False)
check("userinfo", tool("send_request", url=base + "/userinfo", headers={"Authorization": "Bearer " + t["access_token"]})["body"]["email"] == "ada@example.com")

tool("set_mock", name="item", path="/items/{id}", response={"body": {"id": "{{request.path.id}}"}, "headers": {"X-From": "mock"}, "delay_ms": 700})
def slow(i):
    with urllib.request.urlopen(f"http://localhost:{MOCK}/items/{i}") as r: return json.load(r)["id"], r.headers["X-From"]
t0 = time.time()
with concurrent.futures.ThreadPoolExecutor(6) as ex: got = list(ex.map(slow, range(6)))
took = time.time() - t0
check(f"mock templating and headers", got == [(str(i), "mock") for i in range(6)], got)
print(f"     6 calls delayed 0.7 s each took {took:.1f} s")
check("delayed calls overlap", took < 2.9, took)

bad = {"name": "bad", "steps": [{"type": "request", "url": "{{api}}/nope", "expect": {"status": 200}}, {"type": "sql", "connection": "shop", "sql": "select 1"}]}
tool("save_test", **bad); f = tool("run_test", name="bad")
check("a failing test says so and stops", not f["passed"] and [s["status"] for s in f["steps"]] == ["failed", "skipped"], f)
check("unknown variable is explained", "unknown variable" in tool("send_request", ok=False, url="{{nope}}/x")["error"])
check("bad step type is refused", "unknown type" in tool("save_test", ok=False, name="x", steps=[{"type": "zap"}])["error"])

if MAC:
    def window(*lines):
        """Works the window without a screen: clicks are points in its 1240 x 800 content."""
        r = subprocess.run([exe, "drive"], env=env, input="\n".join(["wait 400", *lines, "wait 400"]), text=True, capture_output=True, timeout=60)
        check("the window ran", r.returncode == 0, r.stderr)
    second = subprocess.run([exe, "app"], env=env, text=True, capture_output=True, timeout=20)
    check("a second copy says one is open", second.returncode != 0 and "already open" in second.stderr, second)
    window("key 3 cmd", "key n cmd", "wait 60", "text w mock", "click 900 82", "key end", "text win", "click 840 600", 'text {"made": "here"}', "key s cmd", "wait 400",
           "key 1 cmd", "key n cmd", "wait 60", "text w request", "click 800 82", "text {{mock_url}}/win", "key s cmd", "wait 400", "key enter cmd")
    check("a mock and a request made in the window work", tool("send_request", use="w request")["body"] == {"made": "here"})
    sent = len([c for c in tool("get_mock_calls", limit=100)["calls"] if c["path"] == "/win"]); check("Cmd+Return sends", sent == 2, sent)
    window("key 4 cmd", "key n cmd", "wait 60", "text a window", "click 600 101", "text 127.0.0.1", "click 970 101", "key a cmd", f"text {pg['PGPORT']}",
           "click 600 164", f"text {pg['PGUSER']}", "click 880 164", f"text {pg['PGDATABASE']}", "click 750 227", f"text {pg['PGPASSWORD']}", "key s cmd", "wait 800",
           "key 2 cmd", "wait 60", "click 250 107", "wait 60", "click 800 200", "text CREATE TABLE IF NOT EXISTS from_window (n int)", "key enter cmd", "wait 1200")
    r = tool("run_sql", connection="a window", sql="SELECT count(*) AS n FROM from_window"); check("a connection and SQL typed in the window work", r["rows"] == [{"n": 0}], r)
    tool("run_sql", connection="shop", sql="DROP TABLE from_window")
    window("key 5 cmd", "wait 60", "click 250 107", "wait 800", "click 800 160", "key end", "key enter", "text word = tea", "click 600 762", "text pin", "click 960 762", "text pin-from-window", "key s cmd", "wait 800")
    tool("set_mock", name="w echo", method="POST", path="/echo", body={"a": "tea", "b": "pin-from-window"}, response={"status": 200})
    r = tool("send_request", method="POST", url="{{mock_url}}/echo", body={"a": "{{word}}", "b": "{{pin}}"}); check("variables and secrets typed in the window work", r["status"] == 200 and "pin-from-window" not in json.dumps(r), r)
    window("key 3 cmd", "key f cmd", "wait 60", "text W MOCK", "wait 60", "click 250 107", "wait 60", "click 900 82", "key end", "text 2", "key s cmd", "wait 400")
    check("the filter narrows the list", [m["path"] for m in tool("list_mocks")["mocks"] if m["name"] == "w mock"] == ["/win2"], tool("list_mocks"))
    before = tool("get_run")["runs"][0]["id"]
    window("key 6 cmd", "wait 60", "click 434 197", "wait 2500", "key 4 cmd", "wait 60", "click 250 107", "wait 60", "click 1137 38", "wait 200", "click 766 431", "wait 800")
    r = tool("get_run")["runs"][0]; check("the Run button runs a test", r["id"] > before and r["test"] == "create order" and r["passed"], r)
    check("Delete removes a connection", "a window" not in json.dumps(tool("list_connections")))

# A feature the way an agent verifies one: cases that set up, call, look, and clean up.
filed = {"project": "shop", "feature": "Orders"}
sign_in = {"type": "token", "name": "Sign in", "realm": "shop", "client_id": "web", "username": "ada", "save": {"token": "access_token"}}
tool("save_test", name="stores an order", **filed, steps=[{"type": "note", "text": "## Why\n\nAn order **must** be stored."}, sign_in,
    {**order, "expect": {"status": 201}, "save": {"order_id": "body.id"}},
    {"type": "sql", "name": "Stored", "connection": "shop", "sql": "SELECT customer FROM orders WHERE id = $1", "params": ["{{order_id}}"], "expect": {"rows[0].customer": "ada"}}])
tool("save_test", name="survives an outage", **filed, steps=[{"type": "mock", "name": "Payments are down", "mock": "down", "method": "POST", "path": "/v1/charges", "body": {"customer": "ada"}, "response": {"status": 503}}, sign_in,
    {**order, "expect": {"status": 201}}, {"type": "set", "name": "Not reached", "values": {"a": 1}}, {"type": "reset_mocks", "name": "Payments are back", "remove_mocks": True, "mock": "down", "always": True}])
f = tool("run_test", **filed)
check("a feature runs as one and says why it failed", not f["passed"] and [t["passed"] for t in f["tests"]] == [True, False] and "step 3" in f["tests"][1]["why"] and "expected to be 201" in f["tests"][1]["why"], f)
down = tool("get_run", id=f["tests"][1]["run_id"])
check("clean-up runs after a failure", [x["status"] for x in down["steps"]] == ["passed", "passed", "failed", "skipped", "passed"] and "down" not in [m["name"] for m in tool("list_mocks")["mocks"]], down)
one = tool("run_test", name="stores an order", step=3)
check("one step runs alone, with a fresh sign-in", one["passed"] and one["only"] == 3 and "from" in one["steps"][3] and "from" not in one["steps"][2] and one["steps"][2]["result"]["status"] == 201, one)
check("a step alone does not count as a run of the test", [t["last_run"]["id"] for t in tool("run_test")["tests"] if t["name"] == "stores an order"] == [f["tests"][0]["run_id"]])
check("a step that is not there is explained", "step" in tool("run_test", ok=False, name="stores an order", step=9)["error"])
tool("reset_mocks")
tool("save_test", name="waits", steps=[{"type": "mock_calls", "name": "It arrives", "mock": "item", "wait_ms": 6000, "expect": {"count": 1}}])
with concurrent.futures.ThreadPoolExecutor(1) as ex:
    late = ex.submit(lambda: (time.sleep(0.6), slow(1))); w = tool("run_test", name="waits"); late.result()
check("a step waits for what takes a while", w["passed"] and w["steps"][0]["tries"] > 1 and w["duration_ms"] < 5000, w)
tool("save_test", name="survives an outage", steps=[{"type": "note", "text": "Fixed later."}])
check("saving again keeps the filing", len(tool("run_test", **filed)["tests"]) == 2)
fdoc = tool("write_doc", title="Orders", text="How orders behave.", **filed); fpage = open(fdoc["path"]).read()
check("a feature's page has every test", "2 of 2 tests passed" in fpage and "## stores an order" in fpage and "### Why" in fpage and "| ada |" in fpage, fpage)
if MAC:
    window("key 6 cmd", "wait 60", "click 330 182", "wait 60", "key enter cmd", "wait 1500")
    r = tool("get_run")["runs"][:2]; check("Cmd+Return runs an open feature", {x["test"] for x in r} == {"stores an order", "survives an outage"} and all(x["passed"] for x in r), r)
    window("key 7 cmd", "wait 60", "click 330 107", "wait 300", "key enter cmd", "wait 1500")
    newer = open(fdoc["path"]).read(); check("Run again renews the page", newer != fpage and "2 of 2 tests passed" in newer and "How orders behave." in newer, newer)
    open(fdoc["path"], "a").write("By hand.\n"); last = tool("get_run")["runs"][0]["id"]
    window("key 7 cmd", "wait 60", "click 330 107", "wait 300", "key enter cmd", "wait 800")
    check("a page edited by hand is left alone", open(fdoc["path"]).read() == newer + "By hand.\n" and tool("get_run")["runs"][0]["id"] == last)

shots = []
if MAC:
    def shot(**a):
        r = tool("screenshot", **a); data = open(r["path"], "rb").read()
        assert data.startswith(b"\x89PNG") and os.path.dirname(r["path"]) == docs, r
        return r, data
    cli("secret", "local", "odd", inp='a b/c&"é"')
    HID = "********"
    # A picture that hides a secret is byte for byte the picture of the mask itself.
    def same(what, real, hidden, **panel):
        real(); a = shot(file="mask", **panel)[1]; hidden(); check(f"no secrets in the picture of {what}", a == shot(file="mask", **panel)[1])
    send = lambda url, note, body: lambda: tool("send_request", method="POST", url=url, headers={"X-Note": note}, body=body)
    at = f"http://localhost:{MOCK}/none"
    a, b = send(at + "?k=a%20b%2Fc%26%22%C3%A9%22", "{{api_key}}", {"note": "x {{odd}}", "apiKey": "one"}), send(at + "?k=" + HID, HID, {"note": "x " + HID, "apiKey": "two"})
    same("a request", a, b, panel="request")
    log = json.dumps(tool("get_mock_calls", limit=5)); check("the mock call log hides saved secrets", HID in log and "sk-very-secret" not in log and "b/c" not in log, log)
    answer = lambda body: lambda: tool("set_mock", name="leak", path="/leak", response={"body": body})
    same("a mock", answer({"v": 'a b/c&"é"', "refresh_token": "one"}), answer({"v": HID, "refresh_token": "two"}), panel="mocks", name="leak")
    tool("reset_mocks", remove_mocks=True, mock="leak")
    for panel in ("window", "mocks", "run"): shot(panel=panel)
    for panel, step, words in (("request", 4, "The request"), ("response", 4, "The answer"), ("db", 5, "The stored row")):
        r, _ = shot(panel=panel, run_id=run["id"], step=step, file=f"../create order {panel}"); shots.append({"file": r["file"], "caption": words})
    check("pictures are named and described", shots[0]["file"] == "create-order-request.png" and "step 5" in r["shows"], r)
    check("a wrong step is explained", "not a finished sql step" in tool("screenshot", ok=False, panel="db", run_id=run["id"], step=4)["error"])
    check("a missing picture is explained", "no picture" in tool("write_doc", ok=False, title="x", screenshots=["../../nope"])["error"])
    with concurrent.futures.ThreadPoolExecutor(4) as ex: got = list(ex.map(lambda i: cli("call", "screenshot", json.dumps({"panel": "run", "file": f"many {i}"})), range(4)))
    check("four pictures at once", len({json.loads(g)["file"] for g in got}) == 4, got)

doc = tool("write_doc", title="Create an order", file="../../etc/create order", text="Customers create orders with a Keycloak token.", run_id=run["id"], screenshots=shots)
page = open(doc["path"]).read()
check("the page stays in the docs folder", os.path.dirname(doc["path"]) == docs, doc)
check("the page has the real data", "POST http://localhost:4290/orders" in page and "| 1 | ada | tea | 2 | new |" in page, page)
if MAC: check("the page shows the pictures beside it", all(f"![{s['caption']}]({s['file']})" in page and os.path.exists(os.path.join(docs, s["file"])) for s in shots), page[:600])
for name, blob in {"page": page, "feature page": fpage, "one step": json.dumps(one), "run": json.dumps(run), "stored run": json.dumps(tool("get_run", id=run["id"])), "mock calls": json.dumps(tool("get_mock_calls", limit=100)), "environments": json.dumps(tool("list_environments")), "connections": json.dumps(tool("list_connections"))}.items():
    check(f"no secrets in {name}", not any(x in blob for x in ["sk-very-secret", "eyJ", "pw-ada", "s3cret-web", "infuse-test"]), blob[:3000])
export = os.path.join(home, "x.json"); cli("export", export); text = open(export).read()
check("export has the test and no stored secrets", "create order" in text and not any(x in text for x in ["infuse-test", "sk-very-secret", "keycloak_key"]))
env2 = {**env, "INFUSE_HOME": workspace()}
check("import works", "imported" in subprocess.run([exe, "import", export], env=env2, text=True, capture_output=True).stdout)
check("private files are owner-only", all(os.stat(os.path.join(home, f)).st_mode & 0o77 == 0 for f in (["token"] if MAC else ["token", "secrets.json"])))
if MAC:
    left = [f.name for f in pathlib.Path(home).rglob("*") if f.is_file() and any(x in f.read_bytes() for x in [b"infuse-test", b"sk-very-secret"])]
    check("secrets are in the Keychain and in no file", keychain("find", home) and left == [], left)
    old = workspace(); env3 = {**env, "INFUSE_HOME": old, "INFUSE_PORT": "4282", "INFUSE_MOCK_PORT": "4283"}; file = pathlib.Path(old, "secrets.json")
    go = lambda *a, inp="": subprocess.run([exe, *a], env=env3, input=inp, text=True, capture_output=True)
    file.write_text("{broken"); r = go("secret", "local", "a", inp="1")
    check("a broken secrets.json is left alone", r.returncode != 0 and file.read_text() == "{broken" and not keychain("find", old), r)
    file.write_text(json.dumps({"conn:shop": pg["PGPASSWORD"], "env:local:old_key": 'k "é" 1'})); r = go("secret", "local", "new_key", inp="k2")
    check("secrets.json moves to the Keychain", r.returncode == 0 and not file.exists() and keychain("find", old), r)
    # Infuse itself must use the moved values: `security` would make macOS ask the person first.
    moved = subprocess.Popen([exe, "serve"], env=env3, stderr=subprocess.DEVNULL)
    atexit.register(moved.kill)
    call = lambda tool_name, /, **args: go("call", tool_name, json.dumps(args))
    for _ in range(50):
        if call("list_requests").returncode == 0: break
        time.sleep(0.1)
    go("import", export)
    r = call("screenshot"); check("without a window there is no picture", r.returncode != 0 and ("infuse serve" in r.stderr or "docs folder" in r.stderr), r)
    call("set_mock", name="echo", method="POST", path="/echo", body={"a": 'k "é" 1', "b": "k2"}, response={"status": 200})
    echo = lambda b: json.loads(call("send_request", method="POST", url="{{mock_url}}/echo", body={"a": "{{old_key}}", "b": b}).stdout)["status"]
    check("moved and new variables work", echo("{{new_key}}") == 200 and echo("wrong") != 200)
    r = call("run_sql", connection="shop", sql="SELECT 1 AS one"); check("the moved database password works", '"one"' in r.stdout, r)
    moved.kill()
req = urllib.request.Request(f"http://127.0.0.1:{PORT}/tool/list_connections", b"{}", {"Authorization": "Bearer nope"})
try: urllib.request.urlopen(req); code = 200
except urllib.error.HTTPError as e: code = e.code
check("tool server needs the workspace token", code == 401)
pathlib.Path("/tmp/page.md").write_text(page)
print(f"\n{passed} checks passed"); finish(0)
