import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planner import Course, load_catalog, plan_terms, validate_catalog

ROOT = Path(__file__).resolve().parents[1]


def catalog(*rows):
    return {code: Course(code, title, tuple(prerequisites)) for code, title, prerequisites in rows}


class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.courses = load_catalog(ROOT / "samples/courses.csv")

    def test_sample_and_unrelated_course(self):
        self.assertEqual(plan_terms(self.courses, ["APP301"], ["APP101"], 2),
                         [["APP201", "APP202"], ["MTH101"], ["APP301"]])

    def test_each_prerequisite_is_in_an_earlier_term(self):
        terms = plan_terms(self.courses, ["APP301"], max_per_term=10)
        done = set()
        for term in terms:
            for code in term:
                self.assertTrue(set(self.courses[code].prerequisites) <= done)
            done.update(term)
        self.assertEqual(done, {"APP101", "APP201", "APP202", "APP301", "MTH101"})

    def test_completed_course_stops_ancestor_closure(self):
        courses = catalog(("A", "A", []), ("B", "B", ["A"]), ("C", "C", ["B"]))
        self.assertEqual(plan_terms(courses, ["C"], ["B"]), [["C"]])
        self.assertEqual(plan_terms(courses, ["B"], ["B"]), [])

    def test_multiple_goals_share_prerequisites_once(self):
        self.assertEqual(plan_terms(self.courses, ["APP201", "APP202"], max_per_term=1),
                         [["APP101"], ["APP201"], ["APP202"]])

    def test_sorted_greedy_result_does_not_depend_on_input_order(self):
        reversed_courses = dict(reversed(list(self.courses.items())))
        self.assertEqual(plan_terms(reversed_courses, ["APP301", "ART101"], [], 2),
                         plan_terms(self.courses, ["ART101", "APP301"], [], 2))

    def test_plan_does_not_mutate_catalog_or_selections(self):
        before = dict(self.courses)
        goals, completed = ["APP301"], ["APP101"]
        plan_terms(self.courses, goals, completed, 2)
        self.assertEqual(self.courses, before)
        self.assertEqual(goals, ["APP301"])
        self.assertEqual(completed, ["APP101"])

    def test_unknown_empty_duplicate_and_string_selections(self):
        for goals, completed in (([], []), (["MISSING"], []), (["APP301"], ["MISSING"]),
                                 (["APP301", "APP301"], []), (["APP301"], ["APP101", "APP101"]),
                                 ("APP301", []), (["APP301"], "APP101"), ([False], [])):
            with self.subTest(goals=goals, completed=completed):
                with self.assertRaises(ValueError):
                    plan_terms(self.courses, goals, completed)

    def test_invalid_cap_types_and_boundaries(self):
        for cap in (False, True, 0, 11, -1, 1.0, "2", None):
            with self.subTest(cap=cap):
                with self.assertRaises(ValueError):
                    plan_terms(self.courses, ["APP301"], [], cap)
        self.assertEqual(len(plan_terms(self.courses, ["APP301"], [], 1)), 5)

    def test_entire_catalog_is_checked_even_when_goals_are_complete(self):
        courses = catalog(("A", "A", []), ("B", "B", ["C"]), ("C", "C", ["B"]))
        with self.assertRaisesRegex(ValueError, "cycle"):
            plan_terms(courses, ["A"], ["A"])
        for bad in (catalog(("A", "A", ["MISSING"])), catalog(("A", "A", ["A"])),
                    catalog(("A", "A", []), ("B", "B", ["A", "A"]))):
            with self.assertRaises(ValueError):
                validate_catalog(bad)

    def test_iterative_chain_of_1000_courses_and_row_limit(self):
        courses = {f"A{i}": Course(f"A{i}", str(i), (f"A{i-1}",) if i else ()) for i in range(1000)}
        terms = plan_terms(courses, ["A999"])
        self.assertEqual(len(terms), 1000)
        self.assertEqual(terms[-1], ["A999"])
        courses["EXTRA"] = Course("EXTRA", "extra")
        with self.assertRaisesRegex(ValueError, "1000"):
            validate_catalog(courses)


class CsvAndCliTests(unittest.TestCase):
    def read_text(self, text):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "courses.csv"
            path.write_text(text, encoding="utf-8")
            return load_catalog(path)

    def cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "planner.py"), *map(str, args)],
                              capture_output=True, text=True, encoding="utf-8")

    def test_trim_bom_utf8_and_quoted_title(self):
        courses = self.read_text('\ufeffid,title,prerequisites\r\n A , "not CSV quoted" ,\r\nB,"Données, basic", A \r\n')
        self.assertEqual(courses["B"].title, "Données, basic")
        self.assertEqual(courses["B"].prerequisites, ("A",))
        self.assertEqual(courses["A"].id, "A")

    def test_invalid_csv_headers_rows_ids_and_titles(self):
        bad = ["", "id,title\nA,one\n", "id,title,prerequisites,extra\nA,one,,\n",
               "id,title,prerequisites\nA,one\n", "id,title,prerequisites\nA,one,,extra\n",
               'id,title,prerequisites\nA,"unfinished,\n', "id,title,prerequisites\n,one,\n",
               "id,title,prerequisites\na,one,\n", "id,title,prerequisites\nA,,\n",
               "id,title,prerequisites\nA," + "x" * 101 + ",\n",
               "id,title,prerequisites\nA,one,\nA,two,\n",
               "id,title,prerequisites\nA,one,\nB,two,A;\n",
               "id,title,prerequisites\nA,one,\nB,two,A;A\n",
               "id,title,prerequisites\nA,one\x00,\n"]
        for text in bad:
            with self.subTest(text=text[:80]):
                with self.assertRaises((ValueError, csv.Error)):
                    self.read_text(text)

    def test_cli_sample_matches_expected_and_leaves_file_unchanged(self):
        path = ROOT / "samples/courses.csv"
        before = path.read_bytes()
        result = self.cli(path, "--goal", "APP301", "--completed", "APP101", "--max-per-term", "2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, (ROOT / "samples/expected.txt").read_text())
        self.assertEqual(result.stderr, "")
        self.assertEqual(path.read_bytes(), before)

    def test_cli_json_and_completed_goal(self):
        result = self.cli(ROOT / "samples/courses.csv", "--goal", "APP301", "--completed", "APP101", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["terms"][0]["courses"], [{"id": "APP201", "title": "Data Structures"},
                                                       {"id": "APP202", "title": "Data Management"},
                                                       {"id": "MTH101", "title": "Discrete Patterns"}])
        self.assertEqual(data["terms"][1]["term"], 2)
        self.assertEqual(self.cli(ROOT / "samples/courses.csv", "--goal", "APP301", "--completed", "APP301").stdout,
                         "No remaining courses.\n")
        empty = self.cli(ROOT / "samples/courses.csv", "--goal", "APP301", "--completed", "APP301", "--json")
        self.assertEqual(json.loads(empty.stdout), {"terms": []})

    def test_cli_invalid_inputs_have_no_partial_stdout(self):
        source = ROOT / "samples/courses.csv"
        cases = [(source,), (source, "--goal", "UNKNOWN"), (source, "--goal", "APP301", "--completed", "NO"),
                 (source, "--goal", "APP301", "--max-per-term", "0"),
                 (source, "--goal", "APP301", "--max-per-term", "11"),
                 (source, "--goal", "APP301", "--max-per-term", "1.5"),
                 (source, "--goal", "APP301", "--wat"), (ROOT / "missing.csv", "--goal", "A")]
        for arguments in cases:
            with self.subTest(arguments=arguments):
                result = self.cli(*arguments)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)
                self.assertTrue(result.stderr)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.csv"
            for data in (b"\xff", b'id,title,prerequisites\nA,one,B\nB,two,A\n'):
                path.write_bytes(data)
                result = self.cli(path, "--goal", "A", "--json")
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)

    def test_empty_catalog_and_too_many_csv_rows(self):
        with self.assertRaises(ValueError):
            self.read_text("id,title,prerequisites\n")
        rows = "id,title,prerequisites\n" + "".join(f"A{i},Title,\n" for i in range(1001))
        with self.assertRaisesRegex(ValueError, "1000"):
            self.read_text(rows)

    def test_help(self):
        result = self.cli("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("--max-per-term", result.stdout)
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
