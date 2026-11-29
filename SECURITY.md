# Security

Please report security problems privately instead of opening a public issue: use [Report a vulnerability](https://github.com/twicestruck/decky-awaken/security/advisories/new) on GitHub.

Include what you found, how to reproduce it, and the Awaken version. You'll get a reply as soon as possible, and a fix will be released before the problem is described publicly. Fixes go into a new release, so please update to the latest version first.

## What Awaken does

Everything below happens on the network the Steam Deck is connected to, which may not be your home network.

- **Wake up** broadcasts a Wake-on-LAN packet (UDP port 9) with the PC's MAC address, plus a copy sent straight to the PC's last known address when at home.
- **Status** (only while the Quick Access Menu is open, or while waiting for a PC to wake) sends mDNS name lookups for your PCs' device names. For PCs checked by IP address, it also tries TCP ports 445, 3389, 22 and 27036 on that address and reads the Steam Deck's own ARP table. A name typed in the **IP address** field is looked up through the Steam Deck's DNS server.
- **On other networks** (once Awaken knows your home router), name lookups only happen every 5 minutes and for 2 minutes after **Wake up**. A device found there only counts as your PC after one empty UDP packet to port 9 shows it has your PC's MAC address.
- **Add PC** and **Search again** send one empty UDP packet to each address on each connected network (at most 256 per network), ask the Steam Deck's DNS server (usually the router) for names with reverse DNS, and send mDNS lookups.
- **Find details** sends an mDNS lookup for the device name, tries the TCP ports above on the address it finds, and asks the DNS server for that address's name.
- **Tailscale** (only if installed): Awaken reads `tailscale status`, runs `tailscale up` or `tailscale down` when you use its toggle, its **Turn on Tailscale** button or wake from away, and sends wake requests over Tailscale to the device you chose under **Away from home**. It never signs in or changes Tailscale's settings.

On the Steam Deck, Awaken runs without root access. It writes only to its own folders:

- `~/homebrew/settings/awaken/settings.json`: your saved PCs (names, MAC addresses, device names and addresses), each PC's last IP address, your home router's MAC address, and the chosen Tailscale device.
- `~/homebrew/logs/awaken/`: its log, which contains your PCs' names and MAC addresses and the names of your Tailscale devices.

If you used Awaken's earlier test version, Deck WoL, Awaken moves its saved PCs over once, from `~/homebrew/settings/deck-wol/`.
