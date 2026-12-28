"""Assert the locked feeds plus the bundled helpers provide the PassWall stack.

PassWall 26.12.13 and Xray 26.11.9 live in the pinned feeds, but the current
packages feed no longer carries four of PassWall's hard dependencies
(chinadns-ng, dns2socks, ipt2socks, tcping). They ship with this bundle as tiny
upstream Makefiles under overlay/package/, each pinning its own release and
SHA-256, so the stack resolves without touching a moving branch.
"""
import hashlib
import sys
import tarfile
from pathlib import Path, PurePosixPath

# luci-theme-material installs its media under htdocs/luci-static/material and
# registers the theme as luci.themes.Material, so mediaurlbase must name that
# directory. "material" alone would leave the UI without CSS/JS on the device.
THEME = 'material'
# LuCI language code; the catalogs themselves come from luci-i18n-*-zh-cn.
LANGUAGE = 'zh-cn'

# Packages that must exist as feed packages before .config is generated.
REQUIRED_FEED_PACKAGES = (
    'luci-app-passwall',
    'xray-core',
    'v2ray-geodata',
    'microsocks',
)

# PassWall dependencies the current packages feed dropped; this bundle carries
# their Makefiles in the overlay, so they must land in the source tree instead.
VENDORED_PACKAGES = (
    'chinadns-ng',
    'dns2socks',
    'ipt2socks',
    'tcping',
)

# Proxy stack retired with the OpenClash branch; it must not reappear.
RETIRED_FEED_PACKAGES = (
    'luci-app-openclash',
    'luci-theme-argon',
    'luci-app-argon-config',
)


def verify_digest(path, expected):
    """Raise unless the file at path has the expected SHA-256."""
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != expected:
        raise ValueError('input checksum mismatch: ' + str(path))


def safe_extract(archive, destination):
    """Extract a tarball while refusing absolute, escaping or special members."""
    destination = Path(destination)
    with tarfile.open(archive) as tar:
        for item in tar.getmembers():
            p = PurePosixPath(item.name)
            if p.is_absolute() or '..' in p.parts or not (item.isfile() or item.isdir()):
                raise ValueError('unsafe archive member: ' + item.name)
        tar.extractall(destination, filter='data')


def validate_core(data):
    """Refuse a prebuilt core that is not an un-UPXed little-endian ELF64 AArch64."""
    if data[:6] != b'\x7fELF\x02\x01' or int.from_bytes(data[18:20], 'little') != 183:
        raise ValueError('core must be little-endian ELF64 AArch64')
    if b'UPX!' in data[:65536]:
        raise ValueError('UPX-packed core is not allowed')
    return data


def feed_packages(source):
    """Return {package name: feed name} for every installed feed package."""
    root = Path(source) / 'package' / 'feeds'
    if not root.is_dir():
        raise ValueError('feeds are not installed: ' + str(root))
    names = {}
    for feed in sorted(p for p in root.iterdir() if p.is_dir()):
        for pkg in sorted(p for p in feed.iterdir() if p.is_dir() or p.is_symlink()):
            names[pkg.name] = feed.name
    return names


def assert_locked_packages(source):
    names = feed_packages(source)
    missing = [n for n in REQUIRED_FEED_PACKAGES if n not in names]
    if missing:
        raise ValueError('locked feeds are missing: ' + ', '.join(missing))
    return names


def assert_vendored_packages(source):
    """Raise unless every bundled helper Makefile reached the source tree."""
    root = Path(source) / 'package'
    missing = []
    for name in VENDORED_PACKAGES:
        makefile = root / name / 'Makefile'
        if not makefile.is_file():
            missing.append(name)
            continue
        text = makefile.read_text(encoding='utf-8', errors='replace')
        if 'PKG_NAME:=' + name not in text:
            raise ValueError('vendored Makefile names another package: ' + name)
        if 'include $(INCLUDE_DIR)/package.mk' not in text:
            raise ValueError('vendored Makefile is not a package recipe: ' + name)
    if missing:
        raise ValueError('vendored helpers are missing: ' + ', '.join(missing))
    return list(VENDORED_PACKAGES)


def remove_retired_feed_packages(source):
    """Drop retired proxy packages if a feed still carries them as symlinks."""
    names = feed_packages(source)
    root = Path(source) / 'package' / 'feeds'
    removed = []
    for name in RETIRED_FEED_PACKAGES:
        if name not in names:
            continue
        link = root / names[name] / name
        if not link.is_symlink():
            raise ValueError('unexpected non-symlink feed package: ' + str(link))
        link.unlink()
        removed.append(name)
    return removed


def pin_default_theme(source, theme=THEME, language=LANGUAGE):
    """Write the uci-defaults that open LuCI with Material theme and Chinese UI."""
    defaults = Path(source) / 'files' / 'etc' / 'uci-defaults' / '99-rax-theme'
    defaults.parent.mkdir(parents=True, exist_ok=True)
    defaults.write_text(
        '#!/bin/sh\n'
        '# Network, authentication and explicit MAC overrides remain user configuration.\n'
        "uci -q set luci.main.mediaurlbase='/luci-static/" + theme + "'\n"
        "uci -q set luci.themes.Material='/luci-static/" + theme + "'\n"
        "uci -q set luci.main.lang='" + language + "'\n"
        'uci -q commit luci\n'
        'exit 0\n'
    )
    defaults.chmod(0o755)


def pin_split_mode(source):
    """Write the uci-defaults that put PassWall in mainland-whitelist split mode.

    Plan A splits at the nftables/DNS layer with the chnlist and chnroute text
    lists: domestic destinations stay direct, everything else is proxied. It
    needs neither a geo database nor GeoView, so the gfw list stays off (that is
    the only switch that drags geosite.dat into the routing config).
    UDP stays unproxied on purpose: VLESS over WebSocket cannot carry UDP.
    """
    defaults = Path(source) / 'files' / 'etc' / 'uci-defaults' / '99-rax-passwall'
    defaults.parent.mkdir(parents=True, exist_ok=True)
    defaults.write_text(
        '#!/bin/sh\n'
        '# Plan A: mainland whitelist split, no geo database, no GeoView.\n'
        'CONF=/etc/config/passwall\n'
        'if [ ! -f "$CONF" ] && [ -f /usr/share/passwall/0_default_config ]; then\n'
        '    cp -f /usr/share/passwall/0_default_config "$CONF"\n'
        'fi\n'
        'if [ -f "$CONF" ]; then\n'
        "    uci -q set passwall.@global[0].chn_list='direct'\n"
        "    uci -q set passwall.@global[0].tcp_proxy_mode='proxy'\n"
        "    uci -q set passwall.@global[0].udp_proxy_mode='disable'\n"
        "    uci -q set passwall.@global[0].use_direct_list='1'\n"
        "    uci -q set passwall.@global[0].use_proxy_list='1'\n"
        "    uci -q set passwall.@global[0].use_block_list='1'\n"
        "    uci -q set passwall.@global[0].use_gfw_list='0'\n"
        "    uci -q set passwall.@global[0].filter_proxy_ipv6='1'\n"
        "    uci -q set passwall.@global[0].dns_redirect='1'\n"
        '    uci -q commit passwall\n'
        'fi\n'
        'exit 0\n'
    )
    defaults.chmod(0o755)


def prepare(source, cache):
    """Validate the feeds and helpers, drop the retired stack, pin theme, language, split mode.

    ``cache`` is accepted for interface compatibility with the previous
    OpenClash bundle, which downloaded hash-locked tarballs into it. Package
    sources are fetched by ``make download`` itself, so nothing is written here.
    """
    Path(cache).mkdir(parents=True, exist_ok=True)
    assert_locked_packages(source)
    vendored = assert_vendored_packages(source)
    removed = remove_retired_feed_packages(source)
    pin_default_theme(source)
    pin_split_mode(source)
    print('PassWall stack present in locked feeds plus bundled helpers ('
          + ', '.join(vendored) + ')'
          + (', retired: ' + ', '.join(removed) if removed else '')
          + '; default theme pinned to ' + THEME + ', language to ' + LANGUAGE
          + ', split mode to mainland whitelist (no geo data, no GeoView)')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('usage: prepare_apps.py SOURCE_DIRECTORY DOWNLOAD_CACHE')
    prepare(*sys.argv[1:])
