#!/usr/bin/env python3
"""Integration, boundary and stress verification for maofan&Fanchmwrt."""
import argparse
import base64
import concurrent.futures
import json
import os
import subprocess
import sys
import time

try:
    import paramiko
except ImportError:
    sys.exit("ERROR: paramiko is required (pip install paramiko)")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []


def record(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", name, (" — " + detail) if detail else ""))


def ssh(client, cmd, timeout=60):
    _, out, err = client.exec_command(cmd, timeout=timeout)
    return (out.read().decode("utf-8", "replace").strip(),
            err.read().decode("utf-8", "replace").strip())


def sh_quote(s):
    return "'" + s.replace("'", "'\\''") + "'"


def ubus_call(client, obj, method, payload=None):
    cmd = "ubus call %s %s" % (obj, method)
    if payload is not None:
        cmd += " " + sh_quote(json.dumps(payload, separators=(",", ":")))
    out, err = ssh(client, cmd)
    try:
        return json.loads(out), err
    except Exception:
        return None, (err or out)[:300]


def upload_b64(client, data, remote_path, mode="0644"):
    text = data if isinstance(data, str) else data.decode("utf-8")
    b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
    for i in range(0, len(b64), 3000):
        chunk = b64[i:i + 3000]
        op = ">" if i == 0 else ">>"
        _, err = ssh(client, "printf '%%s' '%s' | base64 -d %s '%s'" % (chunk, op, remote_path))
        if err:
            raise RuntimeError(err)
    ssh(client, "chmod %s '%s'" % (mode, remote_path))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="172.16.20.89")
    ap.add_argument("--user", default="root")
    ap.add_argument("--password", default="password")
    args = ap.parse_args()

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(args.host, username=args.user, password=args.password, timeout=20)

    print("=== 1. Deployment & API ===")
    out, _ = ssh(client, "ubus -v list maofan-appfilter")
    record("ubus object registered", "snapshot" in out and "visit_list" in out)

    for method, payload in [
        ("status", None),
        ("snapshot", None),
        ("class_list", None),
        ("visit_list", {"page": 1, "page_size": 20}),
    ]:
        res, err = ubus_call(client, "maofan-appfilter", method, payload)
        record("method %s returns JSON" % method, res is not None, err if res is None else "")

    snap, _ = ubus_call(client, "maofan-appfilter", "snapshot")
    record("snapshot has counts/clients/engine",
           bool(snap and all(k in snap for k in ("counts", "clients", "engine", "history"))))
    record("URL truncation bound <= 512",
           all(len(c.get("url", "")) <= 512 for c in (snap or {}).get("clients", [])))
    record("MAC normalized lowercase",
           all(c.get("mac", "") == c.get("mac", "").lower() for c in (snap or {}).get("clients", [])))

    print("=== 2. Boundary parameters ===")
    boundary_cases = [
        ("page negative", {"page": -5, "page_size": 10}),
        ("page huge", {"page": 999999, "page_size": 10}),
        ("page non-numeric", {"page": "abc", "page_size": 10}),
        ("page_size zero", {"page": 1, "page_size": 0}),
        ("page_size huge", {"page": 1, "page_size": 99999}),
        ("mac uppercase", {"page": 1, "page_size": 10, "mac": "C6:F9:A9:58:46:0D"}),
        ("mac injection string", {"page": 1, "page_size": 10, "mac": "'; DROP TABLE--"}),
        ("mac very long", {"page": 1, "page_size": 10, "mac": "AA:" * 200}),
    ]
    for name, payload in boundary_cases:
        t0 = time.time()
        res, err = ubus_call(client, "maofan-appfilter", "visit_list", payload)
        ok = (res is not None and "total" in res and "list" in res
              and res.get("page", 0) >= 1 and 1 <= res.get("page_size", 0) <= 200)
        record(name, ok, "%.2fs" % (time.time() - t0) + ("" if ok else " " + str(err)))

    print("=== 3. Stress: 5000 proc visit rows ===")
    src, _ = ssh(client, "cat /usr/share/maofan/appfilter.uc")
    assert "const PROC_VISIT = '/proc/net/af_visit';" in src
    stress_uc = src.replace("const PROC_VISIT = '/proc/net/af_visit';",
                            "const PROC_VISIT = '/tmp/maofan_af_stress_visit';")
    upload_b64(client, stress_uc, "/tmp/maofan_af_stress.uc")

    rows = ["Mac                  Appid        Url"]
    long_url = "https://example.com/" + ("a" * 1024)
    for i in range(5000):
        mac = ("%02X:11:22:33:44:%02X" % (i % 256, (i * 7) % 256)).lower()
        appid = 1003 if i % 3 == 0 else (3001 if i % 3 == 1 else 0)
        url = long_url if i % 50 == 0 else ("https://site%d.example/path?x=%d&y=<script>" % (i % 17, i))
        rows.append("%s %s %s" % (mac, appid, url))
    upload_b64(client, "\n".join(rows) + "\n", "/tmp/maofan_af_stress_visit")

    t0 = time.time()
    out, err = ssh(client, "echo '{\"action\":\"snapshot\"}' | ucode /tmp/maofan_af_stress.uc", timeout=30)
    elapsed = time.time() - t0
    try:
        s = json.loads(out)
        ok = (s["counts"]["history"] <= 200 and elapsed < 5.0
              and all(len(r["url"]) <= 512 for r in s["history"]))
        record("5000-row snapshot bounded & fast", ok,
               "%.2fs, %d rows" % (elapsed, s["counts"]["history"]))
    except Exception as ex:
        record("5000-row snapshot bounded & fast", False, "%s %s" % (ex, (err or out)[:200]))

    t0 = time.time()
    out, err = ssh(client, "echo '{\"action\":\"visit_list\",\"args\":{\"page\":2,\"page_size\":50}}' | ucode /tmp/maofan_af_stress.uc", timeout=30)
    elapsed = time.time() - t0
    try:
        v = json.loads(out)
        record("5000-row visit_list pagination",
               v.get("page") == 2 and len(v.get("list", [])) > 0 and len(v.get("list", [])) <= 50
               and v.get("total_pages", 0) >= 2,
               "%.2fs, %d items, total_pages=%s" % (elapsed, len(v.get("list", [])), v.get("total_pages")))
    except Exception as ex:
        record("5000-row visit_list pagination", False, "%s %s" % (ex, (err or out)[:200]))

    ssh(client, "rm -f /tmp/maofan_af_stress.uc /tmp/maofan_af_stress_visit")

    print("=== 4. Concurrent ubus calls (20 threads) ===")
    def worker(_):
        res, err = ubus_call(client, "maofan-appfilter", "snapshot")
        return res is not None
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(worker, range(20)))
    record("20 concurrent snapshot calls", all(results), "%d/20 ok" % sum(results))

    print("=== 5. Missing OAF graceful degradation ===")
    ssh(client, "/etc/init.d/appfilter stop >/dev/null 2>&1")
    time.sleep(1)
    st, _ = ubus_call(client, "maofan-appfilter", "status")
    sn, _ = ubus_call(client, "maofan-appfilter", "snapshot")
    record("status without oafd", st is not None and "available" in st,
           "available=%s" % ((st or {}).get("available")))
    record("snapshot without oafd", sn is not None and "counts" in sn)
    ssh(client, "/etc/init.d/appfilter start >/dev/null 2>&1")
    sys_enable = ""
    for _ in range(20):
        sys_enable, _ = ssh(client, "cat /proc/sys/oaf/enable 2>/dev/null")
        if sys_enable == "1":
            break
        time.sleep(0.5)
    record("OAF restored after test", sys_enable == "1", "sys_enable=%s" % sys_enable)

    print("=== 6. Static syntax & patch check ===")
    js_path = os.path.join(ROOT, "package", "luci-app-maofan-appfilter", "files",
                           "www", "luci-static", "resources", "view", "maofan", "appfilter.js")
    try:
        proc = subprocess.run(["node", "--check", js_path], capture_output=True, text=True, timeout=15)
        record("JS syntax (node --check)", proc.returncode == 0, proc.stderr.strip()[:200])
    except FileNotFoundError:
        record("JS syntax (node --check)", False, "node not found")

    patch_path = os.path.join(ROOT, "patches", "0001-overview-embed-appfilter.patch")
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        rel = os.path.join("package", "maofan", "luci-app-maofan", "files",
                           "www", "luci-static", "resources", "view", "maofan", "overview.js")
        target = os.path.join(tmp, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        overview, _ = ssh(client, "cat /www/luci-static/resources/view/maofan/overview.js")
        with open(target, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(overview + "\n")
        try:
            proc = subprocess.run(["patch", "--dry-run", "-p1", "-i", patch_path],
                                  cwd=tmp, capture_output=True, text=True, timeout=15)
            combined = (proc.stdout + proc.stderr).strip()
            record("home patch applies cleanly", proc.returncode == 0, combined[:200])
        except FileNotFoundError:
            record("home patch applies cleanly", False, "patch not found")

    client.close()
    failed = [r for r in RESULTS if not r[1]]
    print("=== SUMMARY: %d/%d passed, %d failed ===" % (len(RESULTS) - len(failed), len(RESULTS), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
