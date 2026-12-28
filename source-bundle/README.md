# RAX3000-QY official ImmortalWrt build with PassWall

Base: official ImmortalWrt 25.12.2 (4fc16f2985a358bd43bb522e43f05395fcbd6ed5), Linux 6.12.103.
This is a custom port, not an official prebuilt image. Supported hardware is the verified
CMCC RAX3000-QY QC.ZD.01 / IPQ5018 / DS35M1GA e5:21 / 256MiB RAM / 128MiB NAND layout.

Same board port as `rax-official-25.12.2-argon-openclash`: DS35M1GA NAND with QPIC 0x84
program load and 4-bit ECC, original QCA8337 dual CPU topology, explicit DSA conduits,
ART calibration offsets, BDFs and the smallbuffer ath11k port are unchanged. Only the
user-space proxy stack differs.

## Why this branch replaces the OpenClash one

Hardware measurements on the flashed OpenClash image:

- The firmware slot is 48MiB. After kernel and rootfs, the UBI `rootfs_data` volume held
  about 25 LEBs (≈3.1MiB). OpenClash writes configuration, rule caches and logs into
  `/etc/openclash`, that is, into that 3MiB. Filling it stalls the process on I/O.
- Mihomo ARM64 is 57,475,198 bytes unpacked, on top of a Ruby interpreter plus both the
  metacubexd and zashboard assets. On 256MiB of RAM, starting OpenClash exhausted memory
  and the whole system locked up hard enough to require a power cycle.

Neither limit is a configuration mistake, so this branch removes the stack instead of
tuning it.

## Included

- **PassWall 26.12.13** from the pinned luci feed (`7b326b8b`), default off until configured.
- **Xray core 26.11.9** from the pinned packages feed (`1c512933`), covering VLESS, VMess,
  Trojan and Shadowsocks. This is the point of the rebuild: the flashed 26.3.27 core refused the
  current finalmask/fragment options with `LengthMin can't be 0` and cannot do ECH.
- **ucode bumped to the 2026-04-24 Git HEAD** (base tree ships 2026-01-16). The pinned
  luci feed declares `ucode >= 2026.02.27` on `luci-base`, `luci-mod-status` and both
  themes, so the base tree's copy fails at package install. Only
  `package/utils/ucode/Makefile` is replaced and it differs from the base copy in the
  three version lines; ABI version stays 20230711. That HEAD merged three fixes the base
  tree still carries as patches (`100` older kernels, `120` ubus refcount, `121`
  externally owned channel), so only the two uloop patches it still ships (`110`,
  `111`) are kept: `build.sh` prunes every other `*.patch` in
  `package/utils/ucode/patches/` and then asserts exactly that pair remains (recorded
  in `official-source-changes.patch`).
- **Four helper packages bundled in the overlay**: `chinadns-ng` (2025.08.09), `dns2socks`
  (2.1), `ipt2socks` (1.1.4) and `tcping` (2020-07-04). PassWall hard-depends on all four, but
  the current packages feed no longer carries them (the board tree does not either), so
  `overlay/package/<name>/` ships the upstream Makefiles with their own source pins and
  SHA-256. `apply_port.py` installs them into `package/` beside the regular tree and
  `prepare_apps.py` fails the build if one is missing. Only `chinadns-ng` pulls a prebuilt
  release binary (that is how upstream packages it, hash-locked); the other three compile
  from source.
- **Split traffic in "mainland whitelist" mode, with no geo database and no GeoView.**
  `99-rax-passwall` pins `chn_list='direct'`, `tcp_proxy_mode='proxy'`,
  `udp_proxy_mode='disable'`, `use_gfw_list='0'`, `filter_proxy_ipv6='1'`. Splitting then
  works off the text lists `chnlist` (1.4MB) and `chnroute` (65KB) only — domestic names and
  IPs go direct, everything else is proxied. GeoView 0.2.9 is deselected: `util_xray.lua`
  reaches it only from the shunt-node branch, guarded by
  `if use_gfw_list ~= "1" or chn_list ~= "0" then return end`, which this mode never enters.
  Turning on GFW-mode shunt later means installing GeoView from PassWall's App Update page;
  it lands in `/overlay` (59MB free) and survives reboot. The remaining aarch64 defaults
  inherited from PassWall 26.12.x (SmartDNS, Haproxy, sing-box, `shadowsocks-rust`,
  `shadowsocksr-libev`, `simple-obfs`, `v2ray-plugin`, `xray-plugin`, hysteria, naiveproxy,
  `shadow-tls`) are explicitly deselected so the slot keeps slack.
- **No geo databases in the image.** `v2ray-geodata` (`geoip.dat` 22.7MB + `dlc.dat` 2.3MB)
  is deselected on purpose: PassWall can fetch it from its own UI when needed. The mainland
  whitelist needs neither file — `chnlist`/`chnroute` are plain text. Only if you switch to
  geo-tagged rules (shunt node defaults such as `geosite:cn`, `geoip:cn`) do you have to
  download first, otherwise Xray refuses to start.
- **luci-theme-material** as the only theme, media under `/luci-static/material`;
  Argon and `luci-theme-openwrt` are retired.
- **Simplified Chinese UI by default**: `luci-i18n-base-zh-cn` and
  `luci-i18n-passwall-zh-cn` are installed and `99-rax-theme` writes `luci.main.lang='zh-cn'`.
  `CONFIG_LUCI_LANG_zh_Hans` is deliberately left unset, because it would default-select
  every `luci-i18n-*-zh-cn` package and drag in their parent apps.
- `zram-swap` (pulls `kmod-zram`) so idle pages are compressed instead of swapped to flash.
- `dnsmasq-full` with nftset, `kmod-tun`, `kmod-inet-diag`, `kmod-nft-tproxy`,
  `kmod-nft-nat`, `kmod-nft-socket`, `bash`, `curl`, `ca-bundle`, `ip-full`, `unzip`.
- `kmod-ath11k-smallbuffers` (never plain `kmod-ath11k`), `ath11k-firmware-ipq5018-qcn6122`,
  `ipq-wifi-cmcc_rax3000q` from the device definition.
- **Board identity reads `CMCC RAX3000QY`**: the DTS `model` carries the QY suffix, so
  LuCI → 状态 → 概览 shows the right variant. Everything used for matching stays as it was:
  `DEVICE_MODEL` is still `RAX3000Q` (the image stem and the sysupgrade `supported_devices`
  entry derive from vendor+model), the `compatible` string is still `cmcc,rax3000q`, and
  `qcom,ath11k-calibration-variant = "CMCC-RAX3000Q"` still points at the matching
  `board-2.bin`. Renaming those would break in-place upgrades or drop both radios'
  calibration data.
- Action artifacts are named `RAX3000QY-PassWall-<YYYYMMDD-HH>`, stamped with the
  Asia/Shanghai hour in which the build finished, instead of a run counter.
- Stable native NVMEM MACs from read-only TZPARAM 0x5d3830, unchanged from the validated
  OpenClash branch: WAN eth0 base+0, LAN eth1 base+1, 2.4GHz base+2, 5GHz base+3.
- PassWall keeps its runtime state in `/tmp`, so normal proxying does not write to the
  small overlay. Enabling large rule downloads still costs flash; keep them small.

`apps.lock.json` stays empty: the bundle itself downloads no hash-locked upstream archive.
PassWall, Xray, `v2ray-geodata` and `microsocks` resolve from the four feed revisions recorded
in `feeds.conf.lock`; the four bundled helper recipes carry their own version and SHA-256 pins
(`chinadns-ng` is a hash-checked release binary). The feed pin check in `build.sh` and the
payload check in `apply_port.py` remain the source of truth.

## Build / acceptance

`bash build.sh /empty/source /empty/output` on Linux with OpenWrt build dependencies.
Inputs and feeds are locked, not resolved from latest at build time. Full build logs are retained
and compressed to `build.log.xz` after the run so artifacts stay small.
Manual Actions only; no Release publication, deployment or router connection.

`scripts/prepare_apps.py` asserts that the locked feeds really provide `luci-app-passwall`,
`xray-core`, `v2ray-geodata` and `microsocks`, and that the four bundled helper recipes landed
in `package/`; then it removes retired feed symlinks if present, pins
`luci.main.mediaurlbase` to the Material theme plus `luci.main.lang` to `zh-cn`, and writes
`99-rax-passwall` so a fresh flash starts in mainland-whitelist split mode.
`scripts/verify_metadata.py` then refuses a
config or package catalog that still selects OpenClash, Mihomo, Argon, Ruby, GeoIP, GeoView or
sing-box, requires exactly one feed-sourced `luci-app-passwall` depending on `xray-core`, and
requires each bundled helper to come from `package/<name>/` instead of a feed.

Actual factory UBI and sysupgrade contents must pass `scripts/verify_images.py`.
Budget: 48MiB / 128KiB = 384 physical blocks; 4 UBI internal + 20 bad reserve;
actual kernel/rootfs allocations must leave >=25 LEBs (>=3MiB raw data volume).
Removing Mihomo and OpenClash returns a large part of the slot, so the data volume here is
comfortably larger than the OpenClash branch; the 25-LEB floor is unchanged as a safety net.
Do not consider a build successful unless `BUILD-STATUS.txt` says `OFFLINE VERIFIED`.

## First boot on hardware

`initramfs-uImage.itb` is a RAM test image and does not persist after reboot. Flash the
sysupgrade image only onto an existing compatible ImmortalWrt NAND installation.

Because the proxy stack is the thing being changed, verify in this order after flashing:

1. `free -m` and `df -h /overlay` with PassWall installed but disabled — record the baseline.
2. Enable PassWall with no subscription, then check that RSS stays well under the
   baseline headroom.
3. Import one node and confirm `dmesg` shows no OOM kill before adding rule sets.

## Upgrade boundary

This project NEVER flashes. Factory UBI is not an OEM web-upgrade image. Sysupgrade is for
the existing compatible ImmortalWrt NAND installation; the board handler targets the
currently mapped rootfs slot without changing BOOTCONFIG, ART, TZPARAM or the alternate
48MiB slot.

Configuration-preserving upgrade keeps the current WAN 192.168.0.253 and management rules;
reset defaults are the standard LAN 192.168.1.1, WAN DHCP with default firewall
restrictions. Do not assume WAN management is allowed after a factory reset.

No proxy subscription, node, account or password is supplied. Import your own configuration.
New firmware still requires real hardware RAM boot, network/Wi-Fi and persistence testing;
offline image verification does not prove bootability, stable runtime MACs or proxy throughput.

## Source / attribution

Official base and feeds remain intact except the reviewed overlay. Board DTS, smallbuffers
patch and BDF files originate from ByteArray0/immortalwrt-device-expand
25b90764ae9bf7cf43cb57229b98bf2211795b84; original DTS GPL-2.0-or-later OR MIT.
Dosilicon NAND driver Copyright 2020 Rockchip Electronics Co., Ltd, GPL-2.0;
QPIC cache-operation selection adapted from mark304188/openwrt-rax3000q.
PassWall: https://github.com/Openwrt-Passwall/openwrt-passwall (GPL-3.0), built from the
pinned ImmortalWrt luci and packages feeds rather than a moving branch.

Reproducible source inputs and SHA256 are in `source.lock.json`, `apps.lock.json` and
`feeds.conf.lock`; matching binary packages, full config and source overlay ship with
accepted artifacts.
