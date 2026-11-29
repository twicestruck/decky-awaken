# How Awaken works

[Back to the README](../README.md)

![The Steam Deck sends a magic packet through the router to wake the PC, and asks for the PC's name to show its status](images/how-it-works.svg)

## Waking

Awaken sends a **Wake-on-LAN magic packet**: a small message containing your PC's MAC address, broadcast to every device on your home network. At home it also sends a copy straight to the PC's last known address, in case the network drops broadcasts. While the PC is asleep or shut down, its network card keeps listening for that message and powers the PC on when it hears it.

That's why the PC needs:

- **Wake-on-LAN switched on**, so the network card keeps power and listens. See [PC setup](pc-setup.md).
- **An Ethernet cable**, because most network cards can only do this on a wired connection.

## Status

While the Quick Access Menu is open, Awaken asks the network **"Who is DESKTOP-ABC1234?"** every 2 seconds. This uses mDNS, the standard way devices find each other by name on a home network, the same way printers and Chromecasts are found.

- A running PC answers straight away, even with Windows' firewall on.
- A sleeping or shut-down PC doesn't answer.
- Two missed answers in a row mean the PC is off. One missed answer could just be a lost message.

Because Awaken asks by name, it keeps finding your PC when its IP address changes.

For a PC saved by **IP address** that doesn't answer to its name, Awaken instead checks whether that address answers on a few common ports (445, 3389, 22 and 27036, used by file sharing, Remote Desktop, SSH and Steam) or is known to the Steam Deck's network. That notices "on" quickly, but can take up to a minute to notice "off".

When the menu is closed, Awaken doesn't check anything, unless it's waiting for a PC you just woke.

## Finding your PC

**Add PC** sends a tiny empty message to each address on each network the Steam Deck is connected to (at most 256 per network). Every device that's on replies with its MAC address. Names come from the Steam Deck's DNS server, usually your router, if it keeps track of them (Awaken asks with a reverse DNS lookup); many routers don't, and then the list shows addresses only. Awaken also checks which devices answer to their name, which are usually computers. This only happens when you select **Add PC** or **Search again**.

## Away from home

Awaken remembers your home router's MAC address when you add your PC with **Add PC** or **Find details**, or else the first time it sees the PC on. Until then, it treats every network as home. On any other network, it shows **Away from home** instead of a misleading "Offline", and mostly stops checking: it only looks for the PC every 5 minutes and for 2 minutes after **Wake up**, in case your home router was replaced. A device it finds there only counts as your PC if it has your PC's MAC address.

## Waking from anywhere

![Away from home, the Steam Deck asks a Tailscale device at home, such as the router, to send the magic packet](images/wake-from-anywhere.svg)

A magic packet only travels inside your home network, so from outside, something at home has to send it for you. Tailscale devices can ask each other to do exactly that: Awaken asks your device at home over Tailscale, and it sends the magic packet to your PC.

> [!NOTE]
> This feature is built into Tailscale (since version 1.26) but isn't in Tailscale's documentation yet, so a future Tailscale version could change it.

At home, Awaken wakes the PC directly. If you've chosen a Tailscale device, Tailscale is on, and the PC still isn't on after 10 seconds, Awaken asks that device too, as a backup.

If Tailscale on the Steam Deck is off when you wake a PC from away, Awaken turns it on first (the same as Tailscale's own `tailscale up`, which keeps all your settings) and tells you it did. Tailscale's device list also tells Awaken whether your device at home is online, so it can warn you before you try.

## Privacy and safety

- **No accounts, no online service, no tracking.** Awaken only talks to the network your Steam Deck is connected to, the Steam Deck's DNS server (for device names, usually your router) and, if you set it up, your own Tailscale device.
- **Nothing is installed on your PC.**
- **No root access.** Awaken runs as the normal `deck` user.
- **On other networks** (a friend's Wi-Fi, a hotel), **Wake up** still broadcasts the magic packet there, in case Awaken is wrong about being away, and Awaken asks for your PC's name now and then (see [Away from home](#away-from-home)). Both contain your PC's MAC address or device name.
- **Your data stays on the Steam Deck:** saved PCs in `~/homebrew/settings/awaken/settings.json`, logs in `~/homebrew/logs/awaken/`.

[SECURITY.md](../SECURITY.md) lists everything Awaken sends and stores, and how to report a security problem.
