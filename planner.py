"""Plan a small course dependency graph; all sample data is synthetic."""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from typing import Iterable, Mapping

ID_PATTERN = re.compile(r"[A-Z][A-Z0-9_-]{0,19}\Z")
MAX_COURSES = 1000


@dataclass(frozen=True)
class Course:
    id: str
    title: str
    prerequisites: tuple[str, ...] = ()


def validate_catalog(courses: Mapping[str, Course]) -> None:
    if not 1 <= len(courses) <= MAX_COURSES:
        raise ValueError("catalog must contain 1 to 1000 courses")
    children: dict[str, list[str]] = {code: [] for code in courses}
    indegree: dict[str, int] = {}
    for code, course in courses.items():
        if not isinstance(code, str) or ID_PATTERN.fullmatch(code) is None:
            raise ValueError(f"invalid course ID: {code!r}")
        if not isinstance(course, Course) or course.id != code:
            raise ValueError("catalog keys must match Course IDs")
        if not isinstance(course.title, str) or not 1 <= len(course.title.strip()) <= 100:
            raise ValueError(f"{code}: title must contain 1 to 100 characters")
        if any(ord(c) < 32 or ord(c) == 127 for c in course.title):
            raise ValueError(f"{code}: title cannot contain control characters")
        prerequisites = course.prerequisites
        if not isinstance(prerequisites, tuple) or any(not isinstance(p, str) for p in prerequisites):
            raise ValueError(f"{code}: prerequisites must be a tuple of course IDs")
        if len(set(prerequisites)) != len(prerequisites):
            raise ValueError(f"{code}: duplicate prerequisite")
        for prerequisite in prerequisites:
            if prerequisite not in courses:
                raise ValueError(f"{code}: unknown prerequisite {prerequisite!r}")
            if prerequisite == code:
                raise ValueError(f"{code}: cannot require itself")
            children[prerequisite].append(code)
        indegree[code] = len(prerequisites)
    queue = [code for code, degree in indegree.items() if degree == 0]
    index = 0
    while index < len(queue):
        code = queue[index]
        index += 1
        for child in children[code]:
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    if len(queue) != len(courses):
        blocked = ", ".join(sorted(code for code, degree in indegree.items() if degree)[:5])
        raise ValueError(f"catalog contains a prerequisite cycle (blocked: {blocked})")


def load_catalog(path: str | Path) -> dict[str, Course]:
    courses: dict[str, Course] = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        if reader.fieldnames != ["id", "title", "prerequisites"]:
            raise ValueError("CSV headers must be exactly: id,title,prerequisites")
        try:
            for row in reader:
                if len(courses) >= MAX_COURSES:
                    raise ValueError("catalog cannot exceed 1000 rows")
                if None in row or any(value is None for value in row.values()):
                    raise ValueError(f"CSV row ending at line {reader.line_num} must have three fields")
                code, title, raw = (row[key].strip() for key in ("id", "title", "prerequisites"))
                if code in courses:
                    raise ValueError(f"duplicate course ID: {code!r}")
                prerequisites = tuple(piece.strip() for piece in raw.split(";")) if raw else ()
                if any(not p for p in prerequisites):
                    raise ValueError(f"{code}: empty prerequisite ID")
                courses[code] = Course(code, title, prerequisites)
        except csv.Error as error:
            raise ValueError(f"invalid CSV near line {reader.line_num}: {error}") from error
    validate_catalog(courses)
    return courses


def _selection(values: Iterable[str], courses: Mapping[str, Course], label: str) -> set[str]:
    if isinstance(values, (str, bytes)):
        raise ValueError(f"{label} must be an iterable of course IDs, not a string")
    selected: set[str] = set()
    for code in values:
        if not isinstance(code, str) or code not in courses:
            raise ValueError(f"unknown {label} ID: {code!r}")
        if code in selected:
            raise ValueError(f"duplicate {label} ID: {code}")
        selected.add(code)
    return selected


def plan_terms(courses: Mapping[str, Course], goals: Iterable[str],
               completed: Iterable[str] = (), max_per_term: int = 3) -> list[list[str]]:
    """Greedily take sorted eligible IDs each term; this is not an optimizer."""
    validate_catalog(courses)
    if type(max_per_term) is not int or not 1 <= max_per_term <= 10:
        raise ValueError("max_per_term must be an integer from 1 to 10")
    targets = _selection(goals, courses, "goal")
    if not targets:
        raise ValueError("at least one goal is required")
    done = _selection(completed, courses, "completed")
    needed: set[str] = set()
    stack = list(targets)
    while stack:
        code = stack.pop()
        if code in done or code in needed:
            continue
        needed.add(code)
        stack.extend(courses[code].prerequisites)
    terms: list[list[str]] = []
    while needed:
        eligible = sorted(code for code in needed if set(courses[code].prerequisites) <= done)
        term = eligible[:max_per_term]
        if not term:
            raise ValueError("no prerequisite-respecting plan exists")
        terms.append(term)
        needed.difference_update(term)
        done.update(term)
    return terms


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make a greedy plan from a small synthetic course catalog.")
    parser.add_argument("catalog", type=Path, help="UTF-8 CSV: id,title,prerequisites")
    parser.add_argument("--goal", action="append", required=True, help="goal ID; repeat for more goals")
    parser.add_argument("--completed", action="append", default=[], help="completed ID; repeat as needed")
    parser.add_argument("--max-per-term", type=int, default=3, help="course limit per term, 1..10 (default: 3)")
    parser.add_argument("--json", action="store_true", help="print structured term/course data")
    args = parser.parse_args(argv)
    try:
        courses = load_catalog(args.catalog)
        terms = plan_terms(courses, args.goal, args.completed, args.max_per_term)
        if args.json:
            result = {"terms": [{"term": i, "courses": [{"id": code, "title": courses[code].title} for code in term]}
                                for i, term in enumerate(terms, 1)]}
            output = json.dumps(result, ensure_ascii=False, indent=2)
        elif not terms:
            output = "No remaining courses."
        else:
            output = "\n".join(f"Term {i}\n" + "\n".join(f"  {code}: {courses[code].title}" for code in term)
                               for i, term in enumerate(terms, 1))
        print(output)
    except (OSError, UnicodeError, csv.Error, ValueError) as error:
        print(f"planner: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
