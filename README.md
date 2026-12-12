# readme-check

![tests](https://github.com/rcortez056-spec/readme-check/actions/workflows/tests.yml/badge.svg)

Does your README match your repo?

readme-check reads a README and checks the local things it points to: linked files and images, file and folder paths written in `code`, and commands in code blocks like `python tool.py` or `npm run build`. If the README says something exists and it doesn't, you get a list with line numbers.

Python 3.9+, standard library only. Nothing is installed, and no web links are ever opened.

## Use it

```bash
python -m readmecheck path/to/repo
```

Run it from this repo's folder, or put the `readmecheck/` folder where Python can find it. With no path it checks the current folder.

Example, on a repo whose main folder was renamed after the README was written:

```
README.md: 14 checks
  line 19: [command] python -m strata summary path/to/repo  ->  module 'strata' not found in the repo
  line 44: [path] strata/gitlog.py  ->  path in the README does not exist
  line 48: [path] strata/web/  ->  path in the README does not exist
3 problem(s) found
```

The exit code is 0 when everything matches and 1 when something is missing, so it can run in a script or a CI job.

Options:

| Option | What it does |
|--------|--------------|
| `--readme FILE` | Check a different README file |
| `--ignore TEXT` | Skip any link or path containing TEXT (repeat it as needed), e.g. `--ignore dist/` for build output |
| `--json` | Print the result as JSON |

## What it checks

| In the README | Checked as |
|---------------|------------|
| `[text](docs/guide.md)` and `![img](shot.png)` | The file exists (anchors like `#install` are ignored) |
| `` `src/app.py` `` or `` `docs/` `` in a sentence | The file or folder exists |
| `python tool.py`, `python -m mypkg`, `node app.js`, `bash run.sh` in a shell block | The script or module is in the repo |
| `npm run build` in a shell block | The script is listed in package.json |

## Honest limits

- It checks that things **exist**, not that they **work**. A README can pass and still describe code that is broken.
- Only local files are checked. Web links are skipped, so dead web links are not found.
- A path with one slash and no file extension, like `src/app`, is not recognized as a path. Folders should end in `/`.
- Generated files that are not committed, like a dist folder, will be flagged. Use `--ignore` for those.
- For `python -m name`, a module is only flagged when the repo looks like a Python project and the name is not a well-known outside tool such as `pytest` or `pip`.
- Shell commands are read, never run.

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

The tests build throwaway repos and check the results, including broken links, missing paths, missing scripts and the command-line exit codes.

## Built by

Ramon Cortez, AI Architect, San Diego. [LinkedIn](https://linkedin.com/in/ramon-cortez-a227a2112)

MIT licensed.
