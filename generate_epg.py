import copy
import gzip
import json
import os
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

BASE_URL = "https://www.mtv.com.lb/en"
CARACOL_URL = "https://raw.githubusercontent.com/matthuisman/i.mjh.nz/master/Roku/all.xml.gz"
OUTPUT_FILE = "mtv-lebanon.xml"
MTV_CHANNEL_ID = "mtv.lebanon"
CARACOL_CHANNEL_ID = "c5c6a54fbd0328b108453e2537b7eee1"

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


def fetch_bytes(url):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )

    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def fetch_json(url):
    return json.loads(fetch_bytes(url).decode("utf-8"))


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


def get_mtv_programmes():
    now = datetime.now(BEIRUT)
    today = now.date()

    days = fetch_json(f"{BASE_URL}/api/schedule/days")
    day_dates = get_day_dates(days, today)
    programmes = []

    for day in days:
        day_id = day.get("Id")
        if day_id not in day_dates:
            continue

        entries = fetch_json(f"{BASE_URL}/api/schedule/days/{day_id}")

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
            description = (program.get("Description") or "").strip()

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


def build_mtv_channel(root):
    channel = ET.SubElement(root, "channel", {"id": MTV_CHANNEL_ID})
    ET.SubElement(channel, "display-name").text = "MTV Lebanon"
    ET.SubElement(channel, "display-name").text = "MTV Lebanon HD"


def build_mtv_elements(root, programmes):
    for programme in programmes:
        element = ET.SubElement(root, "programme", {
            "start": format_xmltv_time(programme["start"]),
            "stop": format_xmltv_time(programme["stop"]),
            "channel": MTV_CHANNEL_ID
        })
        ET.SubElement(element, "title").text = programme["title"]

        if programme["description"]:
            ET.SubElement(element, "desc").text = programme["description"]


def fetch_caracol_elements():
    print("Fetching Caracol Mix schedule...")
    payload = fetch_bytes(CARACOL_URL)

    if payload[:2] == b"\x1f\x8b":
        payload = gzip.decompress(payload)

    source_root = ET.fromstring(payload)

    channel = next(
        (
            item for item in source_root.findall("channel")
            if item.get("id") == CARACOL_CHANNEL_ID
        ),
        None
    )

    programmes = [
        item for item in source_root.findall("programme")
        if item.get("channel") == CARACOL_CHANNEL_ID
    ]

    if channel is None:
        raise RuntimeError(
            f"Caracol Mix channel {CARACOL_CHANNEL_ID} was not found in the source."
        )

    if not programmes:
        raise RuntimeError("No Caracol Mix programmes were returned.")

    return copy.deepcopy(channel), [copy.deepcopy(item) for item in programmes]


def write_combined_xml(mtv_programmes, caracol_channel, caracol_programmes):
    root = ET.Element("tv", {
        "generator-info-name": "My Custom MTV Lebanon and Caracol Mix EPG"
    })

    # Declare every channel before writing any programme entries.
    build_mtv_channel(root)
    root.append(caracol_channel)

    # Preserve the existing MTV and Caracol programme data unchanged.
    build_mtv_elements(root, mtv_programmes)

    for programme in caracol_programmes:
        root.append(programme)

    channel_ids = {item.get("id") for item in root.findall("channel")}
    programme_ids = {item.get("channel") for item in root.findall("programme")}

    if channel_ids != {MTV_CHANNEL_ID, CARACOL_CHANNEL_ID}:
        raise RuntimeError(f"Unexpected channel IDs in output: {channel_ids}")

    if not programme_ids.issubset(channel_ids):
        raise RuntimeError("A programme refers to a channel missing from the output.")

    for channel_id in (MTV_CHANNEL_ID, CARACOL_CHANNEL_ID):
        if not any(item.get("channel") == channel_id for item in root.findall("programme")):
            raise RuntimeError(f"No programmes found for channel {channel_id}.")

    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")

    output_dir = os.path.dirname(os.path.abspath(OUTPUT_FILE))
    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=output_dir,
            prefix=".epg-",
            suffix=".tmp",
            delete=False
        ) as temp_file:
            temp_path = temp_file.name
            tree.write(temp_file, encoding="UTF-8", xml_declaration=True)

        os.replace(temp_path, OUTPUT_FILE)
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def main():
    print("Fetching MTV Lebanon schedule...")
    mtv_programmes = get_mtv_programmes()

    if not mtv_programmes:
        raise RuntimeError("No MTV Lebanon programmes were returned. XML was not updated.")

    caracol_channel, caracol_programmes = fetch_caracol_elements()

    write_combined_xml(
        mtv_programmes,
        caracol_channel,
        caracol_programmes
    )

    print(f"Successfully generated {OUTPUT_FILE}")
    print(f"MTV Lebanon programmes: {len(mtv_programmes)}")
    print(f"Caracol Mix programmes: {len(caracol_programmes)}")
    print(f"MTV first programme: {mtv_programmes[0]['start']}")
    print(f"MTV last programme: {mtv_programmes[-1]['start']}")


if __name__ == "__main__":
    main()
