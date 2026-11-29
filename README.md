# Deck WoL

A [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) plugin that wakes your PC from your Steam Deck and shows whether it is on.

- **Wake your PC** with one button in the Quick Access Menu, using standard Wake-on-LAN.
- **See if it's on.** Each PC shows Online, Offline or Waking up, and you get a notification once it has booted.
- **Nothing to install on the PC.** Deck WoL only needs Wake-on-LAN switched on in the PC's settings.
- **Several PCs** if you have them.

Deck WoL works when your Steam Deck and your PC are on the same home network.

## Install

You need [Decky Loader](https://decky.xyz) installed on your Steam Deck.

1. Press the **⋯** button to open the Quick Access Menu, choose the **Decky** tab (the plug icon), then the **gear icon**.
2. Under **General**, turn on **Developer mode**.
3. Open the new **Developer** tab, select **Install Plugin from URL**, and enter:

   ```
   https://github.com/twicestruck/deck-wol/releases/latest/download/deck-wol.zip
   ```

4. Select **Install** and confirm.

If you'd rather not type the URL, download `deck-wol.zip` from the [latest release](https://github.com/twicestruck/deck-wol/releases/latest) in Desktop Mode, then use **Install Plugin from ZIP File** instead.

To update, repeat the steps above. Your saved PCs are kept.

## Set up your PC

Wake-on-LAN is built into almost every desktop PC, but it is usually switched off. You only need to do this once.

1. **Connect the PC with an Ethernet cable.** Most PCs can't be woken over Wi-Fi.
2. **Turn it on in the BIOS/UEFI.** Look for "Wake on LAN", "Power On By PCI-E" or "Resume by LAN" (often under Power or Advanced). If there is an "ErP" or "Deep Sleep" option, turn it off, because it cuts power to the network card.
3. **Turn it on in Windows.**
   1. Open **Device Manager** and expand **Network adapters**.
   2. Right-click your Ethernet adapter and choose **Properties**.
   3. On the **Power Management** tab, tick **Allow this device to wake the computer** and **Only allow a magic packet to wake the computer**. The second option stops other network traffic, including Deck WoL's status checks, from waking the PC by accident.
   4. On the **Advanced** tab, set **Wake on Magic Packet** to **Enabled**.
4. **To wake the PC from shut down** (not only from sleep), turn off Fast startup: Control Panel › Power Options › **Choose what the power buttons do** › **Change settings that are currently unavailable** › untick **Turn on fast startup**.
5. **Find the PC's addresses.** In Windows Settings › Network & internet › Ethernet, note the **IPv4 address** (like `192.168.1.20`) and the **Physical address (MAC)** (like `1A-2B-3C-4D-5E-6F`). You can also run `ipconfig /all`.

<details>
<summary>Linux and macOS</summary>

- **Linux:** enable Wake-on-LAN in the BIOS as above, then on the network connection. With NetworkManager: `nmcli connection modify "<connection name>" 802-3-ethernet.wake-on-lan magic`. Find the addresses with `ip addr`.
- **macOS:** turn on **Wake for network access** in System Settings › Battery or Energy. Macs can be woken from sleep, but not from shut down.

</details>

**Tip:** in your router's settings, give the PC a fixed IP address (often called a "DHCP reservation"). Waking only needs the MAC address, but the status check needs the IP address to stay the same.

## Use it

1. Open the Quick Access Menu and select **Deck WoL**.
2. Select **Add PC** and enter a name, the IP address and the MAC address. If the PC is on, select **Find MAC address** to fill in the MAC address for you.
3. Select **Wake up** whenever you want to turn the PC on.

The IP address is optional. Without it, Deck WoL can still wake the PC but can't show whether it is on.

## How it works

**Waking:** Deck WoL sends a Wake-on-LAN "magic packet": a small broadcast message containing the PC's MAC address. While the PC is asleep or shut down, its network card listens for that message and powers the PC on.

**Status:** while the Quick Access Menu is open, Deck WoL checks every few seconds whether the PC answers on the network. It doesn't need the PC to reply to pings, so it works with Windows' firewall left on. A PC that has just shut down can take up to a minute to show as Offline.

**Privacy and safety:**

- Deck WoL only talks to devices on your local network. It never contacts the internet.
- It runs as your normal user, without root access.
- Your PCs are saved in `~/homebrew/settings/deck-wol/settings.json` on the Steam Deck.

## Why there's no "turn off" button

Wake-on-LAN can only turn a PC on. Turning a PC off or putting it to sleep from another device needs something on the PC to receive the request, such as a remote shutdown service. Deck WoL doesn't install anything on your PC, so it can't turn it off. To turn the PC off from your Steam Deck now, stream its desktop with Steam Remote Play and shut it down from there.

## Troubleshooting

**The PC doesn't wake up**

- Check the MAC address. If the PC is on, open the PC's settings in Deck WoL and select **Find MAC address**.
- Make sure the PC is connected with an Ethernet cable and that your Steam Deck is on the same network.
- If it wakes from sleep but not from shut down, turn off Fast startup (step 4 above).
- After a power cut, many PCs won't wake until they have been turned on with the power button once.
- Some mesh Wi-Fi systems and guest networks block broadcast messages. Connect the Steam Deck to your main network.

**It says Offline while the PC is on**

- Check the IP address. It may have changed. A DHCP reservation in your router stops that.
- Status only works when the Steam Deck and the PC are on the same local network.

**It says Online while the PC is asleep**

Some network cards answer for the PC while it sleeps ("ARP offload"). To fix the status, set **ARP Offload** to **Disabled** on the adapter's **Advanced** tab in Device Manager.

**It warns about a different MAC address**

Another device answered at the PC's IP address, or the MAC address was mistyped. Turn the PC on and select **Find MAC address** in its settings.

## Development

You need Node.js 20 or newer, [pnpm 9](https://pnpm.io) and Python 3.10 or newer.

```bash
pnpm install          # install dependencies
pnpm run build        # build the frontend into dist/
pnpm run typecheck    # check the TypeScript
pnpm test             # run the Python tests
pnpm run package      # build out/deck-wol.zip
```

To try a build on your Steam Deck, copy `out/deck-wol.zip` to it and use **Install Plugin from ZIP File** in Decky's Developer settings. Backend logs are in `~/homebrew/logs/deck-wol/`.

### Project layout

| Path | Contents |
| --- | --- |
| `src/` | Frontend (React and TypeScript), built with Rollup into `dist/index.js` |
| `src/backend.ts` | Typed calls to the Python backend |
| `main.py` | Backend entry point: the methods the frontend calls |
| `py_modules/deck_wol/` | Backend logic: magic packets, status checks, validation and storage |
| `tests/` | Unit tests for the backend |
| `scripts/package.sh` | Builds the installable zip |

The backend uses only the Python standard library and never imports `decky` outside `main.py`, so its logic can be tested on any computer.

### Releasing

1. Update `version` in `package.json` and commit.
2. Tag the commit with the same version and push the tag: `git tag v0.2.0 && git push origin v0.2.0`.
3. GitHub Actions tests and builds the plugin and publishes a release with `deck-wol.zip`. The install URL above always points to the latest release.

## License

[BSD 3-Clause](LICENSE). Based on the [Decky plugin template](https://github.com/SteamDeckHomebrew/decky-plugin-template).
