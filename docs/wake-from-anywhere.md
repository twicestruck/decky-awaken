# Wake your PC from anywhere

⏱️ About 10 minutes · [Back to the README](../README.md)

At home, Awaken wakes your PC directly. Away from home, it needs a little help: a PC that's off can only hear its own home network, so **something at home that's always on** has to pass the wake request along. If that device runs [Tailscale](https://tailscale.com), Awaken can use it.

![Away from home, the Steam Deck asks a Tailscale device at home, such as the router, to send the magic packet](images/wake-from-anywhere.svg)

## What you need

- [ ] Your PC already wakes at home with Awaken. If not, do [PC setup](pc-setup.md) first.
- [ ] Tailscale on your **Steam Deck**.
- [ ] An **always-on device at home** with Tailscale, signed in to the **same Tailscale account**.
- [ ] Nothing extra on the PC.

That's all: no exit nodes, subnet routes or other Tailscale settings.

## Why you need an always-on device

The wake signal only travels inside your home network: routers don't pass it in from the internet. So when you're away, a device that's already on at home has to send it for you. Tailscale connects your Steam Deck to that device securely, from anywhere, without opening anything on your router.

Any device that stays on, stays connected and can run Tailscale works:

| Device | Examples | Good to know |
| --- | --- | --- |
| **Router** | GL.iNet routers (Tailscale built in), routers running OpenWrt | The best choice: it's always on anyway. |
| **NAS or home server** | Synology, QNAP, Unraid, TrueNAS | Install Tailscale from the NAS's app center. |
| **Small always-on computer** | Raspberry Pi, mini PC, Home Assistant box | Uses very little power. |
| **Another computer that never sleeps** | A desktop or Mac that stays on | Works, but only while it's awake. |

Phones, tablets and laptops aren't good choices: they sleep or leave home.

> [!NOTE]
> You don't need to set Tailscale up inside Awaken. Awaken uses the Tailscale already on your Steam Deck and lists the devices in your Tailscale account so you can pick one. It never signs in or changes Tailscale's settings; it only connects and disconnects Tailscale, as described in [Turning Tailscale on and off](#turning-tailscale-on-and-off).

## Step 1: Tailscale on your Steam Deck

Follow Tailscale's official installer for the Steam Deck: [tailscale-dev/deck-tailscale](https://github.com/tailscale-dev/deck-tailscale). It takes a few minutes in Desktop Mode, and you'll need a password set for the `deck` user. Once installed, Tailscale starts by itself every time the Deck boots.

### Turning Tailscale on and off

You don't need Desktop Mode for this:

- **Automatically:** if Tailscale is off when you wake a PC from away, Awaken turns it on first and tells you it did.
- **By hand:** Awaken's panel has a **Tailscale on this Steam Deck** toggle, shown once a PC has **Wake through** set (step 4). It only connects or disconnects the Steam Deck's Tailscale; it doesn't touch your PC.

Turning Tailscale off keeps all its settings, so turning it on again picks up where it left off. If you also use the [Tailscale Control](https://github.com/saumya-banthia/tailscale-control) plugin (for exit nodes, for example), the two work side by side.

> [!IMPORTANT]
> **Using an exit node at home?** Turn on its LAN access option (in Tailscale Control, or `tailscale set --exit-node-allow-lan-access`), or turn the exit node off while you're home. Otherwise Tailscale sends all your Steam Deck's traffic through the exit node, so it can't reach your PC directly. Awaken tells you when this happens.

## Step 2: Tailscale on a device at home

Install Tailscale on your [always-on device](#why-you-need-an-always-on-device) from [tailscale.com/download](https://tailscale.com/download), or turn on its built-in Tailscale:

- **GL.iNet routers:** Applications › **Tailscale** in the router's admin page. See [GL.iNet's Tailscale guide](https://docs.gl-inet.com/router/en/4/interface_guide/tailscale/). You don't need **Advertise LAN Subnets** (called **Allow Remote Access LAN** on older firmware) for Awaken.
- **Other routers and NAS models:** look for Tailscale in their apps or packages.

Sign it in with the **same Tailscale account** you used on the Steam Deck. A device on a different account refuses wake requests.

## Step 3: Stop the device from signing out

Tailscale normally signs devices out every 180 days, which would quietly stop waking from away ([Tailscale: key expiry](https://tailscale.com/docs/features/access-control/key-expiry)).

1. Open the [Tailscale admin console](https://login.tailscale.com/admin/machines).
2. Find your device at home and select **⋯** next to it.
3. Select **Disable key expiry**.
4. Optional: do the same for your Steam Deck. Otherwise it needs signing in again every 180 days (see [Troubleshooting](troubleshooting.md#waking-from-away-doesnt-work)).

## Step 4: Choose the device in Awaken

1. Open Awaken and select the **⚙️ gear** next to your PC.
2. Under **Away from home**, set **Wake through** to your device at home.
   - Only **Off** in the list? Tailscale on the Steam Deck is off, so it can't list your devices. Select **Turn on Tailscale** just below, then choose again.
3. Select **Save**.

You don't need to switch anything when you leave home. Awaken notices when your Steam Deck is on a different network and uses your device at home automatically.

## Step 5: Test it

1. Put your PC to sleep.
2. Connect your Steam Deck to your phone's hotspot instead of your home Wi-Fi.
3. Open Awaken. The PC shows **Away from home**.
4. Select **Wake up**. You'll see *Woke … through …*, and the PC turns on. If Tailscale was off, Awaken turns it on first and says so.

## Good to know

- **Awaken recognises "away" by your home router,** which it learns when you add the PC with **Add PC** or **Find details**, or else the first time it sees the PC on. Until then, it treats every network as home.
- **Away from home, Awaken can't show whether the PC is on.** Its status checks only work on your home network, so it shows **Away from home** instead. To check the PC is ready, look for the **Stream** button on its games in Steam.
- **Awaken warns you when your device at home is offline** in Tailscale, or no longer in your account, so you know waking won't work before you try.
- **Start streaming within about 2 minutes.** Windows puts a remotely woken PC back to sleep if nobody uses it. You can [give it longer](pc-setup.md#optional-keep-the-pc-awake-after-a-remote-wake).
- **At home, nothing changes.** Awaken wakes the PC directly. If Tailscale is on and the PC still isn't on after 10 seconds, it also asks your device at home, as a backup.
- **Tagged devices or different accounts:** a device at home that's tagged in Tailscale, or signed in to another account, refuses wake requests. The easy fix is to use the same account. Advanced users can instead give the Steam Deck the `https://tailscale.com/cap/wake-on-lan` capability with a Tailscale [grant](https://tailscale.com/kb/1324/grants).
- **This uses a Tailscale feature** that's built in (since version 1.26) but not yet documented by Tailscale, so a future version could change it.

Something not working? See [Troubleshooting: waking from away](troubleshooting.md#waking-from-away-doesnt-work).
