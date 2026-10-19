import csv
import json
import re
import time
from datetime import datetime
from pathlib import Path
import requests
from bs4 import BeautifulSoup, Tag


TEST_SUBJECT = "swen20003"
INPUT = "input"
OUTPUT = "output"

BASE_URL = "https://handbook.unimelb.edu.au/2026/subjects/{}/print"

RATE_LIMIT_SECONDS = 0.2

HARD_REFRESH = False

SEARCH_URL = (
    "https://handbook.unimelb.edu.au/search"
    "?types%5B%5D=subject"
    "&year=2026"
    "&subject_level_type%5B%5D=all"
    "&study_periods%5B%5D=all"
    "&area_of_study%5B%5D=all"
    "&org_unit%5B%5D=4000"
    "&campus%5B%5D=all"
    "&attendance_mode%5B%5D=all"
    "&page={}"
    "&sort=_score%7Cdesc"
)


def normalise_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")
    
def get(url: str) -> requests.Response:
    time.sleep(RATE_LIMIT_SECONDS)

    response = requests.get(url, timeout=30)
    response.raise_for_status()

    return response


def setup_environment() -> None:
    output_path = Path.cwd() / OUTPUT

    if HARD_REFRESH:
        if output_path.exists():
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path.rename(Path.cwd() / f"{OUTPUT}_{timestamp}")

        output_path.mkdir(parents=True, exist_ok=False)
        return

    output_path.mkdir(parents=True, exist_ok=True)

    data_csv_path = output_path / "data.csv"

    if data_csv_path.exists():
        data_csv_path.unlink()


def remove_external(text: str) -> str:
    text = normalise_newlines(text)

    text = re.sub(
        r"<script\b.*?</script>",
        "",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )

    text = re.sub(
        r"<link\b[^>]*\brel\b[^>]*>",
        "",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )

    return text


def parse(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")

    return {
        "code": parse_code(soup),
        "name": parse_name(soup),
        "level": parse_level(soup),
        "contact": parse_contact(soup),
        "overview": parse_overview(soup),
        "ilo": parse_ilo(soup),
        "assessment": parse_assessment(soup),
        "activities": parse_activities(soup),
    }
    

def parse_name(soup: BeautifulSoup) -> str:
    heading = soup.select_one(".header--course-and-subject__main")

    if heading is None:
        return ""

    text = heading.get_text(" ", strip=True)
    return re.sub(r"\s*\([A-Z]{4}\d{5}\)\s*$", "", text).strip()


def parse_code(soup: BeautifulSoup) -> str:
    heading = soup.select_one(".header--course-and-subject__main")

    if heading is None:
        return ""

    match = re.search(r"\(([A-Z]{4}\d{5})\)", heading.get_text(" ", strip=True))
    return match.group(1) if match else ""


def parse_level(soup: BeautifulSoup) -> dict:
    level = soup.select_one(".header--course-and-subject__details-level")

    if level is None:
        return {
            "degree": "",
            "year": "",
        }

    text = level.get_text(" ", strip=True)
    match = re.match(r"(.+?)\s+level\s+(\d+)", text, flags=re.IGNORECASE)

    if match is None:
        return {
            "degree": text.lower(),
            "year": "",
        }

    degree_text = match.group(1).lower()

    if degree_text == "graduate":
        degree_text = "postgraduate"

    return {
        "degree": degree_text,
        "year": f"level {match.group(2)}",
    }


def parse_contact(soup: BeautifulSoup) -> list[dict]:
    contact_heading = soup.find(
        lambda tag: (
            tag.name == "h2"
            and tag.get_text(strip=True).lower() == "contact information"
        )
    )

    if contact_heading is None:
        return []

    contacts = []
    current = contact_heading.find_next_sibling()

    while current is not None:
        if current.name == "h2":
            break

        if current.name == "h5":
            teaching_period = current.get_text(" ", strip=True)
            details = current.find_next_sibling(
                "div",
                class_="course__body__inner__contact_details",
            )

            people = parse_contact_people(details) if details is not None else []

            contacts.append(
                {
                    "teaching_period": teaching_period,
                    "people": people,
                }
            )

            current = details

        current = current.find_next_sibling() if current else None

    return contacts


def parse_contact_people(details: Tag) -> list[dict]:
    people = []
    current_name = ""

    for element in details.find_all(["p", "a"], recursive=True):
        if element.name == "a":
            href = element.get("href", "")

            if not href.startswith("mailto:"):
                continue

            email = element.get_text(" ", strip=True)

            people.append(
                {
                    "name": current_name,
                    "email": email,
                }
            )

            current_name = ""
            continue

        paragraph_text = element.get_text(" ", strip=True)

        if not paragraph_text:
            continue

        email_link = element.find(
            "a",
            href=lambda href: href and href.startswith("mailto:"),
        )

        if email_link is not None:
            email = email_link.get_text(" ", strip=True)
            name = paragraph_text.replace(email, "").strip()

            people.append(
                {
                    "name": name,
                    "email": email,
                }
            )

            current_name = ""
        else:
            current_name = paragraph_text

    return people


def parse_overview(soup: BeautifulSoup) -> str:
    overview_heading = soup.find(
        lambda tag: tag.name == "h2" and tag.get_text(strip=True) == "Overview"
    )

    if overview_heading is None:
        return ""

    overview_parts = []
    current = overview_heading.find_next_sibling()

    while current is not None:
        if current.name == "h2":
            break

        if isinstance(current, Tag):
            current_copy = BeautifulSoup(str(current), "html.parser")

            for excluded in current_copy.select(
                ".course__overview-box, #learning-outcomes, #generic-skills, .last-updated"
            ):
                excluded.decompose()

            text = current_copy.get_text("\n", strip=True)

            if text:
                overview_parts.append(text)

        current = current.find_next_sibling()

    return normalise_newlines("\n\n".join(overview_parts))


def parse_ilo(soup: BeautifulSoup) -> str:
    learning_outcomes = soup.select_one("#learning-outcomes")
    generic_skills = soup.select_one("#generic-skills")

    sections = []

    if learning_outcomes is not None:
        items = [li.get_text(" ", strip=True) for li in learning_outcomes.select("li")]
        sections.append("Intended Learning Outcomes\n" + "\n".join(items))

    if generic_skills is not None:
        items = [li.get_text(" ", strip=True) for li in generic_skills.select("li")]
        sections.append("Generic Skills\n" + "\n".join(items))

    return normalise_newlines("\n\n".join(sections))


def parse_assessment(soup: BeautifulSoup) -> list[dict]:
    assessment_heading = soup.find(
        lambda tag: tag.name == "h2" and tag.get_text(strip=True) == "Assessment"
    )

    if assessment_heading is None:
        return []

    assessment_table = assessment_heading.find_next(
        "table",
        class_="assessment-details",
    )

    if assessment_table is None:
        return []

    assessments = []

    for row in assessment_table.select("tbody tr"):
        cells = row.find_all("td")

        if len(cells) != 3:
            continue

        assessments.append(
            {
                "description": normalise_newlines(cells[0].get_text("\n", strip=True)),
                "timing": normalise_newlines(cells[1].get_text(" ", strip=True)),
                "percentage": normalise_newlines(cells[2].get_text(" ", strip=True)),
            }
        )

    return assessments
    
    
def parse_activities(soup: BeautifulSoup) -> list[dict]:
    dates_heading = soup.find(
        lambda tag: tag.name == "h2" and tag.get_text(strip=True) == "Dates & times"
    )

    if dates_heading is None:
        return []

    activities = []
    current = dates_heading.find_next_sibling()

    while current is not None:
        if current.name == "h2":
            break

        for item in current.select("li"):
            session_heading = item.select_one(".accordion__title")
            details_table = item.select_one("table.contact_details")

            if session_heading is None or details_table is None:
                continue

            session = session_heading.get_text(" ", strip=True)
            contact_hours = ""

            for row in details_table.select("tr"):
                cells = row.find_all(["th", "td"])

                if len(cells) != 2:
                    continue

                heading = cells[0].get_text(" ", strip=True).lower()

                if heading == "contact hours":
                    contact_hours = cells[1].get_text(" ", strip=True)
                    break

            activities.append(
                {
                    "session": session,
                    "contact_hours": normalise_newlines(contact_hours),
                }
            )

        current = current.find_next_sibling()

    return activities


def scrape(subject_code: str) -> dict:
    subject_code = subject_code.lower()
    html_output_file = Path.cwd() / OUTPUT / f"{subject_code}.html"

    if not HARD_REFRESH and html_output_file.exists():
        print(f"Using cached subject HTML: {subject_code.upper()}")
        html = html_output_file.read_text(encoding="utf-8")
    else:
        print(f"Fetching subject HTML: {subject_code.upper()}")
        url = BASE_URL.format(subject_code)

        response = get(url)
        html = remove_external(response.text)

        html_output_file.write_text(html, encoding="utf-8", newline="\n")

    return parse(html)
    
    
def scrape_list() -> list[str]:
    first_page_url = SEARCH_URL.format(1)

    response = get(first_page_url)
    soup = BeautifulSoup(response.text, "html.parser")

    total_pages = parse_total_search_pages(soup)

    subject_codes = []

    for page in range(1, total_pages + 1):
        url = SEARCH_URL.format(page)
        print(f"Page {page}: {url}")

        if page == 1:
            page_soup = soup
        else:
            response = get(url)
            page_soup = BeautifulSoup(response.text, "html.parser")

        subject_codes.extend(parse_subject_codes_from_search_page(page_soup))

    return subject_codes


def parse_total_search_pages(soup: BeautifulSoup) -> int:
    last_link = soup.select_one("span.last a")

    if last_link is None:
        return 1

    href = last_link.get("href", "")
    match = re.search(r"[?&]page=(\d+)", href)

    return int(match.group(1)) if match else 1


def parse_subject_codes_from_search_page(soup: BeautifulSoup) -> list[str]:
    subject_codes = []

    for item in soup.select("li.search-result-item[data-test-type='subject']"):
        item_text = item.get_text(" ", strip=True)

        if "Not offered in 2026" in item_text:
            continue

        link = item.select_one("a.search-result-item__anchor[href*='/2026/subjects/']")

        if link is None:
            continue

        href = link.get("href", "")
        match = re.search(r"/2026/subjects/([a-z]{4}\d{5})\b", href, re.IGNORECASE)

        if match is None:
            continue

        subject_codes.append(match.group(1).upper())

    return subject_codes


def save_csv(subjects: list[dict]) -> None:
    if not subjects:
        return

    csv_output_file = Path.cwd() / OUTPUT / "data.csv"
    fieldnames = list(subjects[0].keys())

    with csv_output_file.open("w", encoding="utf-8-sig", newline="\n") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames,
            lineterminator="\n",
        )
        writer.writeheader()

        for subject in subjects:
            row = {}

            for key, value in subject.items():
                if isinstance(value, (dict, list)):
                    row[key] = normalise_newlines(
                        json.dumps(value, ensure_ascii=False)
                    )
                else:
                    row[key] = normalise_newlines(str(value))

            writer.writerow(row)


def process() -> None:
    setup_environment()

    subject_codes = scrape_list()
    print(f"Found {len(subject_codes)} offered subjects.")

    subjects = []

    for index, subject_code in enumerate(subject_codes, start=1):
        print(f"Scraping subject {index}/{len(subject_codes)}: {subject_code}")
        subjects.append(scrape(subject_code))

    save_csv(subjects)


if __name__ == "__main__":
    process()