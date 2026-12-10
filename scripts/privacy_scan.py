#!/usr/bin/env python3
"""Privacy scan for the public Lantern Farm tree.

Run from the repository root (or anywhere):

    python3 scripts/privacy_scan.py            # scan files tracked by git (or every file if not a git repo)
    python3 scripts/privacy_scan.py --all      # scan every file under the tree, tracked or not
    python3 scripts/privacy_scan.py --root DIR # scan another folder (e.g. an exported commit)

It looks for things that must never be published: private names, home
directory paths, e-mail addresses, IP addresses other than loopback,
token-like strings, location words, private-life words, and files that hold
live config or saves. Text files are scanned line by line; PNG files are
scanned for embedded text chunks (tEXt, iTXt, zTXt), which is where editors
leave author names and file paths.

Exit status: 0 when there are no FAIL findings (REVIEW findings are listed
for a human to look at but do not fail the scan), 1 otherwise.

Matched text is shown masked (first and last character only) so the scan
output itself never repeats a secret.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Hard failures. Words are matched case-insensitively on word boundaries.
FAIL_WORDS = [
    # private names and machines
    "ryker", "lisa", "okami", "tensai",
    # private-life words
    "fiance", "fiancee", "fiancé", "fiancée", "engaged", "engagement", "wedding",
    "girlfriend", "boyfriend", "husband", "wife", "mom", "cannabis", "porn",
    "chestnut date", "porch light check", "reset walk",
    # private projects and services around the dev setup
    "shimeji", "hotaru", "fukurou", "lyra", "kinship", "discord", "hey lumen",
    "lumenporchlight", "humanvsmachine", "rnus", "local-diary",
    # locations
    "edmonton", "alberta", "saskatchewan", "saskatoon", "regina", "calgary",
    "manitoba", "winnipeg", "canada", "canadian", "prairie", "prairies",
    "north america", "etobicoke", "ontario", "toronto",
]

# Not failures, but a human should look at each one before publishing.
REVIEW_WORDS = [
    "promise ring", "anniversary", "ringbearer", "sleeping close", "cuddle",
    "partner", "lumen", "rick",
]

FAIL_REGEXES = {
    "home path": re.compile(r"/home/[A-Za-z0-9._-]+|/Users/[A-Za-z0-9._-]+|C:\\\\Users\\\\", re.I),
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"),
    "ipv4": re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"),
    "token-like": re.compile(
        r"(?:ghp_|gho_|github_pat_|sk-|xox[abp]-|AKIA)[A-Za-z0-9_-]{8,}"
        r"|(?<![A-Za-z0-9_/.-])[A-Za-z0-9_-]{32,}(?![A-Za-z0-9_/.-])"
    ),
}

ALLOWED_IPS = {"127.0.0.1", "0.0.0.0"}

# Files that must never be in the public tree.
FORBIDDEN_PATHS = [
    re.compile(p) for p in (
        r"(^|/)config\.local\.json$", r"(^|/)mcp\.env$", r"(^|/)\.env$",
        r"(^|/)state\.json$", r"(^|/)saves/", r"(^|/)backups/", r"(^|/)local/",
        r"\.log$", r"(^|/)web\.pid$", r"(^|/)journal-archive\.json$",
        r"(^|/)agent-tools/", r"(^|/)sources/originals/",
        r"(^|/)personal/", r"(^|/)web_tokens",
    )
]

# Known, reviewed false positives: (path regex, line regex).
ALLOW = [
    # A test that proves secrets and paths are redacted from exports uses a fake path.
    (re.compile(r"^test_engine\.py$"), re.compile(r"/home/someone")),
    # This scanner lists its own patterns, and its tests hold fake fixtures.
    (re.compile(r"^scripts/privacy_scan\.py$"), re.compile(r".")),
    (re.compile(r"^test_privacy_scan\.py$"), re.compile(r".")),
    # "three sisters" is a dish (corn, beans, squash), not a relative.
]

TEXT_SUFFIXES = {
    ".py", ".md", ".json", ".js", ".txt", ".html", ".css", ".svg", ".toml",
    ".cfg", ".ini", ".sh", ".yml", ".yaml", ".example", "",
}


def _word_re(words: list[str]) -> re.Pattern:
    parts = [r"\b" + re.escape(w).replace(r"\ ", r"[\s_-]+") + r"\b" for w in words]
    return re.compile("|".join(parts), re.I)


FAIL_WORD_RE = _word_re(FAIL_WORDS)
REVIEW_WORD_RE = _word_re(REVIEW_WORDS)


def mask(text: str) -> str:
    text = text.strip()
    if len(text) <= 2:
        return "*" * len(text)
    return text[0] + "*" * (len(text) - 2) + text[-1]


def list_files(all_files: bool) -> list[str]:
    if not all_files and (ROOT / ".git").exists():
        out = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=ROOT, capture_output=True, check=True,
        ).stdout.decode("utf-8", "replace")
        return sorted(p for p in out.split("\0") if p)
    files = []
    for p in ROOT.rglob("*"):
        if p.is_file() and ".git" not in p.relative_to(ROOT).parts:
            files.append(p.relative_to(ROOT).as_posix())
    return sorted(files)


def png_text(data: bytes) -> list[str]:
    """Text from PNG tEXt / iTXt / zTXt chunks."""
    out: list[str] = []
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return out
    i = 8
    while i + 8 <= len(data):
        length = int.from_bytes(data[i:i + 4], "big")
        ctype = data[i + 4:i + 8]
        body = data[i + 8:i + 8 + length]
        if ctype == b"tEXt":
            out.append(body.replace(b"\0", b": ").decode("latin-1", "replace"))
        elif ctype == b"zTXt":
            key, _, rest = body.partition(b"\0")
            try:
                out.append(key.decode("latin-1") + ": " + zlib.decompress(rest[1:]).decode("latin-1", "replace"))
            except zlib.error:
                out.append(key.decode("latin-1") + ": <undecodable>")
        elif ctype == b"iTXt":
            key, _, rest = body.partition(b"\0")
            comp_flag = rest[:1]
            rest = rest[2:]
            _lang, _, rest = rest.partition(b"\0")
            _tkey, _, text = rest.partition(b"\0")
            if comp_flag == b"\x01":
                try:
                    text = zlib.decompress(text)
                except zlib.error:
                    text = b"<undecodable>"
            out.append(key.decode("latin-1") + ": " + text.decode("utf-8", "replace"))
        if ctype == b"IEND":
            break
        i += 12 + length
    return out


def looks_random(s: str) -> bool:
    """A secret-looking string: prefixed key, or mixed case plus digits, few separators."""
    if re.match(r"(?:ghp_|gho_|github_pat_|sk-|xox[abp]-|AKIA)", s):
        return True
    if re.fullmatch(r"(?:[A-Z][a-z0-9]+)+", s):
        return False  # a CamelCase class name
    seps = s.count("_") + s.count("-")
    return (
        any(c.isupper() for c in s) and any(c.islower() for c in s)
        and any(c.isdigit() for c in s) and seps <= len(s) // 8
    )


def allowed(path: str, line: str) -> bool:
    return any(p.search(path) and l.search(line) for p, l in ALLOW)


def scan_line(path: str, lineno: int, line: str, fails: list, reviews: list) -> None:
    if allowed(path, line):
        return
    for m in FAIL_WORD_RE.finditer(line):
        fails.append((path, lineno, "word", mask(m.group(0))))
    for kind, rx in FAIL_REGEXES.items():
        for m in rx.finditer(line):
            hit = m.group(0)
            if kind == "ipv4":
                if hit in ALLOWED_IPS or any(int(x) > 255 for x in hit.split(".")):
                    continue
            if kind == "token-like" and not looks_random(hit):
                # long snake_case identifiers, test names and ---- rules are fine
                continue
            fails.append((path, lineno, kind, mask(hit)))
    for m in REVIEW_WORD_RE.finditer(line):
        reviews.append((path, lineno, m.group(0).lower()))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--all", action="store_true", help="scan every file, not only git-tracked ones")
    ap.add_argument("--review", action="store_true", help="list every REVIEW hit, not just counts")
    ap.add_argument("--root", help="folder to scan (default: this repository)")
    args = ap.parse_args(argv)
    global ROOT
    if args.root:
        ROOT = Path(args.root).resolve()

    fails: list = []
    reviews: list = []
    files = list_files(args.all)
    for rel in files:
        for rx in FORBIDDEN_PATHS:
            if rx.search(rel):
                fails.append((rel, 0, "forbidden file", rel))
        # file names themselves
        scan_line(rel, 0, rel.replace("/", " / "), fails, reviews)
        path = ROOT / rel
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if rel.lower().endswith(".png"):
            for chunk in png_text(data):
                scan_line(rel, 0, chunk, fails, reviews)
            continue
        if Path(rel).suffix.lower() not in TEXT_SUFFIXES and b"\0" in data[:4096]:
            continue
        text = data.decode("utf-8", "replace")
        for n, line in enumerate(text.splitlines(), 1):
            scan_line(rel, n, line, fails, reviews)

    print(f"Privacy scan: {len(files)} files")
    if fails:
        print(f"FAIL: {len(fails)} finding(s)")
        for path, n, kind, hit in fails:
            print(f"  {path}:{n}: {kind}: {hit}")
    else:
        print("FAIL: none")
    counts: dict[str, int] = {}
    for _p, _n, word in reviews:
        counts[word] = counts.get(word, 0) + 1
    print(f"REVIEW: {len(reviews)} hit(s) for a human to look at"
          + ("" if not counts else " (" + ", ".join(f"{w}: {c}" for w, c in sorted(counts.items())) + ")"))
    if args.review:
        for path, n, word in reviews:
            print(f"  {path}:{n}: {word}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
