"""TokenDrawer receiver. Takes token counts from Claude Code, nothing else.

Port 4318: receives, for the tunnel. Needs the secret path.
Port 4319: shows the totals and gives them to TokenDrawer, for the home network only.
"""
import hmac, json, os, threading, uuid, zlib
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

SECRET = os.environ.get("SECRET_PATH", "")
FILE = os.environ.get("DATA_FILE", "/data/tokens.jsonl")
MAX = 1_000_000
KEEP = ("session.id", "ccr.session.id", "vcs.repository.name", "model", "type", "query_source", "app.entrypoint")
LOCK = threading.Lock()


def value(v):
    for k in ("stringValue", "intValue", "doubleValue", "boolValue"):
        if k in (v or {}):
            return v[k]


def points(body):
    """The token counts in an OTLP message. Everything else is dropped."""
    for rm in body.get("resourceMetrics", []):
        base = {a["key"]: value(a.get("value")) for a in rm.get("resource", {}).get("attributes", [])}
        for sm in rm.get("scopeMetrics", []):
            for m in sm.get("metrics", []):
                if m.get("name") != "claude_code.token.usage" or "sum" not in m:
                    continue
                for p in m["sum"].get("dataPoints", []):
                    a = {**base, **{x["key"]: value(x.get("value")) for x in p.get("attributes", [])}}
                    n = float(p.get("asDouble", p.get("asInt", 0)))
                    yield {"received": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           "start": str(p.get("startTimeUnixNano", "")), "time": str(p.get("timeUnixNano", "")),
                           "delta": m["sum"].get("aggregationTemporality") in (1, "AGGREGATION_TEMPORALITY_DELTA"),
                           "tokens": n, **{k: str(a[k])[:200] for k in KEEP if a.get(k) is not None}}


class Quiet(BaseHTTPRequestHandler):
    server_version, sys_version = "receiver", ""
    timeout = 20

    def log_message(self, *a):
        pass

    def answer(self, code, text="", kind="text/plain; charset=utf-8"):
        data = text.encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Receive(Quiet):
    def do_GET(self):
        self.answer(404, "Nothing to see here\n")

    def do_POST(self):
        want = ("/" + SECRET + "/v1/metrics").encode()
        if not hmac.compare_digest(self.path.encode("utf-8", "replace"), want):
            return self.answer(404)
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self.answer(411)
        if not 0 <= size <= MAX:
            return self.answer(413)
        raw = self.rfile.read(size)
        try:
            if self.headers.get("Content-Encoding") == "gzip":
                raw = zlib.decompressobj(31).decompress(raw, MAX)
            rows = list(points(json.loads(raw)))
        except Exception:
            return self.answer(400)
        if rows:
            with LOCK, open(FILE, "a", encoding="utf-8") as f:
                f.writelines(json.dumps(r) + "\n" for r in rows)
            print(f"{len(rows)} token counts received", flush=True)
        self.answer(200, "{}", "application/json")


def file_id():
    """Tells TokenDrawer whether this is still the same list of counts."""
    path = FILE + ".id"
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(uuid.uuid4().hex)
    with open(path, encoding="utf-8") as f:
        return f.read()


class Show(Quiet):
    def data(self, query):
        """The counts from a position in the file, up to about 1 MB of whole lines."""
        try:
            start = max(0, int(query.get("from", ["0"])[0]))
            limit = min(MAX, max(0, int(query.get("limit", [MAX])[0])))
        except ValueError:
            return self.answer(400)
        with LOCK:
            ident, raw = file_id(), b""
            if os.path.exists(FILE):
                with open(FILE, "rb") as f:
                    f.seek(start)
                    raw = f.read(limit)
        raw = raw[:raw.rfind(b"\n") + 1]
        rows = [json.loads(x) for x in raw.splitlines()]
        self.answer(200, json.dumps({"id": ident, "next": start + len(raw), "rows": rows}), "application/json")

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/data":
            return self.data(parse_qs(url.query))
        if self.path != "/":
            return self.answer(404)
        total, last = {}, None
        with LOCK:
            lines = open(FILE, encoding="utf-8").readlines() if os.path.exists(FILE) else []
        for line in lines:
            r = json.loads(line)
            last = r["received"]
            key = (r.get("vcs.repository.name", "no repository"), r.get("ccr.session.id", r.get("session.id", "?"))[:14])
            total.setdefault(key, {}).setdefault(r.get("type", "?"), 0)
            total[key][r.get("type", "?")] += r["tokens"]
        out = ["TokenDrawer receiver", f"Last data: {last or 'nothing received yet'}", ""]
        for (repo, sid), t in sorted(total.items()):
            out.append(f"{repo}  {sid}  {sum(t.values()):,.0f} tokens  " + "  ".join(f"{k} {v:,.0f}" for k, v in sorted(t.items())))
        self.answer(200, "\n".join(out) + "\n")


if __name__ == "__main__":
    if len(SECRET) < 24 or not SECRET.isalnum():
        raise SystemExit("Set SECRET_PATH to at least 24 letters and digits.")
    show = ThreadingHTTPServer(("0.0.0.0", 4319), Show)
    threading.Thread(target=show.serve_forever, daemon=True).start()
    print("Receiver is ready", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 4318), Receive).serve_forever()
