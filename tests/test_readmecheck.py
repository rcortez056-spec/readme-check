import io
import json
import os
import tempfile
import unittest

from readmecheck.check import check_readme, find_readme
from readmecheck.cli import main


def make_repo(files, readme):
    root = tempfile.mkdtemp()
    for rel, content in files.items():
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
    with open(os.path.join(root, "README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme)
    return root


def run(root, **kwargs):
    return check_readme(root, os.path.join(root, "README.md"), **kwargs)


class LinkTests(unittest.TestCase):
    def test_existing_link_and_image_pass(self):
        root = make_repo({"docs/guide.md": "x", "docs/shot.png": "x"},
                         "See [guide](docs/guide.md) and ![shot](docs/shot.png).\n")
        report = run(root)
        self.assertEqual(report.checked, 2)
        self.assertEqual(report.problems, [])

    def test_missing_link_is_flagged_with_line_number(self):
        root = make_repo({}, "Intro\n\nRead [the guide](docs/guide.md).\n")
        problems = run(root).problems
        self.assertEqual(len(problems), 1)
        self.assertEqual((problems[0].line, problems[0].kind), (3, "link"))

    def test_web_anchor_and_mail_links_are_not_checked(self):
        root = make_repo({}, "[a](https://example.com) [b](#usage) [c](mailto:x@y.com)\n")
        report = run(root)
        self.assertEqual((report.checked, report.problems), (0, []))

    def test_link_examples_inside_backticks_are_not_checked(self):
        root = make_repo({}, "Write links like `[text](docs/none.md)` in your README.\n")
        self.assertEqual(run(root).problems, [])

    def test_anchor_on_existing_file_passes(self):
        root = make_repo({"docs/guide.md": "x"}, "[g](docs/guide.md#install)\n")
        self.assertEqual(run(root).problems, [])


class PathTests(unittest.TestCase):
    def test_existing_and_missing_paths(self):
        root = make_repo({"src/app.py": "x"}, "Run `src/app.py`. Edit `src/missing.py`.\n")
        problems = run(root).problems
        self.assertEqual([p.text for p in problems], ["src/missing.py"])

    def test_folder_with_trailing_slash(self):
        root = make_repo({"docs/a.md": "x"}, "Files live in `docs/` and `tests/`.\n")
        self.assertEqual([p.text for p in run(root).problems], ["tests/"])

    def test_plain_words_and_flags_are_not_paths(self):
        root = make_repo({}, "Use `--ignore`, `and/or`... and `hello` and `$HOME/x`.\n")
        self.assertEqual(run(root).checked, 0)

    def test_paths_inside_code_fences_are_not_treated_as_prose(self):
        root = make_repo({}, "```\n`missing/file.py`\n```\n")
        self.assertEqual(run(root).problems, [])

    def test_ignore_option(self):
        root = make_repo({}, "Build output goes to `dist/app.js`.\n")
        self.assertEqual(len(run(root).problems), 1)
        self.assertEqual(run(root, ignore=["dist/"]).problems, [])


class FolderPathTests(unittest.TestCase):
    def test_one_slash_folder_path_is_checked_when_first_part_is_a_real_folder(self):
        root = make_repo({"src/app/main.py": "x"}, "Code lives in `src/app` and `src/gone`.\n")
        report = run(root)
        self.assertEqual(report.checked, 2)
        self.assertEqual([p.text for p in report.problems], ["src/gone"])

    def test_and_or_is_still_text_even_when_other_folders_exist(self):
        root = make_repo({"src/a.py": "x"}, "Use this and/or that, with `and/or`.\n")
        self.assertEqual(run(root).checked, 0)

    def test_first_part_that_is_not_a_folder_is_not_a_path(self):
        root = make_repo({"src/a.py": "x"}, "See `docs/guide` for more.\n")
        report = run(root)
        self.assertEqual((report.checked, report.problems), (0, []))

    def test_hidden_folder_path(self):
        root = make_repo({".github/workflows/t.yml": "x"}, "Config in `.github/workflows` and `.github/nope`.\n")
        self.assertEqual([p.text for p in run(root).problems], [".github/nope"])

    def test_folder_next_to_the_readme_counts(self):
        root = make_repo({"docs/img/sub/a.png": "x"}, "")
        with open(os.path.join(root, "docs", "README.md"), "w", encoding="utf-8") as handle:
            handle.write("Pictures in `img/missing` and `img/sub`.\n")
        report = check_readme(root, os.path.join(root, "docs", "README.md"))
        self.assertEqual([p.text for p in report.problems], ["img/missing"])


class GitignoreTests(unittest.TestCase):
    def test_ignored_folder_and_file_are_skipped(self):
        root = make_repo({".gitignore": "dist/\n*.log\n"},
                         "Build goes to `dist/app.js`, logs to `run.log`, and `src/x.py` is missing.\n")
        report = run(root)
        self.assertEqual([p.text for p in report.problems], ["src/x.py"])
        self.assertEqual(report.checked, 1)

    def test_ignored_links_are_skipped(self):
        root = make_repo({".gitignore": "build\n"}, "[out](build/index.html) [x](docs/none.md)\n")
        self.assertEqual([p.text for p in run(root).problems], ["docs/none.md"])

    def test_no_gitignore_flag_turns_it_off(self):
        root = make_repo({".gitignore": "dist/\n"}, "Output: `dist/app.js`.\n")
        self.assertEqual(run(root).problems, [])
        self.assertEqual(len(run(root, use_gitignore=False).problems), 1)
        out = io.StringIO()
        self.assertEqual(main([root, "--no-gitignore"], out=out), 1)
        self.assertEqual(main([root], out=io.StringIO()), 0)

    def test_rules_anchoring_negation_and_comments(self):
        gitignore = "# comment\n/top.txt\nout/*\n!out/keep.txt\n**/cache/\n"
        root = make_repo({".gitignore": gitignore},
                         "`top.txt` `sub/top.txt` `out/a.txt` `out/keep.txt` `a/b/cache/x.json`\n")
        # top.txt at the root is ignored; sub/top.txt is not (anchored rule);
        # out/a.txt is ignored; out/keep.txt is re-included so it is checked;
        # anything under a cache folder is ignored.
        self.assertEqual([p.text for p in run(root).problems], ["sub/top.txt", "out/keep.txt"])

    def test_a_missing_file_that_is_not_ignored_is_still_flagged(self):
        root = make_repo({".gitignore": "dist/\n"}, "Run `src/main.py`.\n")
        self.assertEqual([p.text for p in run(root).problems], ["src/main.py"])

    def test_paths_outside_the_repo_are_not_matched_by_gitignore(self):
        root = make_repo({".gitignore": "*\n"}, "[up](../outside.md)\n")
        self.assertEqual(len(run(root).problems), 1)

    def test_repo_without_gitignore_works(self):
        root = make_repo({}, "Run `src/main.py`.\n")
        self.assertEqual(len(run(root).problems), 1)

    def test_ignored_folder_path_without_trailing_slash(self):
        root = make_repo({".gitignore": "dist/\n", "dist/x.js": "x"}, "Output in `dist/app`.\n")
        self.assertEqual(run(root).problems, [])


class CommandTests(unittest.TestCase):
    def test_python_script(self):
        root = make_repo({"tool.py": "x"}, "```bash\npython tool.py\npython3 other.py --x\n```\n")
        problems = run(root).problems
        self.assertEqual([p.kind for p in problems], ["command"])
        self.assertIn("other.py", problems[0].message)

    def test_python_module_in_repo_passes_and_missing_fails(self):
        root = make_repo({"mypkg/__init__.py": ""},
                         "```bash\npython -m mypkg run\npython -m gone run\npython -m pytest\n```\n")
        problems = run(root).problems
        self.assertEqual(len(problems), 1)
        self.assertIn("gone", problems[0].message)

    def test_node_script_and_shell_prompt(self):
        root = make_repo({"app.js": "x"}, "```\n$ node app.js\n$ node nope.js\n```\n")
        self.assertEqual([p.line for p in run(root).problems], [3])

    def test_npm_scripts(self):
        pkg = json.dumps({"scripts": {"build": "x"}})
        root = make_repo({"package.json": pkg}, "```sh\nnpm run build\nnpm run deploy\n```\n")
        problems = run(root).problems
        self.assertEqual(len(problems), 1)
        self.assertIn("deploy", problems[0].message)

    def test_placeholders_and_comments_are_skipped(self):
        root = make_repo({}, "```bash\n# python missing.py\npython <your-script>.py\n```\n")
        self.assertEqual(run(root).checked, 0)

    def test_non_shell_fences_are_skipped(self):
        root = make_repo({}, "```python\npython missing.py\n```\n")
        self.assertEqual(run(root).checked, 0)


class CliTests(unittest.TestCase):
    def test_exit_codes_and_output(self):
        good = make_repo({"a.md": "x"}, "[a](a.md)\n")
        bad = make_repo({}, "[a](a.md)\n")
        out = io.StringIO()
        self.assertEqual(main([good], out=out), 0)
        self.assertIn("No problems found", out.getvalue())
        out = io.StringIO()
        self.assertEqual(main([bad], out=out), 1)
        self.assertIn("line 1: [link] a.md", out.getvalue())

    def test_json_output(self):
        bad = make_repo({}, "[a](a.md)\n")
        out = io.StringIO()
        main([bad, "--json"], out=out)
        data = json.loads(out.getvalue())
        self.assertEqual(data["checked"], 1)
        self.assertEqual(data["problems"][0]["kind"], "link")

    def test_no_readme_returns_2(self):
        self.assertEqual(main([tempfile.mkdtemp()]), 2)

    def test_find_readme_is_case_insensitive(self):
        root = tempfile.mkdtemp()
        open(os.path.join(root, "Readme.md"), "w").close()
        self.assertTrue(find_readme(root).endswith("Readme.md"))


if __name__ == "__main__":
    unittest.main()
