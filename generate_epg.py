import json
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, date, time, timedelta
from zoneinfo import ZoneInfo

BASE_URL = "https://www.mtv.com.lb/en"
OUTPUT_FILE = "mtv-lebanon.xml"
CHANNEL_ID = "mtv.lebanon"

BEIRUT = ZoneInfo("Asia/Beirut")

DAY_MAP = {
    6: 0,  # Monday
    7: 1,  # Tuesday
    8: 2,  # Wednesday
    9: 3,  # Thursday
    10: 4, # Friday
    11: 5, # Saturday
    12: 6, # Sunday
}


def fetch_json(url):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def parse_program_time(value):
    value = str(value).strip()
    parts = value.split(":")

    if len(parts) == 1:
        return time(int(parts[0]), 0)

    if len(parts) == 2:
        return time(int(parts[0]), int(parts[1]))

    raise ValueError(f"Invalid programme time: {value}")


def get_day_dates(days, today):
    dates = {}

    for day in days:
        day_id = day.get("Id")
        if day_id not in DAY_MAP:
            continue

        target_weekday = DAY_MAP[day_id]
        days_ahead = (target_weekday - today.weekday()) % 7

        dates[day_id] = today + timedelta(days=days_ahead)

    return dates


def get_programmes():
    now = datetime.now(BEIRUT)
    today = now.date()

    days = fetch_json(f"{BASE_URL}/api/schedule/days")
    day_dates = get_day_dates(days, today)

    programmes = []

    for day in days:
        day_id = day.get("Id")

        if day_id not in day_dates:
            continue

        entries = fetch_json(
            f"{BASE_URL}/api/schedule/days/{day_id}"
        )

        for entry in entries:
            program = entry.get("Program") or {}
            title = (program.get("Name") or "").strip()

            if not title:
                continue

            start_time = parse_program_time(entry["Time"])

            start = datetime.combine(
                day_dates[day_id],
                start_time,
                tzinfo=BEIRUT
            )

            description = (
                program.get("Description") or ""
            ).strip()

            programmes.append({
                "start": start,
                "title": title,
                "description": description,
            })

    programmes.sort(key=lambda item: item["start"])

    for index, programme in enumerate(programmes):
        if index + 1 < len(programmes):
            programme["stop"] = programmes[index + 1]["start"]
        else:
            programme["stop"] = programme["start"] + timedelta(hours=1)

    return programmes


def format_xmltv_time(value):
    return value.strftime("%Y%m%d%H%M%S %z")


def generate_xml(programmes):
    root = ET.Element("tv", {
        "generator-info-name": "My Custom MTV Lebanon EPG"
    })

    channel = ET.SubElement(root, "channel", {
        "id": CHANNEL_ID
    })

    ET.SubElement(channel, "display-name").text = "MTV Lebanon"
    ET.SubElement(channel, "display-name").text = "MTV Lebanon HD"

    for programme in programmes:
        element = ET.SubElement(root, "programme", {
            "start": format_xmltv_time(programme["start"]),
            "stop": format_xmltv_time(programme["stop"]),
            "channel": CHANNEL_ID
        })

        ET.SubElement(element, "title").text = programme["title"]

        if programme["description"]:
            ET.SubElement(element, "desc").text = programme["description"]

    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")

    tree.write(
        OUTPUT_FILE,
        encoding="UTF-8",
        xml_declaration=True
    )


def main():
    print("Fetching MTV Lebanon schedule...")

    programmes = get_programmes()

    if not programmes:
        raise RuntimeError("No programmes were returned. XML was not updated.")

    generate_xml(programmes)

    print(f"Successfully generated {OUTPUT_FILE}")
    print(f"Programmes added: {len(programmes)}")
    print(f"First programme: {programmes[0]['start']}")
    print(f"Last programme: {programmes[-1]['start']}")


if __name__ == "__main__":
    main()
