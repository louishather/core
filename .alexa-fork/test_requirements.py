"""Print the requirements_all.txt lines needed to run tests/components/alexa.

requirements_all.txt is enormous; the Alexa tests only import a handful of
integrations, so install just their requirements.
"""

from pathlib import Path
import re
import sys

COMPONENTS = {
    "alarm_control_panel",
    "alexa",
    "api",
    "assist_pipeline",
    "auth",
    "automation",
    "backup",
    "binary_sensor",
    "bluetooth",
    "button",
    "camera",
    "climate",
    "cloud",
    "config",
    "conversation",
    "cover",
    "dhcp",
    "event",
    "fan",
    "ffmpeg",
    "frontend",
    "group",
    "hassio",
    "homeassistant",
    "http",
    "humidifier",
    "image_processing",
    "input_button",
    "input_number",
    "input_select",
    "intent",
    "light",
    "lock",
    "logbook",
    "media_player",
    "media_source",
    "network",
    "number",
    "onboarding",
    "person",
    "recorder",
    "remote",
    "scene",
    "script",
    "select",
    "sensor",
    "ssdp",
    "stream",
    "stt",
    "switch",
    "timer",
    "todo",
    "tts",
    "usb",
    "vacuum",
    "valve",
    "water_heater",
    "websocket_api",
    "zeroconf",
    "zone",
}

wanted, current = set(), set()
with Path("requirements_all.txt").open(encoding="utf-8") as f:
    for raw in f:
        line = raw.strip()
        if m := re.match(r"# homeassistant\.components\.([a-z0-9_]+)$", line):
            current.add(m.group(1))
        elif not line:
            current = set()
        elif not line.startswith(("#", "-")):
            if current & COMPONENTS:
                wanted.add(line)
            current = set()

sys.stdout.write("\n".join(sorted(wanted)) + "\n")
