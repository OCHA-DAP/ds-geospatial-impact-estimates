"""The decision records in docs/decisions follow the repo's template (docs/decisions/template.md):
front matter with a valid status and date, a title, the template's required sections, one
number per record, and links and mentions of other records that resolve. Reading only."""

import re
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "docs" / "decisions"
NAME = re.compile(r"^(\d{4})-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
SUCCESSOR = r"(\[ADR-\d{4}\]\([^)]+\)|ADR-\d{4})"  # "ADR-0015", or a link to it
STATUSES = r"proposed|accepted|rejected|deprecated|superseded by " + SUCCESSOR
STATUS = re.compile(r'^"?(' + STATUSES + r')"?$')
DATE = re.compile(r'^"?\d{4}-\d{2}-\d{2}"?$')
REQUIRED = ("context and problem statement", "considered options", "decision outcome")
# Numbers of records kept out of this public repository on purpose (.gitignore)
KEPT_OUT = {"0024"}
RECORDS = sorted(p for p in FOLDER.glob("*.md") if p.name != "template.md")


def _front(text: str) -> tuple[dict[str, str], list[str]]:
    """The front matter as {key: value}, and the lines after it."""
    lines = text.split("\n")
    if lines[0] != "---" or "---" not in lines[1:]:
        return {}, lines
    end = lines[1:].index("---") + 1
    pairs = (line.split(":", 1) for line in lines[1:end] if ":" in line)
    return {k.strip(): v.strip() for k, v in pairs}, lines[end + 1 :]


def test_every_record_has_valid_front_matter_a_title_and_the_required_sections():
    problems = []
    for path in RECORDS:
        if not NAME.match(path.name):
            problems.append(f"{path.name}: the name is not NNNN-lowercase-words.md")
            continue
        front, body = _front(path.read_text())
        if not front:
            problems.append(f"{path.name}: no front matter")
            continue
        if not STATUS.match(front.get("status", "")):
            problems.append(f"{path.name}: status {front.get('status')!r} is not a template status")
        if not DATE.match(front.get("date", "")):
            problems.append(f"{path.name}: date {front.get('date')!r} is not YYYY-MM-DD")
        if "deciders" not in front:
            problems.append(f"{path.name}: no deciders")
        first = next((line for line in body if line.strip()), "")
        if not first.startswith("# "):
            problems.append(f"{path.name}: the first line after the front matter is not a title")
        headings = [line[3:].strip().lower() for line in body if line.startswith("## ")]
        for section in REQUIRED:
            if not any(h.startswith(section) for h in headings):
                problems.append(f"{path.name}: no '## {section}' section")
    assert problems == []


def test_each_number_is_used_by_one_record():
    numbers: dict[str, list[str]] = {}
    for path in RECORDS:
        numbers.setdefault(path.name[:4], []).append(path.name)
    assert {n: names for n, names in numbers.items() if len(names) > 1} == {}


def test_links_and_mentions_of_other_records_resolve():
    known = {path.name[:4] for path in RECORDS} | KEPT_OUT
    problems = []
    for path in RECORDS:
        text = path.read_text()
        for target in re.findall(r"\]\(([^)\s]+)\)", text):
            if re.match(r"^(https?:|mailto:|#)", target):
                continue
            if not (FOLDER / target.split("#", 1)[0]).exists():
                problems.append(f"{path.name}: link to {target} does not resolve")
        for number in set(re.findall(r"ADR-(\d{4})", text)):
            if number not in known:
                problems.append(f"{path.name}: mentions ADR-{number}, which is not a record here")
        front, _ = _front(text)
        for key in ("supersedes", "superseded-by", "amends"):
            if key in front and not (FOLDER / f"{front[key]}.md").exists():
                problems.append(f"{path.name}: {key} {front[key]}, which is not a record here")
    assert problems == []


def test_a_superseded_record_names_its_successor_and_the_successor_names_it():
    problems = []
    for path in RECORDS:
        front, _ = _front(path.read_text())
        status = front.get("status", "").strip('"')
        if not status.startswith("superseded by"):
            continue
        number = re.search(r"ADR-(\d{4})", status).group(1)
        successors = [p for p in RECORDS if p.name.startswith(number)]
        if not successors:
            problems.append(f"{path.name}: superseded by ADR-{number}, which is not a record here")
        elif path.name[:4] not in successors[0].read_text():
            problems.append(f"{path.name}: {successors[0].name} does not mention it")
    assert problems == []
