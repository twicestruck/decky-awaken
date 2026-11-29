# Troubleshooting

[Back to the README](../README.md)

Find what you're seeing, then try the fixes in order.

- [Awaken is empty or isn't responding](#awaken-is-empty-or-isnt-responding)
- [The PC doesn't wake up](#the-pc-doesnt-wake-up)
- [The PC goes back to sleep after a couple of minutes](#the-pc-goes-back-to-sleep-after-a-couple-of-minutes)
- [The PC isn't in the search list](#the-pc-isnt-in-the-search-list)
- [The search list shows no names](#the-search-list-shows-no-names)
- [It says Offline while the PC is on](#it-says-offline-while-the-pc-is-on)
- [It says Online while the PC is asleep](#it-says-online-while-the-pc-is-asleep)
- [It says Away from home while you're at home](#it-says-away-from-home-while-youre-at-home)
- [It says it can't reach your home network](#it-says-it-cant-reach-your-home-network)
- [Waking from away doesn't work](#waking-from-away-doesnt-work)
- [Still stuck?](#still-stuck)

## Awaken is empty or isn't responding

Awaken's background service didn't start.

1. In Decky, select the **⚙️ gear icon**, open **Plugins**, and next to **Awaken** select **⋯** › **Reload**.
2. If that doesn't help, restart your Steam Deck.
3. Still happening? [Open an issue](https://github.com/twicestruck/decky-awaken/issues/new/choose) with the log from `~/homebrew/logs/awaken/`. Decky's own log helps too: in Desktop Mode, run `journalctl -u plugin_loader -n 200 --no-pager` in Konsole.

## The PC doesn't wake up

1. **Try waking it from sleep first.** Put the PC to sleep (Start › Power › Sleep) and select **Wake up**.
   - **Works from sleep, not from shut down:** turn off Fast startup ([PC setup, step 4](pc-setup.md#step-4-turn-off-fast-startup)), shut down once more, and try again. With a Realtek adapter and a router that only has 2.5 Gb ports, also set **WOL & Shutdown Link Speed** to **Not Speed Down** ([PC setup, step 3](pc-setup.md#step-3-turn-on-wake-on-lan-in-windows)).
   - **Doesn't work from sleep either:** carry on below.
2. **Check the lights on the Ethernet port** at the back of the PC while it's off. No lights means the network card has no power: check the BIOS settings ([PC setup, step 2](pc-setup.md#step-2-turn-on-wake-on-lan-in-the-bios)), especially **ErP**. BIOS updates often reset these.
3. **Check the MAC address.** Turn the PC on, open its settings in Awaken (⚙️), select **Find details**, then **Save**.
4. **Check the cable and network.** The PC needs an Ethernet cable, and the Steam Deck must be on the same home network: not a guest network.
5. **After a power cut,** many PCs won't wake until they've been turned on with the power button once.

> [!NOTE]
> Some mesh Wi-Fi systems block the broadcast message that wakes the PC. If nothing above helps, connect the Steam Deck to your main router's Wi-Fi and try again.

## The PC goes back to sleep after a couple of minutes

That's Windows: a PC woken remotely goes back to sleep after about 2 minutes if nobody uses it. Start streaming within that time, or [give it longer](pc-setup.md#optional-keep-the-pc-awake-after-a-remote-wake).

## The PC isn't in the search list

- Make sure the PC is **on** and connected to the same network.
- Select **Show … more devices** at the bottom of the list. Devices without a name are hidden at first.
- Select **Enter manually** and type the PC's device name (Windows: **Settings › System › About**).

## The search list shows no names

Your router doesn't keep track of device names, which is common. Match your PC by its MAC address, then add its device name: see [No names in the list?](using-awaken.md#no-names-in-the-list).

## It says Offline while the PC is on

- **Check the device name** in the PC's settings in Awaken (⚙️). It must match **Settings › System › About** in Windows.
- **PC saved by IP address?** The address may have changed. Use the device name instead, or give the PC a fixed address in your router ("DHCP reservation").

## It says Online while the PC is asleep

This only happens for PCs that Awaken checks by IP address: ones saved with **Use a fixed IP address** that don't answer to their device name. Some network cards answer for the PC while it sleeps ("ARP offload"). Either:

- Save the PC by device name: open its settings, enter the device name and turn off **Use a fixed IP address**.
- Or in Windows, open **Device Manager**, then your Ethernet adapter's **Properties › Advanced**, and set **ARP Offload** to **Disabled**.

## It says Away from home while you're at home

This happens after replacing your router, because Awaken recognises your home network by its router.

1. Make sure the PC is on (or select **Wake up**).
2. Keep Awaken open. For 2 minutes after **Wake up**, and otherwise every 5 minutes, Awaken looks for your PC by its device name and its last IP address. When the device it finds has your PC's MAC address, Awaken remembers the new router and switches back.

## It says it can't reach your home network

A VPN, or a Tailscale exit node, is sending all of your Steam Deck's traffic elsewhere, so it can't reach your PC directly.

- **Tailscale exit node:** turn on its LAN access option (in Tailscale Control, or `tailscale set --exit-node-allow-lan-access`), or turn the exit node off while you're home.
- **Another VPN:** allow local network access in its settings, or turn it off at home.

If you've chosen a device under **Away from home**, **Wake up** still works meanwhile: Awaken wakes the PC through that device.

## Waking from away doesn't work

Awaken shows a message saying what went wrong:

| Message | Fix |
| --- | --- |
| *Tailscale isn't installed on this Steam Deck* | Install it: [Wake your PC from anywhere, step 1](wake-from-anywhere.md#step-1-tailscale-on-your-steam-deck). |
| *Tailscale on this Steam Deck needs you to sign in again* | In Desktop Mode, open **Konsole**, run `tailscale up --qr` and scan the QR code with your phone. If Tailscale answers with a longer `tailscale up …` command instead, run that one with ` --qr` added. Awaken never signs in for you. To stop this happening every 180 days, see [step 3](wake-from-anywhere.md#step-3-stop-the-device-from-signing-out). |
| *Awaken isn't allowed to turn Tailscale on or off* | Tailscale was installed without letting the `deck` user control it. In Desktop Mode, open **Konsole** and run `sudo /opt/tailscale/tailscale set --operator=deck`. |
| *Tailscale is turned off on this Steam Deck* | Turn on **Tailscale on this Steam Deck** in Awaken's panel, or **Turn on Tailscale** in the PC's settings. |
| *Tailscale didn't connect* or *is still connecting* | Check the Steam Deck is online, then try again. |
| *Tailscale took too long to turn on* | Try again. If it keeps happening, restart your Steam Deck. |
| *Couldn't read Tailscale's state on this Steam Deck* | Try again in a moment. If it keeps happening, restart your Steam Deck. |
| *… is offline in Tailscale* | The device at home isn't connected. Check it's on and signed in to Tailscale. Awaken also shows this as a warning under the PC. |
| *… isn't in your Tailscale account anymore* | The device at home was removed from Tailscale or signed in again as a new device. Open the PC's settings and choose it again under **Wake through**. |
| *… refused the request* | Sign the device at home into the **same Tailscale account** as your Steam Deck. A device added with a Tailscale tag refuses too; see [Good to know](wake-from-anywhere.md#good-to-know). |
| *… doesn't accept wake requests* or *can't send wake signals* | Update Tailscale on the device at home (version 1.26 or newer), or choose a different device. |
| *Couldn't reach … through Tailscale* | The device at home didn't answer. Check it's on and online, and that your Steam Deck is online too. |
| *… couldn't wake your PC (error …)* or *couldn't send the wake signal* | The device at home got the request but couldn't send the wake signal. Restart Tailscale on it, or update it. |
| *You're away from home* | Waking from here needs a Tailscale device at home: see [Wake your PC from anywhere](wake-from-anywhere.md). |

## Still stuck?

[Open an issue](https://github.com/twicestruck/decky-awaken/issues/new/choose) and include the log from `~/homebrew/logs/awaken/` on your Steam Deck. The log contains your PCs' names and MAC addresses and the names of your Tailscale devices, so remove anything you'd rather not share.
