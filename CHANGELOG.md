# Changelog

All notable changes to Awaken are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [0.1.1] - 2026-11-30

### Security

- Awaken's mDNS socket only receives mDNS multicast traffic, no longer packets sent straight to its port from any network the Steam Deck is on, such as Tailscale.

## [0.1.0] - 2026-11-30

First public release.

### Added

- Wake a PC from the Quick Access Menu with Wake-on-LAN. Nothing is installed on the PC.
- Status for each PC (Online, Offline, Waking up, Away from home), found by the PC's device name over mDNS so it works with Windows' firewall on and keeps working when the PC's IP address changes.
- **Add PC** searches the home network and lists the devices it finds, with likely PCs first. Details can still be entered by hand, and **Find details** fills in the MAC address.
- **Stop waiting** and a countdown while Awaken waits for a PC to start, plus a notification when it's on or didn't start.
- **Away from home:** wake a PC from anywhere through an always-on Tailscale device at home, such as a router. Awaken turns Tailscale on by itself when needed, and warns when the device at home is offline.
- A **Tailscale on this Steam Deck** toggle in the panel.
- Awaken says so when a VPN or Tailscale exit node stops the Steam Deck from reaching the home network, and wakes the PC through Tailscale meanwhile.
- Step-by-step guides: installing, PC setup with links for each motherboard and PC brand, waking from anywhere, and troubleshooting.

[0.1.1]: https://github.com/twicestruck/decky-awaken/releases/tag/v0.1.1
[0.1.0]: https://github.com/twicestruck/decky-awaken/releases/tag/v0.1.0
