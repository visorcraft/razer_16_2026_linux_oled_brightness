# ICC fallback — software dimming for OLED via dynamic ICC profiles

**Use this only if the EDID overlay (parent directory) didn't unlock HDR
on your system.** The EDID overlay is a much cleaner fix that gets you
both native KWin brightness AND HDR. This fallback only gets you software
dimming, capped at SDR brightness.

## When this is useful

- Your distro / kernel / KDE version doesn't recognize HDR even with the
  CTA-861 HDR Static Metadata in EDID (e.g. older Plasma versions, or
  some compositor that gates HDR on additional conditions).
- You don't want to or can't modify the kernel cmdline / initramfs.
- You're on a non-KDE compositor (the daemon won't work as-is on
  GNOME/sway, but the architecture — DBus signal → ICC profile via
  compositor-specific tool — could be adapted).

## How it works

KDE PowerDevil emits `brightnessChanged` on its DBus interface whenever
brightness changes (Fn keys, slider, system tray). This daemon listens
for that signal and applies a pre-generated dimming ICC color profile
to the panel via `kscreen-doctor output.eDP-1.iccprofile."<path>"`. KWin's
color management pipeline applies the profile and the screen visibly dims.

The brightness keys / slider continue to write to
`/sys/class/backlight/intel_backlight` (which is a no-op on this OLED,
harmless), but the DBus signal they emit on the way is what we hook.

Caveats vs. the real (EDID-overlay) fix:

- Capped at SDR brightness (no access to the panel's HDR peak).
- Daemon adds ~5 ms latency to brightness changes.
- `100% brightness` requires special-casing to clear the ICC entirely,
  because going through KWin's color pipeline at all costs a few % of
  peak brightness vs. raw sRGB output.
- KDE-specific (assumes `org.kde.Solid.PowerManagement` is up).

## Install

### 1. Build the ICC profile generator

This depends on `liblcms2`. Install your distro's `lcms2` /
`liblcms2-dev` package, then:

```sh
git clone https://github.com/mihirwagle/icc-brightness-kde /tmp/icc-brightness-kde
cd /tmp/icc-brightness-kde
make
install -m 0755 icc-brightness-gen ~/.local/bin/icc-brightness-gen
```

Do **not** run `sudo make install` — that ships an autostart that depends
on colord seeing the display, which doesn't reliably work on Plasma 6
Wayland.

### 2. Pre-generate ICC profiles

```sh
mkdir -p ~/.cache/icc-brightness
for pct in 1 2 3 4 5 10 15 20 25 30 35 40 45 50 55 60 65 70 75 80 85 90 95 100; do
    ~/.local/bin/icc-brightness-gen ~/.cache/icc-brightness/${pct}.icc $pct 100
done
```

### 3. Install the daemon and unit

```sh
install -m 0755 icc-brightness-daemon ~/.local/bin/icc-brightness-daemon
mkdir -p ~/.config/systemd/user
install -m 0644 icc-brightness-daemon.service ~/.config/systemd/user/icc-brightness-daemon.service

systemctl --user daemon-reload
systemctl --user enable --now icc-brightness-daemon.service
```

### 4. Test

Press Fn+F8 / Fn+F9. The screen should dim/brighten in 5% steps (or 1%
steps below 5%). `systemctl --user status icc-brightness-daemon` should
show "active (running)" with no errors.

## Adjust output connector

If your panel isn't on `eDP-1`, edit the `OUTPUT="eDP-1"` line in
`icc-brightness-daemon`. Find your connector name with:

```sh
kscreen-doctor --outputs | grep -i 'panel\|eDP'
```

## Uninstall

```sh
systemctl --user disable --now icc-brightness-daemon.service
rm ~/.config/systemd/user/icc-brightness-daemon.service
rm ~/.local/bin/icc-brightness-daemon
rm ~/.local/bin/icc-brightness-gen
rm -r ~/.cache/icc-brightness
systemctl --user daemon-reload
```
