#!/usr/bin/env python3
"""
Build a custom EDID firmware overlay that re-encodes the panel's HDR +
colorimetry data into a CTA-861 Extension Block, alongside the panel's
existing DisplayID v2.0 blocks.

Why this is needed
------------------
The Samsung ATNA60HU06-0 OLED that ships in the Razer Blade 16 (2026)
declares its HDR/colorimetry capabilities in a DisplayID v2.0 Extension
Block. The Linux DRM HDR parser currently only reads the older CTA-861
HDR Static Metadata Block, so the kernel reports the panel as non-HDR
and KWin gates BOTH native software brightness and HDR mode on that
mistaken capability. Re-encoding the same data in CTA-861 format
unlocks both.

Usage
-----
    python3 build-oled-hdr-edid.py            # writes /tmp/oled-hdr.bin
    python3 build-oled-hdr-edid.py /tmp/x.bin # custom output path

By default the script reads `/sys/class/drm/card0-eDP-1/edid` (the eDP
connector your laptop panel is on, on most installs). If your panel is
on a different connector, edit `EDID_PATH_IN` below or pass it as the
second argument:

    python3 build-oled-hdr-edid.py /tmp/x.bin /sys/class/drm/card1-eDP-2/edid

The script is **idempotent**: it strips any pre-existing CTA-861
extension blocks before adding ours, so you can re-run it after the
firmware override is already live (and the kernel-exposed EDID is your
previous output) without stacking blocks.
"""

import math
import sys

EDID_PATH_OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/oled-hdr.bin"
EDID_PATH_IN  = sys.argv[2] if len(sys.argv) > 2 else "/sys/class/drm/card0-eDP-1/edid"

with open(EDID_PATH_IN, "rb") as f:
    edid_in = bytearray(f.read())

if len(edid_in) < 128:
    sys.exit(f"error: EDID at {EDID_PATH_IN} is only {len(edid_in)} bytes — connector probably has no display attached")

print(f"input:  {len(edid_in)} bytes ({len(edid_in)//128} blocks), ext_count={edid_in[126]}")

# Strip any existing CTA-861 extension blocks (tag 0x02). This makes the
# script idempotent — re-running it with our override already live (and
# the kernel-exposed EDID is our previous output) won't keep stacking
# blocks.
n_ext = edid_in[126]
edid = bytearray(edid_in[:128])  # keep base
kept = 0
for i in range(n_ext):
    off = 128 + i * 128
    block = edid_in[off:off+128]
    if len(block) < 128:
        break
    if block[0] == 0x02:  # CTA-861 — drop it; we will write our own
        continue
    edid += block
    kept += 1
print(f"        ({kept} non-CTA extensions kept; any existing CTA-861 stripped)")

# Build a 128-byte CTA-861 extension block with both a Colorimetry Data
# Block and an HDR Static Metadata Data Block.
cta = bytearray(128)
cta[0] = 0x02   # tag = CTA-861 extension
cta[1] = 0x03   # revision 3
cta[2] = 0x10   # DTD offset = 16; data blocks fill bytes 4..15, no DTDs follow
cta[3] = 0x00   # bits 3..0 = number of DTDs (0); bits 7..4 = feature flags (none)

# Data Block 1 — Colorimetry Data Block (CTA-861.3 §7.5.5)
#   KWin in particular gates HDR-capability on the panel advertising
#   BT.2020 / DCI-P3 colorimetry in CTA-861, in addition to the HDR
#   Static Metadata Block. Our panel supports both (per its DisplayID
#   block), so declare them in CTA-861 form.
#   Tag header byte: tag=7 (Use Extended Tag) << 5 | length=3  → 0xE3
cta[4] = (0x07 << 5) | 0x03            # 0xE3
cta[5] = 0x05                          # extended tag = Colorimetry Data Block
cta[6] = 0xE0                          # bit 7=BT.2020 RGB, bit 6=BT.2020 YCC, bit 5=BT.2020 cYCC
cta[7] = 0x80                          # bit 7=DCI-P3 RGB D65 (a.k.a. ST2113 RGB)

# Data Block 2 — HDR Static Metadata Data Block (CTA-861.3 §7.5.13)
#   Tag header byte: tag=7 (Use Extended Tag) << 5 | length=6  → 0xE6
#   Length = 1 (extended tag) + 1 (EOTFs) + 1 (Type) + 3 (luminance)
cta[8]  = (0x07 << 5) | 0x06           # 0xE6
cta[9]  = 0x06                         # extended tag = HDR Static Metadata
cta[10] = 0x07                         # supported EOTFs: SDR (bit 0) | HDR (bit 1) | SMPTE ST 2084 / PQ (bit 2)
cta[11] = 0x01                         # supported static metadata descriptor type 1

# Luminance encoding per CTA-861.3 §7.5.13:
#   max luminance (cd/m²) = 50 * 2^(value/32)  →  value = round(32 * log2(L/50))
def lmax_code(nits):
    return min(255, max(0, round(32 * math.log2(nits/50))))

cta[12] = lmax_code(1100)   # 0x8F  → ~1107 cd/m² (panel HDR peak per Razer spec / DisplayID)
cta[13] = lmax_code(500)    # 0x6A  → ~497  cd/m² (frame-average / SDR full coverage)
cta[14] = 0x10              # min luminance code; ~0.04 cd/m², OLED can do effectively zero

# Bytes 15..126 are zero padding (no DTDs declared).
# Byte 127 = checksum so that sum of the full 128-byte block mod 256 == 0.
cta[127] = (256 - (sum(cta[:127]) & 0xFF)) & 0xFF

# Patch base EDID: set extension count to (kept + 1) and recompute checksum.
edid[126] = kept + 1
edid[127] = (256 - (sum(edid[:127]) & 0xFF)) & 0xFF

new = bytes(edid) + bytes(cta)

# Sanity checks
assert (sum(new[:128])  & 0xFF) == 0, "base EDID checksum bad"
assert (sum(new[-128:]) & 0xFF) == 0, "CTA-861 block checksum bad"

with open(EDID_PATH_OUT, "wb") as f:
    f.write(new)

print(f"output: {len(new)} bytes ({len(new)//128} blocks), ext_count={new[126]}")
print(f"        max content lum:   0x{cta[12]:02X}  (~{round(50 * (2 ** (cta[12]/32)))} cd/m²)")
print(f"        max frame-avg lum: 0x{cta[13]:02X}  (~{round(50 * (2 ** (cta[13]/32)))} cd/m²)")
print(f"        wrote {EDID_PATH_OUT}")
print()
print(f"verify with: edid-decode {EDID_PATH_OUT}")
