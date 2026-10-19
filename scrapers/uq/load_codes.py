#!/usr/bin/env python3

import re
import time
import json
from typing import Iterable

import requests


BASE_SITE = "https://programs-courses.uq.edu.au"


# Manual review of engineering courses (degrees)
URLS = [
    "https://programs-courses.uq.edu.au/requirements/program/2559/2026",
    "https://programs-courses.uq.edu.au/requirements/program/2452/2026",
    "https://programs-courses.uq.edu.au/requirements/program/2455/2026",
    "https://programs-courses.uq.edu.au/requirements/program/2350/2026",
    "https://programs-courses.uq.edu.au/requirements/program/2570/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5522/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5523/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5528/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5530/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5711/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5684/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5708/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5761/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5742/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5743/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5520/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5519/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5744/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5527/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5745/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5746/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5774/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5773/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5747/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5683/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5682/2026",
    "https://programs-courses.uq.edu.au/requirements/program/5748/2026",
]

RATE_LIMIT_SECONDS = 0.2

CODE_RE = re.compile(r'"code"\s*:\s*"([A-Z]{4}\d{4})"')

PLAN_SUBTYPES = {
    "Specialisation",
    "Major",
    "Minor",
}


def fetch_html(url: str) -> str:
    response = requests.get(url, timeout=30)
    response.raise_for_status()

    time.sleep(RATE_LIMIT_SECONDS)

    return response.text


def extract_course_codes(html: str) -> set[str]:
    return set(CODE_RE.findall(html))


def extract_app_data(html: str) -> dict | None:
    marker = "window.AppData ="
    start = html.find(marker)

    if start == -1:
        return None

    start = html.find("{", start)

    if start == -1:
        return None

    depth = 0

    for index in range(start, len(html)):
        char = html[index]

        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1

            if depth == 0:
                json_text = html[start:index + 1]
                return json.loads(json_text)

    return None


def find_plan_codes(value) -> set[str]:
    codes = set()

    if isinstance(value, dict):
        if (
            value.get("type") == "Program Rqt"
            and value.get("subtype") in PLAN_SUBTYPES
            and re.fullmatch(r"[A-Z]{5,6}\d{4}", value.get("code", ""))
        ):
            codes.add(value["code"])

        for child in value.values():
            codes.update(find_plan_codes(child))

    elif isinstance(value, list):
        for child in value:
            codes.update(find_plan_codes(child))

    return codes


def extract_plan_urls(html: str, year: str = "2026") -> set[str]:
    app_data = extract_app_data(html)

    if app_data is None:
        return set()

    return {
        f"{BASE_SITE}/requirements/plan/{code}/{year}"
        for code in find_plan_codes(app_data)
    }


def collect_codes(urls: Iterable[str]) -> set[str]:
    all_codes: set[str] = set()
    all_plan_urls: set[str] = set()

    for url in urls:
        print(f"Fetching program: {url}")

        html = fetch_html(url)

        codes = extract_course_codes(html)
        plan_urls = extract_plan_urls(html)

        print(f"  Found {len(codes)} direct codes")
        print(f"  Found {len(plan_urls)} plan links")

        all_codes.update(codes)
        all_plan_urls.update(plan_urls)

    for url in sorted(all_plan_urls):
        print(f"Fetching plan: {url}")

        html = fetch_html(url)
        codes = extract_course_codes(html)

        print(f"  Found {len(codes)} codes")

        all_codes.update(codes)

    return all_codes


def main() -> None:
    codes = collect_codes(URLS)
    sorted_codes = sorted(codes)

    print("\n=== Unique Course Codes ===")

    for code in sorted_codes:
        print(code)

    print(f"\nTotal unique codes: {len(codes)}")

    with open("codes.txt", "w", encoding="utf-8") as file:
        for code in sorted_codes:
            file.write(f"{code}\n")

    print("\nSaved codes to codes.txt")


if __name__ == "__main__":
    main()