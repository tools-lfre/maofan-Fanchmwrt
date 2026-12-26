#!/usr/bin/env python3
"""Build architecture-independent .ipk packages for maofan&Fanchmwrt.

Produces opkg/apk-unpack compatible tar.gz ipks in dist/, plus SHA256SUMS.txt
and latest.json consumed by install.sh and the in-browser update check.
"""

import hashlib
import io
import json
import tarfile
import time
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'dist'
VERSION = '1.0'
BASE_VERSION = '1.0'
BUILD_MTIME = int(time.time())

PACKAGES = {
    'luci-theme-fanchm-maofan': {
        'depends': 'luci-base',
        'description': 'FanchmWrt-style enterprise blue LuCI theme for MaoFan dashboard',
        'postinst': (
            '#!/bin/sh\n'
            '[ -n "${IPKG_INSTROOT:-}" ] && exit 0\n'
            '/etc/uci-defaults/31-luci-theme-fanchm-maofan\n'
            'rm -rf /tmp/luci-indexcache* /tmp/luci-modulecache\n'
            '[ -f /usr/lib/opkg/status ] && touch /usr/lib/opkg/status 2>/dev/null || true\n'
            '[ -f /lib/apk/db/installed ] && touch /lib/apk/db/installed 2>/dev/null || true\n'
            'exit 0\n'
        ),
        'prerm': (
            '#!/bin/sh\n'
            '[ -n "${IPKG_INSTROOT:-}" ] && exit 0\n'
            '[ "$1" = upgrade ] && exit 0\n'
            'uci -q delete luci.themes.iKuai_Openwrt\n'
            'uci -q delete luci.themes.FanchmMaofan\n'
            'if [ "$(uci -q get luci.main.mediaurlbase)" = "/luci-static/fanchm-maofan" ]; then\n'
            '  if [ -d /www/luci-static/maofan ]; then uci set luci.main.mediaurlbase=/luci-static/maofan\n'
            '  elif [ -d /www/luci-static/argon ]; then uci set luci.main.mediaurlbase=/luci-static/argon\n'
            '  else uci set luci.main.mediaurlbase=/luci-static/bootstrap; fi\n'
            'fi\n'
            'uci commit luci\n'
            'rm -rf /tmp/luci-indexcache* /tmp/luci-modulecache\n'
            'exit 0\n'
        ),
    },
    'luci-app-maofan-appfilter': {
        'depends': 'luci-theme-maofan',
        'description': 'MaoFan & FanchmWrt DPI application, URL and browsing activity panel',
        'postinst': (
            '#!/bin/sh\n'
            '[ -n "${IPKG_INSTROOT:-}" ] && exit 0\n'
            '/etc/init.d/rpcd reload >/dev/null 2>&1 || true\n'
            'if command -v ubus >/dev/null 2>&1 && ! ubus list maofan-appfilter >/dev/null 2>&1; then\n'
            '  /etc/init.d/rpcd restart >/dev/null 2>&1 || true\n'
            'fi\n'
            'rm -rf /tmp/luci-indexcache* /tmp/luci-modulecache\n'
            'exit 0\n'
        ),
        'prerm': (
            '#!/bin/sh\n'
            '[ -n "${IPKG_INSTROOT:-}" ] && exit 0\n'
            '[ "$1" = upgrade ] && exit 0\n'
            '/etc/init.d/rpcd reload >/dev/null 2>&1 || true\n'
            'exit 0\n'
        ),
    },
}


def archive(items):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz', format=tarfile.USTAR_FORMAT) as tar:
        dirs = set()
        for name, _, _ in items:
            parent = PurePosixPath(name).parent
            while str(parent) not in ('.', '/'):
                dirs.add(parent.as_posix())
                parent = parent.parent
        for directory in sorted(dirs, key=lambda p: (len(Path(p).parts), p)):
            info = tarfile.TarInfo('./' + directory)
            info.type = tarfile.DIRTYPE
            info.mode = 0o755
            info.uid = info.gid = 0
            info.mtime = BUILD_MTIME
            tar.addfile(info)
        for name, data, mode in items:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = mode
            info.uid = info.gid = 0
            info.mtime = BUILD_MTIME
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def is_executable(path):
    return (
        'uci-defaults/' in path
        or 'etc/init.d/' in path
        or '/usr/libexec/rpcd/' in path
        or path.endswith('.sh')
    )


def main():
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob('*.ipk'):
        old.unlink()

    built = []
    for name, meta in PACKAGES.items():
        src = ROOT / 'package' / name / 'files'
        assert src.is_dir(), 'missing package files: %s' % src
        files = []
        for f in sorted(src.rglob('*')):
            if not f.is_file():
                continue
            rel = f.relative_to(src).as_posix()
            if any(part.startswith('.') for part in rel.split('/')):
                continue
            path = './' + rel
            mode = 0o755 if is_executable(path) else 0o644
            files.append((path, f.read_bytes(), mode))
        assert files, 'empty package: %s' % name
        control = (
            'Package: %s\n'
            'Version: %s\n'
            'Architecture: all\n'
            'Depends: %s\n'
            'Section: luci\n'
            'License: Apache-2.0\n'
            'Description: %s\n'
            'Installed-Size: %d\n'
        ) % (name, VERSION, meta['depends'], meta['description'], sum(len(x[1]) for x in files))
        controls = [
            ('./control', control.encode('utf-8'), 0o644),
            ('./postinst', meta['postinst'].encode('utf-8'), 0o755),
            ('./prerm', meta['prerm'].encode('utf-8'), 0o755),
            ('./postrm', meta['prerm'].encode('utf-8'), 0o755),
        ]
        ipk = archive([
            ('./debian-binary', b'2.0\n', 0o644),
            ('./control.tar.gz', archive(controls), 0o644),
            ('./data.tar.gz', archive(files), 0o644),
        ])
        out = OUT / ('%s_%s_all.ipk' % (name, VERSION))
        out.write_bytes(ipk)
        built.append(out.name)
        print('%-34s %8d bytes  %2d files' % (out.name, len(ipk), len(files)))

    sums = ''.join(
        hashlib.sha256((OUT / name).read_bytes()).hexdigest() + '  ' + name + '\n'
        for name in sorted(built)
    )
    with open(OUT / 'SHA256SUMS.txt', 'w', encoding='ascii', newline='\n') as f:
        f.write(sums)
    with open(OUT / 'latest.json', 'w', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps({
            'version': BASE_VERSION,
            'release': 1,
            'package_version': VERSION,
            'updated': time.strftime('%Y-%m-%d', time.gmtime()),
            'packages': built,
            'base_packages': [
                'maofan-data',
                'luci-app-maofan',
                'luci-theme-maofan',
            ],
            'theme': 'iKuai_Openwrt',
            'mediaurlbase': '/luci-static/fanchm-maofan',
            'notes': 'FanchmWrt-style one-click theme with DPI application & URL panel',
        }, ensure_ascii=False, indent=2) + '\n')
    print('Wrote SHA256SUMS.txt and latest.json')


if __name__ == '__main__':
    main()
