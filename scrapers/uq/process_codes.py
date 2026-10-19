import json
import os
import re
import time
from urllib.parse import urlparse

import pandas as pd
import requests
from bs4 import BeautifulSoup


BASE_URL = "https://programs-courses.uq.edu.au/course.html?course_code={code}"
RATE_LIMITER = 0.2
OUTPUT_DIR = "output"

# Temporary filter for 'engineering' subjects based on owning dept
VALID_COORDINATING_UNITS = {
    "Architecture, Design and Planning School",
    "Chemical Engineering School",
    "Civil Engineering School",
    "Elec Engineering & Comp Science School",
    "Mech & Mine Engineering School",
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}


def get_html(url, label):
    time.sleep(RATE_LIMITER)

    try:
        response = requests.get(
            url,
            headers=HEADERS,
            timeout=30,
            allow_redirects=True,
        )
        response.raise_for_status()

        if response.url != url:
            print(f"Redirected {label}: {url} -> {response.url}")

        return response.text

    except requests.exceptions.HTTPError as error:
        status_code = error.response.status_code
        print(f"[HTTP ERROR] {label} -> {status_code} : {url}")
        return None

    except requests.exceptions.RequestException as error:
        print(f"[REQUEST ERROR] {label} -> {error}")
        return None


def find_cached_outline_file(code):
    if not os.path.exists(OUTPUT_DIR):
        return None

    for filename in os.listdir(OUTPUT_DIR):
        if filename.startswith(code) and filename.endswith(".html"):
            return os.path.join(OUTPUT_DIR, filename)

    return None


def load_cached_html(path):
    with open(path, "r", encoding="utf-8") as file:
        return file.read()


def normalise_text(text):
    if text is None:
        return None

    return text.replace("\xa0", " ").strip()


def clean_text(element):
    if element is None:
        return None

    text = element.get_text("\n", strip=True)
    return normalise_text(text)


def get_definition_value(soup, label):
    for term in soup.select("dt"):
        term_text = normalise_text(term.get_text(" ", strip=True))

        if term_text.lower() == label.lower():
            value = term.find_next_sibling("dd")
            return normalise_text(value.get_text(" ", strip=True)) if value else None

    return None


def get_dl_value(container, label):
    for term in container.select("dt"):
        term_text = normalise_text(term.get_text(" ", strip=True))

        if term_text.lower() == label.lower():
            value = term.find_next_sibling("dd")
            return clean_text(value) if value else None

    return None


def parse_name(soup):
    heading = soup.select_one(".hero--course-profile h1")

    if heading is None:
        return None

    text = normalise_text(heading.get_text(" ", strip=True))

    match = re.match(r"^(.+?)\s*\([A-Z]{4}\d{4}\)$", text)

    if match:
        return match.group(1)

    return text


def parse_level(soup):
    return get_definition_value(soup, "Study level")


def parse_coordinator(soup):
    card = soup.select_one("#course-contact article.contact-card--standout")

    if card is None:
        return None

    name = card.select_one(".contact-card__name")

    if name is None:
        return None

    return normalise_text(name.get_text(" ", strip=True))


def parse_coordinator_email(soup):
    card = soup.select_one("#course-contact article.contact-card--standout")

    if card is None:
        return None

    email = card.select_one(".contact-card__email a")

    if email is None:
        return None

    return normalise_text(email.get_text(" ", strip=True))


def parse_teaching_period(soup):
    return get_definition_value(soup, "Study period")


def parse_coordinating_unit(soup):
    return get_definition_value(soup, "Coordinating unit")


def parse_overview(soup):
    section = soup.select_one("#course-overview--section")

    if section is None:
        return None

    paragraphs = section.find_all("p", recursive=False)

    return "\n\n".join(
        normalise_text(paragraph.get_text(" ", strip=True))
        for paragraph in paragraphs
    )


def parse_ilo(soup):
    wrapper = soup.select_one("#learning-outcomes .learning-outcome-wrapper")

    if wrapper is None:
        return None

    parts = list(wrapper.stripped_strings)
    outcomes = []
    index = 0

    while index < len(parts):
        match = re.fullmatch(r"LO(\d+)\.?", parts[index])

        if match and index + 1 < len(parts):
            outcomes.append(
                f"LO{match.group(1)}: {normalise_text(parts[index + 1])}"
            )
            index += 2
        else:
            index += 1

    return "\n".join(outcomes)


def get_assessment_description(heading):
    task_heading = heading.find_next(
        lambda tag: tag.name == "h4"
        and normalise_text(tag.get_text(" ", strip=True)).lower()
        == "task description"
    )

    if task_heading is None:
        return None

    description = task_heading.find_next_sibling(
        "div",
        class_="collapsible--text",
    )

    if description is None:
        return None

    for button in description.select("button"):
        button.decompose()

    paragraphs = [
        normalise_text(paragraph.get_text(" ", strip=True))
        for paragraph in description.find_all("p")
        if normalise_text(paragraph.get_text(" ", strip=True))
    ]

    return "\n\n".join(paragraphs)


def parse_assessments(soup):
    assessment_section = soup.select_one("#assessment-details")

    if assessment_section is None:
        return []

    assessments = []

    for heading in assessment_section.select("h3[id^='assessment-detail-']"):
        details = heading.find_next(
            "dl",
            class_="dl-course-profile",
        )

        assessment = {
            "Name": normalise_text(heading.get_text(" ", strip=True)),
            "Type": get_dl_value(details, "Category") if details else None,
            "Weight": get_dl_value(details, "Weight") if details else None,
            "Description": get_assessment_description(heading),
        }

        assessments.append(assessment)

    return assessments


def parse_activity_topic(topic_cell):
    strong = topic_cell.find("strong")

    if strong is None:
        return clean_text(topic_cell)

    strong_text = normalise_text(strong.get_text(" ", strip=True))

    strong.extract()

    remainder = clean_text(topic_cell)

    if remainder:
        return f"{strong_text} | {remainder}"

    return strong_text


def parse_activities(soup):
    section = soup.select_one("#learning-activities")

    if section is None:
        return []

    activities = []

    for row in section.select("tbody tr"):
        activity_cell = row.select_one('td[data-title="Activity type"]')
        topic_cell = row.select_one('td[data-title="Topic"]')

        if topic_cell is None or not clean_text(topic_cell):
            print("[NO TOPIC FOUND] Skipping learning activity row")
            continue

        activity_type = clean_text(activity_cell) if activity_cell else None
        topic = parse_activity_topic(topic_cell)

        if activity_type:
            activities.append(f"[{activity_type}] {topic}")
        else:
            activities.append(topic)

    return activities


def parse_outline(code, html):
    soup = BeautifulSoup(html, "html.parser")

    return {
        "code": code,
        "name": parse_name(soup),
        "level": parse_level(soup),
        "coordinator": parse_coordinator(soup),
        "coordinator email": parse_coordinator_email(soup),
        "teaching period": parse_teaching_period(soup),
        "coordinating unit": parse_coordinating_unit(soup),
        "overview": parse_overview(soup),
        "ILO": parse_ilo(soup),
        "Assessments": parse_assessments(soup),
        "activities": parse_activities(soup),
    }


def load_base_page(code):
    url = BASE_URL.format(code=code)
    html = get_html(url, code)

    if html is None:
        return None

    soup = BeautifulSoup(html, "html.parser")

    link = soup.select_one(
        "#course-archived-offerings "
        "tbody tr:first-child "
        "td.course-offering-profile "
        "a.profile-available"
    )

    if not link or not link.has_attr("href"):
        print(f"[NO PROFILE FOUND] {code}")
        return None

    target_url = link["href"]
    print(f"Found outline URL for {code}: {target_url}")

    return target_url


def load_outline_page(code, url):
    html = get_html(url, url)

    if html is None:
        return None

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    path = urlparse(url).path
    filename = path.rstrip("/").split("/")[-1] + ".html"
    output_path = os.path.join(OUTPUT_DIR, filename)

    with open(output_path, "w", encoding="utf-8") as file:
        file.write(html)

    print(f"Saved outline page to {output_path}")

    return parse_outline(code, html)


def process_code(code):
    cached_file = find_cached_outline_file(code)

    if cached_file is not None:
        print(f"Using cached outline for {code}: {cached_file}")
        html = load_cached_html(cached_file)
        row = parse_outline(code, html)
    else:
        target_url = load_base_page(code)

        if target_url is None:
            return None

        row = load_outline_page(code, target_url)

        if row is None:
            return None

    coordinating_unit = row.get("coordinating unit")

    if coordinating_unit not in VALID_COORDINATING_UNITS:
        print(f"[SKIP] {code} -> {coordinating_unit}")
        return None

    print(f"[KEEP] {code} -> {coordinating_unit}")

    return row


def build_dataframe(codes):
    rows = []

    for code in codes:
        row = process_code(code)

        if row is not None:
            rows.append(row)

    return pd.DataFrame(rows)


def save_csv(dataframe, filename="data.csv"):
    output_path = os.path.join(OUTPUT_DIR, filename)

    csv_dataframe = dataframe.copy()

    nested_columns = [
        "Assessments",
        "activities",
    ]

    for column in nested_columns:
        if column in csv_dataframe.columns:
            csv_dataframe[column] = csv_dataframe[column].apply(
                lambda value: json.dumps(value, ensure_ascii=False)
            )

    csv_dataframe.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig",
    )

    print(f"Saved dataframe to {output_path}")


def load_code_list(filename="codes.txt"):
    with open(filename, "r", encoding="utf-8") as file:
        return [
            line.strip()
            for line in file
            if line.strip()
        ]


def process():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    codes = load_code_list()

    print(f"Loaded {len(codes)} course codes")

    dataframe = build_dataframe(codes)

    print(f"DataFrame shape: {dataframe.shape}")

    save_csv(dataframe)


if __name__ == "__main__":
    process()