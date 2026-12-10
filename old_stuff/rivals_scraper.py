"""
Scrape hero stats from rivalsmeta.com into a single CSV.

URL pattern:  https://rivalsmeta.com/characters?rank=<1-8>&season=<1-21>

Install:
    pip install requests beautifulsoup4

Usage:
    python rivals_scraper.py                         # all ranks 1-8, seasons 1-21
    python rivals_scraper.py --seasons 4 --ranks 1   # just one combination
    python rivals_scraper.py --seasons 1-5 --ranks 3,4,5
    python rivals_scraper.py --skip-empty            # drop heroes with 0 matches
    python rivals_scraper.py -o my_data.csv --delay 2
"""
from __future__ import annotations
import argparse

import csv
import re
import sys
import time

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://rivalsmeta.com/characters"
ROLES = {"Vanguard", "Duelist", "Strategist"}
HEADERS = {"User-Agent": "is310-course-scraper/1.0 (student project; sjohn241@illinois.edu)"}

# CSV header (in output order) -> key in the scraped row dict
CSV_COLUMNS = {
    "Hero": "hero",
    "Tier": "tier",
    "Win Rate": "win_rate",
    "Pick Rate": "pick_rate",
    "Ban Rate": "ban_rate",
    "Matches": "matches",
    "Season": "season",
    "Rank": "rank",
}


def write_csv(rows: list[dict], path: str) -> int:
    """Write scraped rows to a new CSV using the CSV_COLUMNS headers.

    Overwrites any existing file at `path`. Returns the number of rows written.
    """
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(CSV_COLUMNS.keys())
        for row in rows:
            writer.writerow([row.get(key, "") for key in CSV_COLUMNS.values()])
    return len(rows)


def parse_range(text: str) -> list[int]:
    """Parse '1-5', '3,4,8', or '4' into a list of ints."""
    result = []
    for part in text.split(","):
        part = part.strip()
        if "-" in part:
            lo, hi = part.split("-", 1)
            result.extend(range(int(lo), int(hi) + 1))
        elif part:
            result.append(int(part))
    return result


def to_float(text: str) -> float | None:
    """'56.83%' -> 56.83"""
    try:
        return float(text.replace("%", "").replace(",", "").strip())
    except ValueError:
        return None


def to_int(text: str) -> int | None:
    """'318,190' -> 318190"""
    try:
        return int(text.replace(",", "").strip())
    except ValueError:
        return None


def fetch(session: requests.Session, rank: int, season: int, retries: int = 3) -> str | None:
    """GET a page with simple retry/backoff. Returns HTML or None."""
    params = {"rank": rank, "season": season}
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(BASE_URL, params=params, headers=HEADERS, timeout=30)
            if resp.status_code == 200:
                return resp.text
            if resp.status_code in (429, 500, 502, 503, 504):
                wait = 2 ** attempt
                print(f"  HTTP {resp.status_code}, retrying in {wait}s...", file=sys.stderr)
                time.sleep(wait)
                continue
            print(f"  HTTP {resp.status_code} for rank={rank} season={season}", file=sys.stderr)
            return None
        except requests.RequestException as exc:
            wait = 2 ** attempt
            print(f"  Request error ({exc}), retrying in {wait}s...", file=sys.stderr)
            time.sleep(wait)
    return None


def parse_page(html: str, rank: int, season: int) -> list[dict]:
    """Extract hero rows from the stats table."""
    soup = BeautifulSoup(html, "html.parser")
    rows = []

    for tr in soup.select("table tbody tr"):
        cells = tr.find_all("td")
        if len(cells) < 7:
            continue

        link = cells[1].find("a", href=True)
        if not link:
            continue

        slug = link["href"].rstrip("/").split("/")[-1]
        strings = list(link.stripped_strings)

        # The cell repeats the hero name (image alt text etc.) and ends with the role.
        role = strings[-1] if strings and strings[-1] in ROLES else ""
        name = strings[0] if strings else slug.replace("-", " ").title()
        if name in ROLES:  # fallback if the markup differs from expected
            name = slug.replace("-", " ").title()

        rows.append({
            "season": season,
            "rank": rank,
            "position": to_int(cells[0].get_text(strip=True)),
            "hero": name,
            "slug": slug,
            "role": role,
            "tier": cells[2].get_text(strip=True),
            "win_rate": to_float(cells[3].get_text(strip=True)),
            "pick_rate": to_float(cells[4].get_text(strip=True)),
            "ban_rate": to_float(cells[5].get_text(strip=True)),
            "matches": to_int(cells[6].get_text(strip=True)),
        })
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description="Scrape rivalsmeta.com hero stats to CSV")
    ap.add_argument("--ranks", default="1-8", help="e.g. 1-8 or 3,4,5 (default: 1-8)")
    ap.add_argument("--seasons", default="1-21", help="e.g. 1-21 or 4 (default: 1-21)")
    ap.add_argument("-o", "--output", default="rivals_stats.csv", help="output CSV path")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between requests (default: 1)")
    ap.add_argument("--skip-empty", action="store_true", help="drop rows with 0 matches")
    args = ap.parse_args()

    ranks = parse_range(args.ranks)
    seasons = parse_range(args.seasons)
    total = len(ranks) * len(seasons)

    session = requests.Session()
    all_rows: list[dict] = []
    done = 0

    for season in seasons:
        for rank in ranks:
            done += 1
            print(f"[{done}/{total}] season={season} rank={rank}")
            html = fetch(session, rank, season)
            if html is None:
                print("  skipped (failed to fetch)", file=sys.stderr)
            else:
                rows = parse_page(html, rank, season)
                if args.skip_empty:
                    rows = [r for r in rows if r["matches"]]
                print(f"  {len(rows)} rows")
                all_rows.extend(rows)
            time.sleep(args.delay)

    count = write_csv(all_rows, args.output)
    print(f"\nDone. Wrote {count} rows to {args.output}")


if __name__ == "__main__":
    main()