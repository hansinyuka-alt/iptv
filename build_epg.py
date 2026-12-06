#!/usr/bin/env python3
"""Build a small XMLTV channel list matched to the current Kodi playlist."""

import argparse
import html
import re
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

SOURCE_FILES = [
    "allente.se/allente.se_se.channels.xml",
    "freeview.co.uk/freeview.co.uk.channels.xml",
    "pluto.tv/pluto.tv_us.channels.xml",
    "plex.tv/plex.tv_us.channels.xml",
    "plex.tv/plex.tv_uk.channels.xml",
    "plex.tv/plex.tv_se.channels.xml",
    "epgshare01.online/epgshare01.online_SE1.channels.xml",
    "epgshare01.online/epgshare01.online_DISTROTV1.channels.xml",
    "epgshare01.online/epgshare01.online_PLEX1.channels.xml",
    "epgshare01.online/epgshare01.online_US1.channels.xml",
    "epgshare01.online/epgshare01.online_UK1.channels.xml",
    "epgshare01.online/epgshare01.online_DK1.channels.xml",
    "epgshare01.online/epgshare01.online_NZ1.channels.xml",
    "epgshare01.online/epgshare01.online_FI1.channels.xml",
    "epgshare01.online/epgshare01.online_RALLY_TV1.channels.xml",
    "tv24.se/tv24.se.channels.xml",
    "tv.nu/tv.nu.channels.xml",
    "tvguide.com/tvguide.com.channels.xml",
    "tvpassport.com/tvpassport.com.channels.xml",
    "xumo.tv/xumo.tv.channels.xml",
]

# Deliberate, one-to-one matches for provider labels that differ from listings.
ALIASES = {
    "svt1": ("allente.se", "20001"),
    "svt2": ("allente.se", "20002"),
    "svt barn": ("allente.se", "20010"),
    "atg live": ("allente.se", "20104"),
    "cnbc europe": ("allente.se", "50082"),
    "bloomberg television": ("allente.se", "50027"),
}

ALLOWED_LANGUAGES = {"en", "sv", "se"}


def normalize(value: str) -> str:
    value = html.unescape(value or "").casefold()
    value = unicodedata.normalize("NFKD", value)
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def read_playlist(path: Path):
    channels = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.startswith("#EXTINF"):
            continue
        id_match = re.search(r'tvg-id="([^"]*)"', line)
        if not id_match or not id_match.group(1).strip():
            continue
        name = line.split(",", 1)[-1].strip()
        channels.append({"id": id_match.group(1).strip(), "name": name})
    return channels


def read_sources(source_root: Path):
    sources = []
    for relative_path in SOURCE_FILES:
        path = source_root / relative_path
        if not path.exists():
            print(f"Sourcefil saknas, hoppar över: {relative_path}")
            continue

        root = ET.parse(path).getroot()
        for item in root.findall("channel"):
            site = item.get("site", "")
            site_id = item.get("site_id", "")
            lang = item.get("lang", "en").lower()
            name = "".join(item.itertext()).strip()
            if not site or not site_id or not name:
                continue
            if lang not in ALLOWED_LANGUAGES:
                continue
            sources.append({
                "site": site,
                "site_id": site_id,
                "lang": lang,
                "xmltv_id": item.get("xmltv_id", "").strip(),
                "name": name,
            })
    return sources


def build(playlist_path: Path, source_root: Path, output_path: Path):
    playlist = read_playlist(playlist_path)
    sources = read_sources(source_root)

    by_source_key = {(s["site"], s["site_id"]): s for s in sources}
    matched = []
    used_ids = set()
    used_source_keys = set()

    def available(source):
        return (source["site"], source["site_id"]) not in used_source_keys

    for channel in playlist:
        channel_id = channel["id"]
        channel_name = channel["name"]
        key = normalize(channel_name)

        # First use an exact tvg-id match.
        candidate = next(
            (s for s in sources
             if s["xmltv_id"] == channel_id and available(s)),
            None,
        )

        # Then apply only explicit, reviewed aliases.
        if candidate is None and key in ALIASES:
            candidate = by_source_key.get(ALIASES[key])
            if candidate is not None and not available(candidate):
                candidate = None

        # Finally use exact channel-name matches, never fuzzy guesses.
        if candidate is None:
            candidate = next(
                (s for s in sources
                 if normalize(s["name"]) == key and available(s)),
                None,
            )

        if candidate is None or channel_id in used_ids:
            continue

        matched.append((channel, candidate))
        used_ids.add(channel_id)
        used_source_keys.add((candidate["site"], candidate["site_id"]))

    root = ET.Element("channels")
    for channel, source in matched:
        item = ET.SubElement(root, "channel", {
            "site": source["site"],
            "site_id": source["site_id"],
            "lang": source["lang"],
            # Publish the exact ID used by our M3U so Kodi can match it.
            "xmltv_id": channel["id"],
        })
        item.text = channel["name"]

    ET.indent(root, space="  ")
    output_path.write_bytes(
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        + ET.tostring(root, encoding="utf-8")
        + b"\n"
    )

    unmatched = [c["name"] for c in playlist if c["id"] not in used_ids]
    print(f"Kanaler i spellistan: {len(playlist)}")
    print(f"Kanaler med EPG-källa: {len(matched)}")
    print(f"Kanaler utan hittad EPG-källa: {len(unmatched)}")
    if unmatched:
        print("Exempel utan EPG (för senare kartläggning):")
        for name in unmatched[:50]:
            print(f" - {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--playlist", default="combined.m3u")
    parser.add_argument("--source-root", default="epg-src/sites")
    parser.add_argument("--output", default="epg.channels.xml")
    args = parser.parse_args()
    build(Path(args.playlist), Path(args.source_root), Path(args.output))
