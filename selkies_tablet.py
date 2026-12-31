#!/usr/bin/env python3
"""Selkies + XFCE desktop for a GitHub Codespace.

Tablet-friendly version. Run in the Codespaces terminal: python3 selkies_tablet.py
Then open port 6901 from the VS Code/Codespaces Ports tab.
"""

import os
import platform
import secrets
import socket
import subprocess
import time
from pathlib import Path

VERSION = "2.3.1"
PORT = 6901
LOGIN_USER = "user"
PASSWORD = os.environ.get("SELKIES_PASSWORD") or secrets.token_urlsafe(16)
HOME = Path.home()
LOG_DIR = Path("/tmp/selkies-codespaces")
LOG_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
SELKIES_LOG = LOG_DIR / "selkies.log"


def run(command, *, check=True):
    result = subprocess.run(command, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT)
    if check and result.returncode:
        print(result.stdout[-6000:])
        raise RuntimeError(
            f"Command failed (exit {result.returncode}): {' '.join(command)}"
        )
    return result


def require_supported_environment():
    if platform.system() != "Linux":
        raise RuntimeError("Run this inside a Linux GitHub Codespace.")
    if platform.machine() not in ("x86_64", "amd64"):
        raise RuntimeError("The pinned Selkies .deb is amd64-only; detected "
                           f"{platform.machine()}.")
    if not Path("/etc/debian_version").exists():
        raise RuntimeError("This script expects an Ubuntu/Debian-based Codespace.")
    if os.geteuid() == 0:
        raise RuntimeError("Run as the normal Codespaces user, not with sudo.")
    if run(["sudo", "-n", "true"], check=False).returncode:
        raise RuntimeError("Passwordless sudo is required for package installation.")


def write_file(path: Path, content: str, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    path.chmod(mode)


def install_packages():
    print("[1/3] Installing XFCE and desktop utilities...")
    run(["sudo", "apt-get", "update"])
    run([
        "sudo", "apt-get", "install", "-y", "--no-install-recommends",
        "xfce4", "xfce4-terminal", "xfconf", "dbus-x11", "thunar",
        "yaru-theme-gtk", "yaru-theme-icon", "fonts-ubuntu", "plank",
        "ubuntu-wallpapers-jammy", "curl", "ca-certificates",
    ])

    print("[2/3] Installing Chrome and Selkies...")
    deb_dir = Path("/tmp/selkies-codespaces-debs")
    deb_dir.mkdir(exist_ok=True)
    chrome_deb = deb_dir / "google-chrome-stable_current_amd64.deb"
    selkies_deb = deb_dir / f"selkies-{VERSION}-amd64.deb"
    run([
        "curl", "-fL", "--retry", "3",
        "https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb",
        "-o", str(chrome_deb),
    ])
    run([
        "curl", "-fL", "--retry", "3",
        f"https://github.com/selkies-project/selkies/releases/download/{VERSION}/selkies-{VERSION}-amd64.deb",
        "-o", str(selkies_deb),
    ])
    run(["sudo", "apt-get", "install", "-y", str(chrome_deb), str(selkies_deb)])

    desktop_file = Path("/usr/share/applications/google-chrome.desktop")
    if desktop_file.exists():
        contents = desktop_file.read_text()
        contents = contents.replace(
            "Exec=/usr/bin/google-chrome-stable",
            "Exec=/usr/bin/google-chrome-stable --no-sandbox --test-type",
        )
        # This system file is root-owned; edit it using sudo if needed.
        temp_file = Path("/tmp/google-chrome-codespaces.desktop")
        temp_file.write_text(contents)
        run(["sudo", "cp", str(temp_file), str(desktop_file)])


def configure_desktop():
    print("[3/3] Configuring XFCE...")
    write_file(
        HOME / ".config/plank/dock1/settings",
        "[PlankDockPreferences]\nPosition=0\nAlignment=3\n"
        "Theme=Transparent\nIconSize=56\nHideMode=0\n",
    )
    for name, app in (("chrome", "google-chrome"),
                      ("terminal", "xfce4-terminal"), ("files", "thunar")):
        write_file(
            HOME / f".config/plank/dock1/launchers/{name}.dockitem",
            "[PlankDockItemPreferences]\n"
            f"Launcher=file:///usr/share/applications/{app}.desktop\n",
        )

    startup_script = '''#!/bin/sh
sleep 5
set_str() { xfconf-query -c "$1" -p "$2" -n -t string -s "$3" 2>/dev/null || true; }
set_str xsettings /Net/ThemeName Yaru-dark
set_str xsettings /Net/IconThemeName Yaru
set_str xsettings /Gtk/FontName "Ubuntu 11"
set_str xfwm4 /general/theme Yaru-dark
set_str xsettings /Gtk/FontName "Ubuntu 12"
set_int() { xfconf-query -c "$1" -p "$2" -n -t int -s "$3" 2>/dev/null || true; }
set_int xsettings /Xft/DPI 120
set_int xsettings /Gtk/CursorThemeSize 36
set_int xfce4-panel /panels/panel-1/size 40
for p in $(xfconf-query -c xfce4-desktop -l 2>/dev/null | grep last-image); do
    xfconf-query -c xfce4-desktop -p "$p" -s /usr/share/backgrounds/Jammy-Jellyfish_WP_4096x2304_Grey.png 2>/dev/null || true
done
plank &
'''
    write_file(HOME / ".local/bin/jammy-look.sh", startup_script, 0o755)
    write_file(
        HOME / ".config/autostart/jammy-look.desktop",
        "[Desktop Entry]\nType=Application\nName=Jammy look\n"
        f"Exec={HOME}/.local/bin/jammy-look.sh\n",
    )


def main():
    require_supported_environment()
    install_packages()
    configure_desktop()

    runtime_dir = Path("/tmp/runtime-selkies")
    runtime_dir.mkdir(mode=0o700, exist_ok=True)
    runtime_dir.chmod(0o700)
    env = dict(os.environ)
    env.update({
        "USER": os.environ.get("USER", "codespace"),
        "XDG_RUNTIME_DIR": str(runtime_dir),
        "SELKIES_QUARANTINE_XDG": "off",
        "SELKIES_BASIC_AUTH_PASSWORD": PASSWORD,
    })

    print("Starting Selkies...")
    log_handle = SELKIES_LOG.open("w")
    selkies = subprocess.Popen(
        ["selkies", "session", "--session=xfce", "--public", f"--port={PORT}",
         "--enable-https=false", f"--basic-auth-user={LOGIN_USER}",
         # Fixed 16:10 screen, larger interface and a lighter stream for tablets.
         "--manual-width=1280", "--manual-height=800",
         "--scaling-dpi=120", "--framerate=30"],
        env=env, stdout=log_handle, stderr=subprocess.STDOUT,
    )
    try:
        for _ in range(90):
            if selkies.poll() is not None:
                break
            try:
                socket.create_connection(("127.0.0.1", PORT), timeout=1).close()
                break
            except OSError:
                time.sleep(1)

        if selkies.poll() is not None:
            print(SELKIES_LOG.read_text(errors="replace")[-6000:])
            raise RuntimeError("Selkies exited during startup.")
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=2).close()
        except OSError as exc:
            print(SELKIES_LOG.read_text(errors="replace")[-6000:])
            raise RuntimeError(f"Selkies did not open port {PORT}.") from exc

        print("\nDesktop server is running.")
        print(f"Port:     {PORT}\nUsername: {LOGIN_USER}\nPassword: {PASSWORD}")
        print(
            "\nOpen the Ports tab in VS Code, locate port 6901, and choose "
            "Open in Browser. Keep the forwarded port Private. Codespaces "
            "provides HTTPS forwarding; this script does not create a public "
            "Cloudflare tunnel. Leave this process running while using it.\n"
        )
        while selkies.poll() is None:
            time.sleep(5)
        print(SELKIES_LOG.read_text(errors="replace")[-3000:])
        raise RuntimeError("Selkies stopped.")
    except KeyboardInterrupt:
        print("\nStopping Selkies...")
    finally:
        if selkies.poll() is None:
            selkies.terminate()
            try:
                selkies.wait(timeout=10)
            except subprocess.TimeoutExpired:
                selkies.kill()
        log_handle.close()


if __name__ == "__main__":
    main()
