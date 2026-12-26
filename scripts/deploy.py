#!/usr/bin/env python3
"""Deploy the maofan-appfilter extension to an OpenWrt / FanchmWrt device over SSH.

Uses only SSH exec (base64 chunks) so it works with dropbear, which has no SFTP server.
"""
import argparse
import base64
import os
import posixpath
import sys

try:
    import paramiko
except ImportError:
    sys.exit("ERROR: paramiko is required (pip install paramiko)")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES_DIR = os.path.join(ROOT, "package", "luci-app-maofan-appfilter", "files")
INSTALL_SH = "sh -c \"$(curl -fsSL https://raw.githubusercontent.com/tools-lfre/luci-theme-maofan/main/install.sh || wget -qO- https://raw.githubusercontent.com/tools-lfre/luci-theme-maofan/main/install.sh)\""


def run_ssh(client, cmd, timeout=90):
    _, stdout, stderr = client.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode("utf-8", "replace").strip()
    err = stderr.read().decode("utf-8", "replace").strip()
    return out, err


def upload(client, local_path, remote_path, mode):
    payload = base64.b64encode(open(local_path, "rb").read()).decode("ascii")
    remote_dir = posixpath.dirname(remote_path)
    _, err = run_ssh(client, "mkdir -p '%s'" % remote_dir)
    if err:
        raise RuntimeError("mkdir %s failed: %s" % (remote_dir, err))
    for idx in range(0, len(payload), 3000):
        chunk = payload[idx:idx + 3000]
        op = ">" if idx == 0 else ">>"
        cmd = "printf '%%s' '%s' | base64 -d %s '%s'" % (chunk, op, remote_path)
        _, err = run_ssh(client, cmd)
        if err:
            raise RuntimeError("upload %s failed: %s" % (remote_path, err))
    _, err = run_ssh(client, "chmod %04o '%s'" % (mode, remote_path))
    if err:
        raise RuntimeError("chmod %s failed: %s" % (remote_path, err))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("ROUTER_HOST", "172.16.20.89"))
    ap.add_argument("--user", default=os.environ.get("ROUTER_USER", "root"))
    ap.add_argument("--password", default=os.environ.get("ROUTER_PASSWORD", "password"))
    ap.add_argument("--port", type=int, default=22)
    ap.add_argument("--extension-only", action="store_true")
    args = ap.parse_args()

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(args.host, port=args.port, username=args.user,
                   password=args.password or None, timeout=20)

    if not args.extension_only:
        print("[1/3] Installing upstream luci-theme-maofan (one-line installer)...")
        out, err = run_ssh(client, INSTALL_SH, timeout=240)
        if out:
            print(out[-1500:])
        if err:
            print("[stderr]", err[-600:])
    else:
        print("[1/3] Skipping upstream MaoFan install (--extension-only)")

    print("[2/3] Uploading extension files...")
    for dirpath, _, filenames in os.walk(FILES_DIR):
        rel_dir = os.path.relpath(dirpath, FILES_DIR).replace("\\", "/")
        for name in filenames:
            local_path = os.path.join(dirpath, name)
            rel_path = name if rel_dir == "." else posixpath.join(rel_dir, name)
            remote_path = "/" + rel_path
            mode = 0o755 if remote_path == "/usr/libexec/rpcd/maofan-appfilter" else 0o644
            upload(client, local_path, remote_path, mode)
            print("  + %s (%04o)" % (remote_path, mode))

    print("[3/3] Restarting rpcd and verifying ubus registration...")
    run_ssh(client, "/etc/init.d/rpcd restart >/dev/null 2>&1")
    import time
    out = ""
    for _ in range(10):
        out, _ = run_ssh(client, "ubus -v list maofan-appfilter")
        if out:
            break
        time.sleep(0.5)
    print(out or "WARN: maofan-appfilter not registered")
    client.close()


if __name__ == "__main__":
    main()
