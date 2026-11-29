# Set up your PC

⏱️ 10–15 minutes, once · [Back to the README](../README.md)

Almost every desktop PC can be woken over the network, but the feature, **Wake-on-LAN**, is usually switched off. You'll turn it on in two places: the **BIOS** (the settings your PC has before Windows starts) and **Windows**. Nothing gets installed.

**Checklist**

- [ ] [Step 1: Connect the PC with a cable](#step-1-connect-the-pc-with-a-cable)
- [ ] [Step 2: Turn on Wake-on-LAN in the BIOS](#step-2-turn-on-wake-on-lan-in-the-bios)
- [ ] [Step 3: Turn on Wake-on-LAN in Windows](#step-3-turn-on-wake-on-lan-in-windows)
- [ ] [Step 4: Turn off Fast startup](#step-4-turn-off-fast-startup)
- [ ] [Step 5: Test it](#step-5-test-it)

Using Linux or macOS? Jump to [Linux](#linux) or [macOS](#macos).

---

## Step 1: Connect the PC with a cable

Plug the PC into your router (or a switch connected to it) with an **Ethernet cable**. Most PCs can't be woken over Wi-Fi.

## Step 2: Turn on Wake-on-LAN in the BIOS

### Open the BIOS

Either:

- **From Windows (easiest):** Settings › System › Recovery › **Advanced startup** › **Restart now**. Then choose **Troubleshoot** › **Advanced options** › **UEFI Firmware Settings** › **Restart**.
- **While the PC starts:** press **Delete** or **F2** repeatedly right after turning it on. Some brands use F1, F10 or F12.

### Change two settings

| Setting | Set to | Often called |
| --- | --- | --- |
| Wake from the network card | **Enabled** | Wake on LAN, Power On By PCI-E, Resume by PCI-E Device, PME Event Wake Up |
| Deep power saving | **Disabled** | ErP Ready, ErP, EuP, Deep Sleep, Deep S5 |

The power-saving setting matters: when it's on, the network card gets no power while the PC is off, so it can't hear the wake signal.

Then **save and exit**, usually with **F10**.

### Where to find them on your brand

Menus differ between models, so use your manufacturer's own guide. The setting names in the table above are the ones to look for.

| Brand | Look for | Official guide |
| --- | --- | --- |
| ASUS | **Power On By PCI-E** on, **ErP Ready** off (under APM Configuration) | [ASUS: enable WOL in BIOS](https://www.asus.com/support/faq/1045950/) |
| MSI | **Resume By PCI-E/Networking Device** on, **ErP Ready** off | [MSI: Wake on LAN](https://www.msi.com/support/technical_details/MB_Wake_On_LAN) |
| GIGABYTE | **PME Event Wake Up** or **Wake on LAN** on, **ErP** off | [GIGABYTE: Wake on LAN FAQ](https://www.gigabyte.com/Support/Consumer/FAQ/376) (older boards; newer ones use the same names) |
| ASRock | **PCIE Devices Power On** on, **Deep Sleep** off | [ASRock: Wake on LAN FAQ](https://www.asrock.com/support/faq.asp?id=46) |
| Dell | **Wake on LAN** on, **Deep Sleep** off | [Dell: Wake on LAN best practices](https://www.dell.com/support/kbdoc/en-us/000129137/wake-on-lan-wol-troubleshooting-best-practices) |
| HP | **S4/S5 Wake on LAN** or **Wake On LAN** on, **S5 Maximum Power Savings** off | [HP business BIOS guide (PDF)](https://kaas.hpcloud.hp.com/pdf-public/pdf_12904670_en-US-1.pdf) |
| Lenovo | **Wake on LAN** on | [Lenovo: Wake on LAN and Fast startup](https://pcsupport.lenovo.com/us/en/solutions/ht516135) |
| Other | Any of the names above | Your motherboard's or PC's manual, on the maker's support site |

> [!TIP]
> **Don't know your motherboard?** In Windows, press **Win + R**, type `msinfo32` and press Enter. Look for **BaseBoard Manufacturer** and **BaseBoard Product**. For a pre-built PC (Dell, HP, Lenovo…), **System Manufacturer** and **System Model** are more useful.

> [!WARNING]
> **BIOS updates usually reset these settings.** If waking stops working after a BIOS update, repeat this step.

## Step 3: Turn on Wake-on-LAN in Windows

1. Right-click the **Start** button and select **Device Manager**.
2. Expand **Network adapters**, right-click your **Ethernet** adapter (not Wi-Fi or Bluetooth) and select **Properties**.
3. On the **Power Management** tab, tick:
   - **Allow this device to wake the computer**
   - **Only allow a magic packet to wake the computer**: this stops other network traffic, including Awaken's status checks, from waking the PC by accident.
4. On the **Advanced** tab, set the options for your adapter below, then select **OK**.

Your adapter's maker is in its name, for example *Intel(R) Ethernet Controller I225-V* or *Realtek PCIe 2.5GbE Family Controller*.

| Adapter | Set to **Enabled** | Set to **Disabled** | Maker's guide |
| --- | --- | --- | --- |
| Intel | Wake on Magic Packet, Wake on Magic Packet from power off state, Enable PME | Energy Efficient Ethernet | [Intel: Wake on LAN](https://www.intel.com/content/www/us/en/support/articles/000005793/ethernet-products.html) |
| Realtek | Wake on Magic Packet, Shutdown Wake-On-Lan | Energy-Efficient Ethernet | [Dell: Realtek settings](https://www.dell.com/support/kbdoc/en-us/000129137/wake-on-lan-wol-troubleshooting-best-practices) |
| Killer | Wake on Magic Packet, Shutdown Wake Up | | [Intel: Killer Wake on LAN](https://www.intel.com/content/www/us/en/support/articles/000059062/ethernet-products/intel-killer-ethernet-products.html) |

Not every adapter has every option. Set the ones you see.

> [!IMPORTANT]
> **Realtek adapter, and a router with only 2.5 Gb ports?** While the PC is off, Realtek adapters often slow the connection to 10 Mb/s, which some 2.5 Gb ports can't talk to. If the PC wakes from sleep but not from shut down, set **WOL & Shutdown Link Speed** to **Not Speed Down**. See [TP-Link's explanation](https://community.tp-link.com/en/home/forum/topic/723366).

> [!NOTE]
> Don't see a **Power Management** tab? Install the latest network driver from your motherboard or PC maker's support page, then try again.

## Step 4: Turn off Fast startup

Fast startup makes Windows only half shut down, and the network card then doesn't listen for the wake signal. It doesn't affect waking from **sleep**, only from **shut down**.

1. Open **Control Panel** › **Hardware and Sound** › **Power Options**.
2. Select **Choose what the power buttons do**.
3. Select **Change settings that are currently unavailable**.
4. Untick **Turn on fast startup (recommended)** and select **Save changes**.

> [!NOTE]
> Officially, Windows only supports waking from sleep ([Microsoft's explanation](https://learn.microsoft.com/en-us/troubleshoot/windows-client/setup-upgrade-and-drivers/wake-on-lan-feature)). Waking from shut down works on most desktops once Fast startup is off and the BIOS allows it. If yours won't, use sleep instead: it wakes reliably and uses very little power.

## Step 5: Test it

1. If you haven't yet, [add the PC in Awaken](using-awaken.md#add-your-pc).
2. **Sleep test:** put the PC to sleep (Start › Power › **Sleep**), wait 10 seconds, then select **Wake up** in Awaken.
3. **Shut-down test:** shut the PC down, check that the lights on its Ethernet port stay on, then select **Wake up**.

Both work? You're done. 🎉 If not, see [Troubleshooting](troubleshooting.md#the-pc-doesnt-wake-up).

## Optional: keep the PC awake after a remote wake

When a PC is woken by Wake-on-LAN, Windows uses a separate, hidden timer called **System unattended sleep timeout**: if nobody uses the PC, it goes back to sleep after about 2 minutes ([Microsoft's description](https://learn.microsoft.com/en-us/windows-hardware/customize/power-settings/sleep-settings-sleep-unattended-idle-timeout)). Streaming counts as using it, so you only need this if 2 minutes is too short for you.

1. Right-click **Start** and select **Terminal (Admin)**.
2. Run this to show the hidden setting:

   ```powershell
   powercfg -attributes SUB_SLEEP 7bc4a2f9-d8fc-4469-b07b-33eb785aaca0 -ATTRIB_HIDE
   ```

3. Open **Control Panel** › **Hardware and Sound** › **Power Options** › **Change plan settings** › **Change advanced power settings**.
4. Expand **Sleep** › **System unattended sleep timeout** and set **Plugged in** to, for example, `30` minutes. Select **OK**.

---

## Linux

1. Turn on Wake-on-LAN in the BIOS, as in [step 2](#step-2-turn-on-wake-on-lan-in-the-bios).
2. Turn it on for the network connection. With NetworkManager, which most desktop distributions use:

   ```bash
   nmcli connection show                       # find your wired connection's name
   nmcli connection modify "Wired connection 1" 802-3-ethernet.wake-on-lan magic
   ```

3. For fast status in Awaken, the PC needs an mDNS service such as **Avahi**, which most desktop distributions include. Your device name is shown by `hostname`.

## macOS

Turn on **Wake for network access** in **System Settings** › **Battery** (laptops) or **Energy** (desktops). Macs can be woken from sleep, but not from shut down.

## Finding your PC's details by hand

Awaken normally finds these for you. If you need them, for example to [enter a PC manually](using-awaken.md#pc-not-in-the-list):

| Detail | In Windows | Looks like |
| --- | --- | --- |
| Device name | Settings › System › **About** › Device name ([Microsoft](https://support.microsoft.com/en-us/windows/experience/find-information-about-your-windows-device)) | `DESKTOP-ABC1234` |
| MAC address | Settings › Network & internet › **Ethernet** › Physical address (MAC) | `1A-2B-3C-4D-5E-6F` |
| IP address | Same page › IPv4 address | `192.168.1.20` |

> [!TIP]
> Want the PC to keep the same IP address? Most routers have a **DHCP reservation** (or "static lease") setting. Awaken doesn't need it when it finds the PC by name, but it helps if you save the PC by IP address.
