# Awaken: Wake-on-LAN for Steam Deck

[![CI](https://github.com/twicestruck/decky-awaken/actions/workflows/ci.yml/badge.svg)](https://github.com/twicestruck/decky-awaken/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/twicestruck/decky-awaken)](https://github.com/twicestruck/decky-awaken/releases/latest)
[![License: BSD-3-Clause](https://img.shields.io/github/license/twicestruck/decky-awaken)](LICENSE)

**Turn on your gaming PC from your Steam Deck.** Awaken is a [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) plugin that wakes your PC with Wake-on-LAN (WoL), shows whether it's on, and can wake it from anywhere with Tailscale. Wake it from the couch, then stream with Steam Remote Play or Moonlight. Nothing to install on the PC.

![The Steam Deck wakes the PC through the router, then checks whether it's on](docs/images/how-it-works.svg)

## Features

- **One-button wake** from the Quick Access Menu, using standard Wake-on-LAN.
- **Live status:** Online, Offline or Waking up, updated within seconds, plus a notification when the PC is ready.
- **No addresses to type:** pick your PC from a list of what's on your network.
- **Wake from anywhere** through an always-on Tailscale device at home, such as your router.
- **Nothing on the PC:** no apps, no accounts. Awaken only needs Wake-on-LAN switched on.

## Get started

| | Guide | Time |
| --- | --- | --- |
| 1 | [Install Awaken on your Steam Deck](docs/install.md) | 5 minutes |
| 2 | [Turn on Wake-on-LAN on your PC](docs/pc-setup.md) | 10–15 minutes, once |
| 3 | [Add your PC and wake it](docs/using-awaken.md) | 1 minute |
| Optional | [Wake your PC from anywhere](docs/wake-from-anywhere.md) | 10 minutes |

PC setup covers BIOS and Windows settings with links for each motherboard and PC brand, plus Linux and macOS.

## Requirements

- A Steam Deck with [Decky Loader](https://decky.xyz) 3.0 or newer.
- A PC with Wake-on-LAN, which almost every desktop has, connected to your router with an Ethernet cable.
- Optional, for waking from anywhere: [Tailscale](https://tailscale.com) on your Steam Deck and on an always-on device at home.

## FAQ

<details>
<summary><b>Do I need to install anything on my PC?</b></summary>

No. You only switch Wake-on-LAN on in the PC's BIOS and Windows settings. [PC setup](docs/pc-setup.md) walks you through it.
</details>

<details>
<summary><b>Can Awaken turn my PC off?</b></summary>

No. Wake-on-LAN can only turn a PC on, and turning it off remotely needs software on the PC. To turn it off from your Steam Deck, stream its desktop with Steam Remote Play and shut it down from there.
</details>

<details>
<summary><b>Can I see whether my PC is on while I'm away?</b></summary>

Not in Awaken: its status checks only work on your home network, so away from home it shows **Away from home**. When the PC is ready, your games show a **Stream** button in Steam. See [Wake your PC from anywhere](docs/wake-from-anywhere.md#good-to-know).
</details>

<details>
<summary><b>Does it work if my PC uses Wi-Fi?</b></summary>

Usually not. Most PCs can only be woken over an Ethernet cable. The Steam Deck itself can use Wi-Fi.
</details>

<details>
<summary><b>Does it work with Steam Remote Play, Moonlight or Sunshine?</b></summary>

Yes. Awaken turns the PC on; then stream however you like.
</details>

<details>
<summary><b>Is it in the Decky plugin store?</b></summary>

No. Install it from this page with Decky's **Install Plugin from URL**, which takes a minute: see [Install](docs/install.md).
</details>

## Help and contributing

- **Something not working?** Start with [Troubleshooting](docs/troubleshooting.md), then [open an issue](https://github.com/twicestruck/decky-awaken/issues/new/choose).
- **Curious what it does on your network?** See [How it works](docs/how-it-works.md), including privacy.
- **Want to help?** See [CONTRIBUTING.md](CONTRIBUTING.md) and the [development guide](docs/development.md).
- **Security problem?** See [SECURITY.md](SECURITY.md).

## License

[BSD 3-Clause](LICENSE). Based on the [Decky plugin template](https://github.com/SteamDeckHomebrew/decky-plugin-template); see [third-party notices](THIRD_PARTY_NOTICES.md).
