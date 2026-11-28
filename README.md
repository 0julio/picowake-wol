# picowake-wol

A Telegram bot for the **Raspberry Pi Pico 2 W** (MicroPython) that wakes your PC with **Wake-on-LAN** and checks whether it is online. It runs a watchdog and reconnects to Wi-Fi automatically, so it can stay on 24/7.

## Features

- Wake your PC remotely by sending Wake-on-LAN magic packets
- Check if your PC is on or off
- Check the Pico's status: time, Wi-Fi signal, IP, free memory and temperature
- Persistent keyboard menu in Telegram
- Only responds to **you** (authorized by Telegram user ID, private chat only)
- Hardware watchdog to recover from freezes
- Automatic Wi-Fi reconnection and NTP time sync
- Local time for mainland Spain (CET/CEST, with automatic daylight saving)

## Commands

| Command | Menu button | Action |
|---|---|---|
| `/start`, `/menu` | | Show the keyboard menu |
| `/poweron` | Power on PC | Send Wake-on-LAN packets (if the PC is off) |
| `/status` | Ping PC | Check if the PC is on |
| `/ping` | Ping Pico | Show the Pico's status |

## Requirements

- Raspberry Pi Pico 2 W with [MicroPython](https://micropython.org/download/) installed
- A Telegram bot token from [@BotFather](https://t.me/BotFather)
- Your numeric Telegram user ID (you can get it from [@userinfobot](https://t.me/userinfobot))
- A PC on the same local network with Wake-on-LAN enabled

## Setup

### 1. Enable Wake-on-LAN on your PC

- Enable Wake-on-LAN (or "Power on by PCI-E") in the BIOS/UEFI.
- Enable "Wake on Magic Packet" in your network adapter settings.
- The PC should be connected by Ethernet. Wake-on-LAN over Wi-Fi is usually not supported.

### 2. Create your Telegram bot

1. Open [@BotFather](https://t.me/BotFather) and send `/newbot`.
2. Copy the token it gives you.
3. Get your own user ID from [@userinfobot](https://t.me/userinfobot).
4. Open a chat with your new bot and press **Start**.

### 3. Configure the script

Edit the configuration block at the top of `main.py`:

```python
SSID = "YOUR_WIFI_NAME"
PASSWORD = "YOUR_WIFI_PASSWORD"

TOKEN = "YOUR_BOTFATHER_TOKEN"
MY_ID = 123456789  # Your Telegram user ID

PC_MAC = "AA-BB-CC-DD-EE-FF"
PC_IP = "192.168.1.100"
BROADCAST = "192.168.1.255"
```

| Variable | Description |
|---|---|
| `SSID` / `PASSWORD` | Your Wi-Fi network credentials |
| `TOKEN` | Bot token from BotFather (keep the quotes) |
| `MY_ID` | Your numeric Telegram user ID |
| `PC_MAC` | MAC address of the PC's network adapter |
| `PC_IP` | Local IP address of the PC (a static IP or DHCP reservation is recommended) |
| `BROADCAST` | Broadcast address of your network (usually `x.x.x.255`) |

### 4. Upload to the Pico

Copy `main.py` to the root of the Pico using [Thonny](https://thonny.org/) (*File > Save as > MicroPython device*). It will start automatically on every boot.

## How it works

- The bot polls the Telegram API every 5 seconds.
- Wake-on-LAN sends 3 magic packets by UDP broadcast to port 9.
- The PC is considered **on** if TCP port **3389** (Remote Desktop) accepts a connection. To use the PC status check, enable Remote Desktop on the PC and allow it through the firewall, or change the port in `pc_is_on()` to one your PC listens on.
- The watchdog timeout is 8 seconds (the Pico's maximum is about 8.3 seconds). If the script hangs, the Pico reboots.
- After 3 consecutive network failures, the Wi-Fi interface is restarted.
- Errors in sending replies or fetching updates are printed to the serial console, which helps with debugging in Thonny.

## Time zone

The time is shown for mainland Spain (UTC+1 in winter, UTC+2 in summer). To use another time zone, edit the `madrid_offset()` function.

## Troubleshooting

- **The bot does not answer:** check that `MY_ID` is your real Telegram ID and that the token is correct and between quotes.
- **Old buttons do nothing:** send `/menu` to refresh the keyboard in Telegram.
- **PC always shows as off:** make sure Remote Desktop (port 3389) is enabled, or change the port in `pc_is_on()`.
- **The PC does not wake up:** check that Wake-on-LAN is enabled in the BIOS and the network adapter, and that the MAC and broadcast address are correct.

## Security

- **Never commit your real token, Wi-Fi password or Telegram ID** to a public repository.
- If you ever expose your bot token, revoke it with `/revoke` in [@BotFather](https://t.me/BotFather).
- The bot ignores any message that does not come from the configured user ID in a private chat.
