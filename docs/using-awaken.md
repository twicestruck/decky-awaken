# Use Awaken

[Back to the README](../README.md)

> [!IMPORTANT]
> Set up your PC first: [PC setup](pc-setup.md). Awaken can't wake a PC that has Wake-on-LAN switched off.

## Add your PC

1. Turn the PC **on**.
2. On the Steam Deck, press **⋯**, open the **Decky** tab and select **Awaken**.
3. Select **Add PC**. Awaken searches your home network for a few seconds.
4. Pick your PC from the list. If names are shown, it's usually at the top, under its Windows device name (like `DESKTOP-ABC1234`).
   PCs you've already added are greyed out at the bottom of the list.
5. Check the details and select **Save**. You can save up to 20 PCs.

That's it. Awaken now shows your PC with a status dot.

### No names in the list?

Many routers don't keep track of device names, so the list may only show addresses. Match your PC by its **MAC address** instead: in Windows it's under **Settings › Network & internet › Ethernet › Physical address (MAC)**.

After you pick it, the next screen has no name or device name yet, so **Use a fixed IP address** is turned on.

1. Type a **Name** for the PC, like `Gaming PC`.
2. For faster, more reliable status, also type its **Device name** (Windows: **Settings › System › About**) and turn off **Use a fixed IP address**.
3. Select **Save**.

### PC not in the list?

- Select **Show … more devices** at the bottom (and **Show fewer devices** to hide them again). Some PCs don't share their name with the router.
- Or select **Enter manually**:
  1. Type the PC's **device name**. In Windows, it's in **Settings › System › About**.
  2. With the PC on, select **Find details**. Awaken fills in the MAC address.
  3. Select **Save**.

## Wake your PC

Select **Wake up**. The button and status change while Awaken works:

| You see | What it means |
| --- | --- |
| **Sending…** | The wake signal is being sent. |
| 🟡 **Waking up… 1:24 left** | Waiting for the PC to start. You can close the menu; you'll get a notification. |
| **Stop waiting** | Stops waiting, for example if you changed your mind. It doesn't turn the PC off. |
| 🟢 **Online** | The PC is on and ready. |

Awaken waits up to 2 minutes. If the PC hasn't started by then, you get a notification saying it didn't turn on. See [Troubleshooting](troubleshooting.md#the-pc-doesnt-wake-up).

> [!NOTE]
> Windows puts a PC that was woken remotely back to sleep after about 2 minutes if nobody uses it. Start streaming within that time, or [give it longer](pc-setup.md#optional-keep-the-pc-awake-after-a-remote-wake).

## Status

The dot next to each PC shows its status. It updates every 2 seconds while the menu is open.

| Status | Meaning |
| --- | --- |
| Checking… | Awaken just opened and is checking. |
| 🟢 Online | The PC is on. |
| ⚪ Offline | The PC is asleep, shut down or disconnected. |
| ⚪ Offline, *Can't find … on your network* | The name typed under **IP address** can't be found. Check it in the PC's settings. |
| 🟡 Waking up | You just woke it, and Awaken is waiting for it to start. |
| ⚪ Away from home | Your Steam Deck is on a different network. See [Wake your PC from anywhere](wake-from-anywhere.md). |
| ⚪ Steam Deck isn't connected to a network | Your Steam Deck has no network connection. |
| ⚪ Can't reach your home network | A VPN or Tailscale exit node is sending your Steam Deck's traffic elsewhere. See [Troubleshooting](troubleshooting.md#it-says-it-cant-reach-your-home-network). |
| ⚪ Add its device name to see if it's on | The PC was saved without a device name or address, so Awaken can wake it but not check it. |

Status changes within a few seconds for PCs saved by device name. For PCs saved by IP address, noticing that the PC turned off can take up to a minute.

## Change or remove a PC

Select the **⚙️ gear** next to a PC. Its settings are in three groups:

- **PC:** the name shown in Awaken.
- **Network:** the device name and MAC address. With the PC on, **Find details** fills in the MAC address; select **Save** to keep it.
- **Away from home:** **Wake through** picks the Tailscale device at home that wakes this PC. Shown when Tailscale is installed on your Steam Deck, or a device is already chosen. If Tailscale is off, a **Turn on Tailscale** button appears here so it can list your devices. See [Wake your PC from anywhere](wake-from-anywhere.md).

To delete a PC, select **Remove** at the bottom.

### Device name or fixed IP address?

Awaken finds your PC by its **device name**. With **Use a fixed IP address** turned on, it still tries the device name first and uses the address when the PC doesn't answer to its name.

| | Device name (recommended) | Fixed IP address |
| --- | --- | --- |
| Keeps working when the PC's IP address changes | ✅ | ❌ Status stops working until you update it |
| Notices the PC turned off | Within a few seconds | Can take up to a minute |
| Waking | ✅ | ✅ |

Use a fixed IP address only for PCs that don't answer to their name, such as some Linux PCs.

## Tailscale toggle

Once a PC has **Wake through** set, a **Tailscale on this Steam Deck** toggle appears at the bottom of Awaken's panel. It connects or disconnects the Steam Deck's Tailscale and doesn't affect your PC. See [Wake your PC from anywhere](wake-from-anywhere.md).

## Turning the PC off

Awaken can only turn PCs on. Wake-on-LAN has no "off" signal, and turning a PC off remotely needs software on the PC, which Awaken avoids. To turn it off from your Steam Deck, stream it and shut it down from there. Tip: the **Steam Link** app (in the Discover store) streams the PC's whole Big Picture mode, so you can use its **Power** menu without the stream ending when a game closes.
