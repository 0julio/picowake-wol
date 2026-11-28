# Telegram bot for Raspberry Pi Pico 2 W (MicroPython)
# Active watchdog, Wi-Fi reconnection and mainland Spain time (Madrid).
# Fill in the CONFIGURATION values before using it.

import network
import socket
import time
import machine
import ntptime
import json
import gc

try:
    import urequests as requests
except ImportError:
    import requests


# ================== CONFIGURATION ==================
SSID = "YOUR_WIFI_NAME"
PASSWORD = "YOUR_WIFI_PASSWORD"

TOKEN = "YOUR_BOTFATHER_TOKEN"
MY_ID = 0  # Your numeric Telegram user ID

PC_MAC = "AA-BB-CC-DD-EE-FF"
PC_IP = "192.168.1.100"
BROADCAST = "192.168.1.255"
# =====================================================

API = "https://api.telegram.org/bot" + TOKEN
POLL_INTERVAL = 5
WIFI_RETRY_SECONDS = 5
REQUEST_TIMEOUT = 5
WDT_TIMEOUT = 8000  # The Pico's maximum is ~8388 ms

# Menu labels (no emojis).
BTN_POWER_ON_PC = "Power on PC"
BTN_PING_PC = "Ping PC"
BTN_PING_PICO = "Ping Pico"

KEYBOARD = {
    "keyboard": [[BTN_POWER_ON_PC], [BTN_PING_PC, BTN_PING_PICO]],
    "resize_keyboard": True,
    "is_persistent": True,
}


wdt = machine.WDT(timeout=WDT_TIMEOUT)
wlan = network.WLAN(network.STA_IF)
temp_sensor = machine.ADC(4)

# Some MicroPython versions do not implement setdefaulttimeout.
_DEFAULT_TIMEOUT_SET = False
try:
    socket.setdefaulttimeout(REQUEST_TIMEOUT)
    _DEFAULT_TIMEOUT_SET = True
except Exception:
    pass


def feed_wdt():
    try:
        wdt.feed()
    except Exception:
        pass


def wait_ms(ms):
    end = time.ticks_add(time.ticks_ms(), ms)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        feed_wdt()
        remaining = time.ticks_diff(end, time.ticks_ms())
        time.sleep_ms(250 if remaining > 250 else remaining)


def wait_until_next_cycle(start):
    elapsed = time.ticks_diff(time.ticks_ms(), start)
    remaining = POLL_INTERVAL * 1000 - elapsed
    if remaining > 0:
        wait_ms(remaining)


def connect_wifi():
    try:
        wlan.active(True)
        if wlan.isconnected():
            return True

        try:
            wlan.connect(SSID, PASSWORD)
        except Exception:
            return False

        for _ in range(30):
            if wlan.isconnected():
                return True
            feed_wdt()
            time.sleep_ms(500)

        return wlan.isconnected()
    except Exception:
        return False


def restart_wifi():
    try:
        wlan.disconnect()
    except Exception:
        pass

    try:
        wlan.active(False)
        wait_ms(250)
        wlan.active(True)
    except Exception:
        pass

    return connect_wifi()


def sync_time():
    try:
        if not wlan.isconnected():
            return False

        feed_wdt()
        ntptime.settime()
        return True
    except Exception:
        return False


def madrid_offset(t):
    # ntptime.settime() leaves the device clock in UTC.
    utc = time.gmtime(t)
    year, month, day, hour = utc[0], utc[1], utc[2], utc[3]

    def last_sunday(calc_month):
        if calc_month in (4, 6, 9, 11):
            last_day = 30
        elif calc_month == 2:
            leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
            last_day = 29 if leap else 28
        else:
            last_day = 31

        # MicroPython uses Monday=0 and Sunday=6.
        ts = time.mktime((year, calc_month, last_day, 12, 0, 0, 0, 0))
        weekday = time.gmtime(ts)[6]
        return last_day - ((weekday + 1) % 7)

    march_sunday = last_sunday(3)
    october_sunday = last_sunday(10)

    # Mainland Spain: summer time from 01:00 UTC on the last Sunday of
    # March until 01:00 UTC on the last Sunday of October.
    summer = (
        (month > 3 and month < 10)
        or (month == 3 and (day > march_sunday or
                            (day == march_sunday and hour >= 1)))
        or (month == 10 and (day < october_sunday or
                             (day == october_sunday and hour < 1)))
    )

    return 7200 if summer else 3600


def time_text(t=None):
    try:
        if t is None:
            t = time.time()
        if t < 1700000000:
            return "not available"

        l = time.localtime(t + madrid_offset(t))
        return "%02d/%02d/%04d %02d:%02d:%02d" % (
            l[2], l[1], l[0], l[3], l[4], l[5]
        )
    except Exception:
        return "not available"


def wifi_signal_text():
    try:
        if not wlan.isconnected():
            return "not available"

        rssi = wlan.status("rssi")
        if rssi >= -60:
            quality = "good"
        elif rssi >= -70:
            quality = "fair"
        else:
            quality = "weak"

        return "%d dBm (%s)" % (rssi, quality)
    except Exception:
        return "not available"


def ip_text():
    try:
        if wlan.isconnected():
            return wlan.ifconfig()[0]
    except Exception:
        pass
    return "not available"


def memory_text():
    try:
        gc.collect()
        free = gc.mem_free()
        total = free + gc.mem_alloc()
        return "%d KB free of %d KB" % (free // 1024, total // 1024)
    except Exception:
        return "not available"


def temperature_text():
    try:
        voltage = temp_sensor.read_u16() * 3.3 / 65535
        temp = 27 - (voltage - 0.706) / 0.001721
        return "%.1f C" % temp
    except Exception:
        return "not available"


def parse_mac(mac_text):
    try:
        text = mac_text.replace(":", "-").strip()
        parts = text.split("-")
        if len(parts) != 6:
            return None

        result = []
        for part in parts:
            if len(part) != 2:
                return None
            result.append(int(part, 16))

        return bytes(result)
    except Exception:
        return None


def is_valid_ipv4(ip):
    try:
        parts = ip.split(".")
        if len(parts) != 4:
            return False

        for part in parts:
            if not part or len(part) > 3:
                return False
            value = int(part)
            if value < 0 or value > 255:
                return False

        return True
    except Exception:
        return False


def send_wol():
    mac = parse_mac(PC_MAC)
    if mac is None or not is_valid_ipv4(BROADCAST) or not wlan.isconnected():
        return False

    packet = b"\xff" * 6 + mac * 16
    s = None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

        for _ in range(3):
            feed_wdt()
            s.sendto(packet, (BROADCAST, 9))
            time.sleep_ms(200)

        return True
    except Exception:
        return False
    finally:
        if s:
            try:
                s.close()
            except Exception:
                pass


def pc_is_on():
    if not is_valid_ipv4(PC_IP) or not wlan.isconnected():
        return False

    s = None
    try:
        s = socket.socket()
        s.settimeout(1)
        s.connect((PC_IP, 3389))
        return True
    except Exception:
        return False
    finally:
        if s:
            try:
                s.close()
            except Exception:
                pass


def http_call(func, url, **kwargs):
    gc.collect()
    try:
        return func(url, timeout=REQUEST_TIMEOUT, **kwargs)
    except TypeError as error:
        message = str(error).lower()
        if "timeout" in message:
            # Compatibility with older requests versions.
            return func(url, **kwargs)
        raise


def close_response(r):
    if r:
        try:
            r.close()
        except Exception:
            pass
    gc.collect()


def http_response_ok(r):
    try:
        status = r.status_code
        return 200 <= status < 300
    except Exception:
        return True


def reply(text, keyboard=None):
    if not wlan.isconnected():
        return False

    data = {"chat_id": MY_ID, "text": text}
    if keyboard:
        data["reply_markup"] = keyboard

    r = None
    try:
        feed_wdt()
        body = json.dumps(data).encode("utf-8")
        r = http_call(
            requests.post,
            API + "/sendMessage",
            data=body,
            headers={"Content-Type": "application/json"},
        )

        if not http_response_ok(r):
            return False

        try:
            response_data = r.json()
            return (
                isinstance(response_data, dict)
                and response_data.get("ok") is True
            )
        except Exception:
            return False
    except Exception as e:
        print("reply error:", e)
        return False
    finally:
        close_response(r)


def get_updates(offset):
    if not wlan.isconnected():
        raise OSError("wifi")

    r = None
    try:
        feed_wdt()
        url = API + "/getUpdates?timeout=0&limit=100&offset=" + str(offset)
        r = http_call(requests.get, url)

        if not http_response_ok(r):
            raise OSError("http")

        data = r.json()
        if not isinstance(data, dict) or data.get("ok") is not True:
            raise ValueError("api")

        result = data.get("result", [])
        if not isinstance(result, list):
            raise ValueError("result")

        return result
    finally:
        close_response(r)


def action_power_on_pc():
    feed_wdt()
    if pc_is_on():
        reply("[i] The PC is already on 🟢")
    elif send_wol():
        reply("[+] WoL packet sent ⚡\n[i] Press Ping PC in 1-2 min.")
    else:
        reply(
            "[-] Could not send WoL. Check the PC's network configuration."
        )


def action_ping_pc():
    is_on = pc_is_on()
    if is_on:
        reply("[+] PC is on 🟢\n[i] " + time_text())
    else:
        reply("[-] PC is off or unavailable 🔴\n[i] " + time_text())


def action_ping_pico():
    reply(
        "[+] Pico is active 📡"
        + "\n[i] Time: " + time_text()
        + "\n[i] Wi-Fi signal: " + wifi_signal_text()
        + "\n[i] IP: " + ip_text()
        + "\n[i] Memory: " + memory_text()
        + "\n[i] Temperature: " + temperature_text()
    )


def action_menu():
    reply("[i] Menu", KEYBOARD)


COMMANDS = {
    "/poweron": action_power_on_pc,
    "/status": action_ping_pc,
    "/ping": action_ping_pico,
    "/start": action_menu,
    "/menu": action_menu,
}


def find_action(text):
    if not isinstance(text, str):
        return None

    # Ignore emojis in the received text; menu buttons have no emojis.
    text = "".join(
        char for char in text.lower()
        if ord(char) < 128
    )
    text = " ".join(text.strip().split())
    if not text:
        return None

    command = text.split()[0].split("@", 1)[0]
    action = COMMANDS.get(command)
    if action:
        return action

    if text == BTN_POWER_ON_PC.lower():
        return action_power_on_pc
    if text == BTN_PING_PC.lower():
        return action_ping_pc
    if text == BTN_PING_PICO.lower():
        return action_ping_pico

    return None


def is_authorized(msg):
    try:
        sender = msg.get("from", {}).get("id")
        chat = msg.get("chat", {})
        return (
            sender == MY_ID
            and chat.get("id") == MY_ID
            and chat.get("type") == "private"
        )
    except Exception:
        return False


def process_update(update):
    if not isinstance(update, dict):
        return

    msg = update.get("message")
    if not isinstance(msg, dict) or not is_authorized(msg):
        return

    action = find_action(msg.get("text"))
    if action:
        feed_wdt()
        action()


def main():
    network_failures = 0
    connect_wifi()

    try:
        if wlan.isconnected():
            sync_time()
    except Exception:
        pass

    # Starting at zero keeps pending messages.
    offset = 0

    while True:
        cycle_start = time.ticks_ms()
        feed_wdt()

        try:
            connected = wlan.isconnected()
        except Exception:
            connected = False

        if not connected:
            if connect_wifi():
                sync_time()
            wait_until_next_cycle(cycle_start)
            continue

        try:
            messages = get_updates(offset)
            network_failures = 0

            for update in messages:
                if not isinstance(update, dict):
                    continue

                update_id = update.get("update_id")
                if not isinstance(update_id, int):
                    continue

                try:
                    process_update(update)
                    offset = update_id + 1
                except Exception:
                    # The update is not acknowledged if processing fails.
                    break
        except Exception as e:
            print("getUpdates error:", e)
            network_failures += 1
            if network_failures >= 3:
                network_failures = 0
                if restart_wifi():
                    sync_time()

        wait_until_next_cycle(cycle_start)


main()
