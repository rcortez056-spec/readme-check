"""Check a README's links, file paths and commands against the repo it sits in.

Only local things are checked. Web links are never opened.
"""

import json
import os
import re
from dataclasses import dataclass

LINK_RE = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
CODE_RE = re.compile(r"`([^`\n]+)`")
FENCE_RE = re.compile(r"^\s*(```+|~~~+)\s*([\w+-]*)")
SHELL_LANGS = {"", "bash", "sh", "shell", "console", "zsh"}
FILE_EXTS = (
    ".py", ".js", ".mjs", ".ts", ".json", ".md", ".html", ".css", ".txt",
    ".toml", ".yml", ".yaml", ".sh", ".cfg", ".ini", ".lock", ".png", ".jpg",
)
# Modules people run with "python -m" that live outside the repo.
KNOWN_MODULES = {
    "pip", "venv", "http", "unittest", "pytest", "json", "timeit", "pdb", "zipfile",
    "site", "ensurepip", "cProfile", "doctest", "black", "flake8", "mypy", "ruff",
    "isort", "build", "twine", "tox", "coverage", "pylint", "http.server", "uvicorn",
    "flask", "django", "jupyter", "notebook",
}
PY_RUN_RE = re.compile(r"^(?:python3?|py)\s+(?:-m\s+([\w.]+)|([^\s-][^\s]*\.py))")
NODE_RUN_RE = re.compile(r"^node\s+([^\s-][^\s]*\.m?js)")
SH_RUN_RE = re.compile(r"^(?:bash|sh)\s+([^\s-][^\s]*)")
NPM_RUN_RE = re.compile(r"^npm\s+run\s+([\w:.-]+)")


@dataclass
class Problem:
    line: int
    kind: str
    text: str
    message: str


@dataclass
class Report:
    readme: str
    checked: int
    problems: list


def find_readme(repo, name=None):
    if name:
        path = name if os.path.isabs(name) else os.path.join(repo, name)
        return path if os.path.isfile(path) else None
    for entry in sorted(os.listdir(repo)):
        if entry.lower() in ("readme.md", "readme.markdown", "readme"):
            return os.path.join(repo, entry)
    return None


def _exists(repo, base_dir, target):
    """True if target exists relative to the README folder or the repo root."""
    target = target.split("#", 1)[0].split("?", 1)[0]
    if not target:
        return True
    if target.startswith("/"):
        return os.path.exists(os.path.join(repo, target.lstrip("/")))
    return os.path.exists(os.path.join(base_dir, target))


def _is_real_folder(repo, base_dir, name):
    if not name or name in (".", ".."):
        return False
    for root in (base_dir, repo):
        if root and os.path.isdir(os.path.join(root, name)):
            return True
    return False


def _looks_like_path(token, repo=None, base_dir=None):
    if " " in token or "://" in token or token.startswith(("-", "~", "$", "#", "@")):
        return False
    if any(ch in token for ch in "*<>{}|=:,;()[]!?\"'"):
        return False
    if token.startswith("/"):
        return False
    if "/" in token:
        # A path ends in "/" or a known extension, or has two or more slashes.
        # This keeps words like "and/or" from being read as paths.
        last = token.rstrip("/").rsplit("/", 1)[-1]
        looks_real = (
            token.endswith("/")
            or last.lower().endswith(FILE_EXTS)
            or token.count("/") >= 2
        )
        if not looks_real and token.count("/") == 1 and last:
            # One slash and no extension, like "src/app": only a path when the
            # first part is a real folder, so "and/or" is still just text.
            looks_real = _is_real_folder(repo, base_dir, token.split("/", 1)[0])
        return looks_real and any(ch.isalpha() for ch in token)
    return token.lower().endswith(FILE_EXTS) and not token.startswith(".")


def _glob_to_regex(pattern):
    out = []
    i = 0
    while i < len(pattern):
        ch = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("/**", i) and i + 3 == len(pattern):
            out.append("/.*")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif ch == "*":
            out.append("[^/]*")
            i += 1
        elif ch == "?":
            out.append("[^/]")
            i += 1
        elif ch == "[":
            end = pattern.find("]", i + 2)
            if end == -1:
                out.append(re.escape(ch))
                i += 1
            else:
                body = pattern[i + 1:end]
                if body.startswith("!"):
                    body = "^" + body[1:]
                out.append("[" + body.replace("\\", "\\\\") + "]")
                i = end + 1
        elif ch == "\\" and i + 1 < len(pattern):
            out.append(re.escape(pattern[i + 1]))
            i += 2
        else:
            out.append(re.escape(ch))
            i += 1
    return "".join(out)


def load_gitignore(repo):
    """Read the .gitignore at the repo root into a list of (regex, negated, dir_only).

    Only that one file is read: nested .gitignore files and global ignore
    rules are not.
    """
    path = os.path.join(repo, ".gitignore")
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return []
    rules = []
    for raw in lines:
        line = raw.rstrip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        if negated:
            line = line[1:]
        if line.startswith("\\") and len(line) > 1 and line[1] in "#!":
            line = line[1:]
        dir_only = line.endswith("/")
        line = line.rstrip("/")
        if not line:
            continue
        anchored = "/" in line
        line = line.lstrip("/")
        body = _glob_to_regex(line)
        regex = re.compile(("^" if anchored else "^(?:.*/)?") + body + "$")
        rules.append((regex, negated, dir_only))
    return rules


def _is_gitignored(rules, repo, base_dir, target):
    """True when target (a link or path from the README) matches the .gitignore rules."""
    if not rules:
        return False
    target = target.split("#", 1)[0].split("?", 1)[0]
    if not target:
        return False
    trailing = target.endswith("/")
    if target.startswith("/"):
        full = os.path.join(repo, target.lstrip("/"))
    else:
        full = os.path.join(base_dir, target)
    rel = os.path.relpath(os.path.normpath(full), repo).replace(os.sep, "/")
    if rel == "." or rel.startswith(".."):
        return False
    parts = rel.split("/")
    for depth in range(1, len(parts) + 1):
        prefix = "/".join(parts[:depth])
        is_last = depth == len(parts)
        is_dir = (not is_last) or trailing or os.path.isdir(os.path.join(repo, prefix))
        ignored = False
        for regex, negated, dir_only in rules:
            if dir_only and not is_dir:
                continue
            if regex.match(prefix):
                ignored = not negated
        if ignored:
            return True
    return False


def _split_blocks(text):
    """Yield (line_number, line, fence_language_or_None). None means prose."""
    fence = None
    lang = None
    for number, line in enumerate(text.splitlines(), start=1):
        match = FENCE_RE.match(line)
        if match:
            marker = match.group(1)
            if fence is None:
                fence = marker[0]
                lang = match.group(2).lower()
            elif marker[0] == fence:
                fence = None
                lang = None
            continue
        yield number, line, (lang if fence else None)


def _npm_scripts(repo):
    path = os.path.join(repo, "package.json")
    try:
        with open(path, encoding="utf-8") as handle:
            return set((json.load(handle).get("scripts") or {}).keys())
    except (OSError, ValueError):
        return None


def _check_command(repo, base_dir, line_no, raw, problems):
    """Returns the number of checks made on this shell line."""
    line = raw.strip()
    if line.startswith("$ "):
        line = line[2:].strip()
    if not line or line.startswith("#") or "<" in line or ">" in line:
        return 0
    match = PY_RUN_RE.match(line)
    if match:
        module, script = match.group(1), match.group(2)
        if module:
            top = module.split(".")[0]
            local = any(
                os.path.exists(os.path.join(repo, top + suffix))
                for suffix in ("", ".py", "/__init__.py")
            )
            if not local and top not in KNOWN_MODULES and _repo_has_python_layout(repo):
                problems.append(Problem(line_no, "command", line, f"module '{top}' not found in the repo"))
            return 1
        if not _exists(repo, base_dir, script):
            problems.append(Problem(line_no, "command", line, f"script '{script}' not found"))
        return 1
    match = NODE_RUN_RE.match(line)
    if match:
        if not _exists(repo, base_dir, match.group(1)):
            problems.append(Problem(line_no, "command", line, f"script '{match.group(1)}' not found"))
        return 1
    match = SH_RUN_RE.match(line)
    if match:
        target = match.group(1)
        if "/" in target or target.endswith(".sh"):
            if not _exists(repo, base_dir, target):
                problems.append(Problem(line_no, "command", line, f"script '{target}' not found"))
            return 1
        return 0
    match = NPM_RUN_RE.match(line)
    if match:
        scripts = _npm_scripts(repo)
        name = match.group(1)
        if scripts is None:
            problems.append(Problem(line_no, "command", line, "no package.json to read scripts from"))
        elif name not in scripts:
            problems.append(Problem(line_no, "command", line, f"npm script '{name}' is not in package.json"))
        return 1
    return 0


def _repo_has_python_layout(repo):
    """True when the repo itself looks like a Python project (so a -m module should live in it)."""
    if any(
        os.path.exists(os.path.join(repo, name))
        for name in ("setup.py", "pyproject.toml", "setup.cfg", "requirements.txt")
    ):
        return True
    return any(
        os.path.isfile(os.path.join(repo, d, "__init__.py"))
        for d in os.listdir(repo)
        if os.path.isdir(os.path.join(repo, d))
    )


def check_readme(repo, readme_path, ignore=(), use_gitignore=True):
    repo = os.path.abspath(repo)
    base_dir = os.path.dirname(os.path.abspath(readme_path))
    with open(readme_path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()

    problems = []
    checked = 0
    seen = set()

    rules = load_gitignore(repo) if use_gitignore else []

    def ignored(token):
        if any(token.startswith(prefix) or prefix in token for prefix in ignore if prefix):
            return True
        return _is_gitignored(rules, repo, base_dir, token)

    for number, line, lang in _split_blocks(text):
        if lang is None:
            no_code = CODE_RE.sub("", line)
            for match in LINK_RE.finditer(no_code):
                target = match.group(1)
                if target.startswith(("http://", "https://", "mailto:", "#", "data:", "tel:")):
                    continue
                if ignored(target):
                    continue
                checked += 1
                if not _exists(repo, base_dir, target):
                    problems.append(Problem(number, "link", target, "linked file does not exist"))
            without_links = LINK_RE.sub("", line)
            for match in CODE_RE.finditer(without_links):
                token = match.group(1).strip()
                if not _looks_like_path(token, repo, base_dir) or ignored(token):
                    continue
                key = (number, token)
                if key in seen:
                    continue
                seen.add(key)
                checked += 1
                if not _exists(repo, base_dir, token):
                    problems.append(Problem(number, "path", token, "path in the README does not exist"))
        elif lang in SHELL_LANGS:
            checked += _check_command(repo, base_dir, number, line, problems)

    problems.sort(key=lambda p: p.line)
    return Report(readme=os.path.relpath(readme_path, repo), checked=checked, problems=problems)
