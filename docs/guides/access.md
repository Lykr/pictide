# LAN Access and Home Screen App

[简体中文](../zh-CN/guides/access.md)

[User documentation](../README.md)

Use the same Pictide library on your phone, tablet, or another computer to keep browsing and roaming.

## LAN access

1. Connect your computer and phone to the same trusted LAN.
2. On the Pictide computer, open its localhost page and enable **Settings → General → LAN access**. The change applies immediately for this session.
3. Scan the displayed QR code on your phone, or copy the LAN address. If several addresses are available, choose the address for the network your phone uses.

The local page stays connected while you switch access. Disabling access rejects LAN requests and disconnects existing remote streams. For LAN access from startup, use your platform's launch option under [Windows](setup/windows.md#lan-access), [Linux](setup/linux.md#lan-access), or [macOS](setup/macos.md#lan-access).

For Docker, follow [Docker deployment](setup/docker.md#use-a-phone-on-the-lan). The host's published address and port determine phone access.

Keep Pictide running on the computer. If its IP changes, use the new address. You do not need to expose ComfyUI's port.

All devices share images, settings, and preferences, and can generate and delete images. Open access only to a trusted LAN; router port forwarding is unnecessary.

## iPhone Home Screen app

Open the LAN address in Safari, then choose Share → Add to Home Screen → Add. Leave “Open as Web App” enabled if shown. The Home Screen icon opens Pictide in its own window.

In the standalone Home Screen app, Pictide uses a full-bleed Liquid Glass shell: topbars and page titles are hidden to maximize viewport area, and non-Roam bottom navigation hides while scrolling down. In Roam and the enlarged viewer, controls auto-hide and toggle when you tap the image (no separate immersive button). Roam also enables vertical swipe (up for Like, down for Dislike) alongside horizontal navigation, and Generate switches between creation and results with top tabs.

The app still needs a connection to the computer running Pictide. If the computer's IP changes, add it again using the new address.

After an interface update, fully close Pictide in the iOS app switcher and reopen it from the Home Screen. Regular updates do not require reinstallation. To update an installation-time icon or window mode, remove the old shortcut and add it again.
