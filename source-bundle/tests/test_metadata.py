from pathlib import Path
import os
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / 'scripts'))
from verify_metadata import (parse_packageinfo, validate_config,  # noqa: E402
                             validate_passwall_catalog, validate_vendored_catalog)
from prepare_apps import (assert_vendored_packages, pin_default_theme,  # noqa: E402
                          pin_split_mode, remove_retired_feed_packages,
                          assert_locked_packages)

GOOD = '''Source-Makefile: package/feeds/luci/luci-app-passwall/Makefile
Package: luci-app-passwall
Version: 26.12.13-r1
Depends: libc +chinadns-ng +dns2socks +ipt2socks +microsocks +tcping +PACKAGE_luci-app-passwall_INCLUDE_Xray:xray-core
@@
Package: luci-i18n-passwall-zh-cn
Version: git-26.12.13
Depends: luci-app-passwall
@@
'''

WITH_OPENCLASH = GOOD + '''Source-Makefile: package/rax-local/luci-app-openclash/Makefile
Package: luci-app-openclash
Version: 0.48.002
Depends: libc ruby
@@
'''

NO_XRAY = GOOD.replace(':xray-core', ':v2ray-core')

LOCAL_PASSWALL = GOOD.replace('package/feeds/luci/luci-app-passwall/Makefile',
                              'package/rax-local/luci-app-passwall/Makefile')

VENDORED = '''Source-Makefile: package/chinadns-ng/Makefile
Package: chinadns-ng
Version: 2025.08.09-r1
Depends: libc
@@
Source-Makefile: package/dns2socks/Makefile
Package: dns2socks
Version: 2.1-r1
Depends: libc +libpthread
@@
Source-Makefile: package/ipt2socks/Makefile
Package: ipt2socks
Version: 1.1.4-r1
Depends: libc
@@
Source-Makefile: package/tcping/Makefile
Package: tcping
Version: 2020-07-04-r1
Depends: libc
@@
'''

SEED = '\n'.join([
    'CONFIG_PACKAGE_luci-app-passwall=y',
    'CONFIG_PACKAGE_luci-app-passwall_INCLUDE_Xray=y',
    'CONFIG_PACKAGE_luci-theme-material=y',
    'CONFIG_PACKAGE_luci-i18n-base-zh-cn=y',
    'CONFIG_PACKAGE_dnsmasq-full=y',
    'CONFIG_PACKAGE_zram-swap=y',
])


class MetadataTests(unittest.TestCase):
    def test_passwall_catalog_is_accepted(self):
        validate_passwall_catalog(GOOD)

    def test_config_seed_is_accepted(self):
        validate_config(SEED)

    def test_retired_package_in_catalog_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_passwall_catalog(WITH_OPENCLASH)

    def test_passwall_without_xray_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_passwall_catalog(NO_XRAY)

    def test_passwall_from_local_overlay_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_passwall_catalog(LOCAL_PASSWALL)

    def test_missing_passwall_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_passwall_catalog('')

    def test_retired_package_in_seed_is_rejected(self):
        for line in ('CONFIG_PACKAGE_luci-app-openclash=y',
                     'CONFIG_PACKAGE_rax-mihomo=y',
                     'CONFIG_PACKAGE_luci-theme-argon=y',
                     'CONFIG_PACKAGE_ruby=y',
                     'CONFIG_PACKAGE_luci-app-passwall_INCLUDE_V2ray_Geodata=y',
                     'CONFIG_PACKAGE_luci-app-passwall_INCLUDE_SingBox=y',
                     'CONFIG_PACKAGE_luci-app-passwall_INCLUDE_V2ray_Geoview=y'):
            with self.assertRaises(ValueError):
                validate_config(SEED + '\n' + line)

    def test_incomplete_seed_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_config(SEED.replace('CONFIG_PACKAGE_dnsmasq-full=y', ''))

    def test_parse_packageinfo_reads_source_and_depends(self):
        entries = {e['name']: e for e in parse_packageinfo(GOOD)}
        self.assertIn('feeds/luci/', entries['luci-app-passwall']['source'])
        self.assertIn('xray-core', entries['luci-app-passwall']['depends'])

    def test_theme_defaults_set_material_media_url_and_chinese(self):
        with tempfile.TemporaryDirectory() as tmp:
            pin_default_theme(Path(tmp))
            text = (Path(tmp) / 'files/etc/uci-defaults/99-rax-theme').read_text()
            self.assertIn("mediaurlbase='/luci-static/material'", text)
            self.assertIn("luci.themes.Material='/luci-static/material'", text)
            self.assertIn("luci.main.lang='zh-cn'", text)
            self.assertIn('commit luci', text)

    def test_split_mode_defaults_pin_mainland_whitelist(self):
        with tempfile.TemporaryDirectory() as tmp:
            pin_split_mode(Path(tmp))
            script = Path(tmp) / 'files/etc/uci-defaults/99-rax-passwall'
            text = script.read_text()
            # chn_list=direct is the mainland whitelist; gfw list off keeps
            # geosite.dat out of the routing config; UDP stays direct because
            # VLESS over WebSocket cannot relay UDP.
            self.assertIn("chn_list='direct'", text)
            self.assertIn("tcp_proxy_mode='proxy'", text)
            self.assertIn("udp_proxy_mode='disable'", text)
            self.assertIn("use_gfw_list='0'", text)
            self.assertIn('commit passwall', text)
            # Must survive a first boot without /etc/config/passwall.
            self.assertIn('/usr/share/passwall/0_default_config', text)
            self.assertTrue(text.startswith('#!/bin/sh\n'))
            # Windows only maps chmod onto the read-only bit, so the mode check is
            # meaningless there; the shebang above is what uci-defaults keys on.
            if os.name != 'nt':
                self.assertTrue(script.stat().st_mode & 0o111)

    def test_vendored_helpers_from_overlay_are_accepted(self):
        validate_vendored_catalog(VENDORED)

    def test_vendored_helper_from_feed_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_vendored_catalog(
                VENDORED.replace('Source-Makefile: package/ipt2socks/Makefile',
                                 'Source-Makefile: package/feeds/packages/ipt2socks/Makefile'))

    def test_missing_vendored_helper_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_vendored_catalog(VENDORED.replace('Package: tcping', 'Package: tcpingX'))

    def test_vendored_makefiles_reach_the_source_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('chinadns-ng', 'dns2socks', 'ipt2socks', 'tcping'):
                target = Path(tmp) / 'package' / name
                target.mkdir(parents=True)
                (target / 'Makefile').write_text(
                    'PKG_NAME:=' + name + '\ninclude $(INCLUDE_DIR)/package.mk\n')
            self.assertEqual(sorted(assert_vendored_packages(tmp)),
                             ['chinadns-ng', 'dns2socks', 'ipt2socks', 'tcping'])
            (Path(tmp) / 'package' / 'tcping' / 'Makefile').unlink()
            with self.assertRaises(ValueError):
                assert_vendored_packages(tmp)

    def test_missing_feed_packages_are_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'package/feeds/luci/luci-app-passwall').mkdir(parents=True)
            with self.assertRaises(ValueError) as ctx:
                assert_locked_packages(tmp)
            self.assertIn('xray-core', str(ctx.exception))

    def test_cleanup_refuses_real_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'package/feeds/luci/luci-app-openclash'
            p.mkdir(parents=True)
            (p / 'keep').write_text('keep')
            with self.assertRaises(ValueError):
                remove_retired_feed_packages(tmp)
            self.assertTrue((p / 'keep').is_file())

    @unittest.skipIf(os.name == 'nt', 'real POSIX feed symlinks are verified on Linux CI')
    def test_cleanup_removes_retired_feed_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)
            target = source / 'feed-source'
            target.mkdir()
            for name in ('luci-app-openclash', 'luci-theme-argon', 'luci-app-argon-config'):
                link = source / 'package/feeds/luci' / name
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(target, target_is_directory=True)
            removed = remove_retired_feed_packages(source)
            self.assertEqual(sorted(removed),
                             ['luci-app-argon-config', 'luci-app-openclash', 'luci-theme-argon'])
            self.assertFalse(list((source / 'package/feeds/luci').iterdir()))
            self.assertTrue(target.is_dir())


if __name__ == '__main__':
    unittest.main()
