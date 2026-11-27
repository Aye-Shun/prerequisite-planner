# Prerequisite Planner

Prerequisite Planner reads a small course CSV and groups the courses needed for a goal into terms. It leaves the input file unchanged. The included catalog is synthetic, with made-up course codes and titles.

Use Python 3.11 or newer; there are no packages to install:

```sh
python3 planner.py samples/courses.csv --goal APP301 --completed APP101 --max-per-term 2
```

The example puts APP201 and APP202 in term 1, MTH101 in term 2, and APP301 in term 3. ART101 is unrelated to the goal and is left out. Repeat `--goal` or `--completed` for more IDs. Add `--json` for numbered terms containing course IDs and titles.

The CSV headers are `id,title,prerequisites`; separate prerequisite IDs with semicolons. Titles can contain UTF-8 text. Each term takes the alphabetically first eligible IDs, up to the limit. Prerequisites must be completed in an earlier term. A completed course satisfies its own prerequisites without adding them to the plan. Validation checks the entire catalog for cycles and unknown references before producing output.

Run `python3 -m unittest discover -s tests -v` for graph, CSV, and actual command-line checks. Catalogs are limited to 1,000 courses and terms to 1–10 courses. This greedy plan does not guarantee the fewest terms. It does not model credits, availability, alternatives, corequisites, or advising requirements.
