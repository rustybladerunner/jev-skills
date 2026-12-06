"""Fail if tracked files or commit metadata contain publishable-privacy problems.

Usage: python -B tools/public_scan.py [repo-dir]

Scans text files from `git ls-files` and author/committer emails from the
current branch's history. Also fails on terms from the file named by
$PUBLIC_DENYLIST (skipped with a notice when unset) and on relative Markdown
links that don't resolve to a tracked file. Prints `path:line: rule` and never
prints the matched value. Exit 1 on any finding, 0 when clean.

This covers the mechanical part of PUBLICATION.md. It does not find personal
information or unknown secret formats; a person still reviews those.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple


class Rule(NamedTuple):
    name: str
    pattern: re.Pattern[str]
    reason: str


CONTENT_RULES: tuple[Rule, ...] = (
    Rule('url-credentials', re.compile(r'[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@'),
         'a password is embedded in a URL'),
    Rule('auth-header', re.compile(r'(?i)\b(?:authorization|bearer)\b[:\s=]+(?:basic\s+|bearer\s+|token\s+)?[A-Za-z0-9._~+/=-]{16,}'),
         'an Authorization or Bearer value looks real'),
    Rule('private-key', re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----'),
         'a private key block is committed'),
    Rule('token', re.compile(r'\b(?:gh[pousr]_[A-Za-z0-9]{30,}|sk-[A-Za-z0-9_-]{20,}|xox[abp]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16})\b'),
         'matches a common API token shape'),
    Rule('home-path', re.compile(r'(?:/home/|/Users/)[A-Za-z0-9._-]+/|[A-Za-z]:\\Users\\[A-Za-z0-9._ -]+\\'),
         'a personal home-directory path identifies a person or machine'),
)

NOREPLY = re.compile(r'^(?:[0-9]+\+)?[^@\s]+@users\.noreply\.github\.com$|^noreply@github\.com$')
ENV_TEMPLATE_SUFFIXES = ('.example', '.sample', '.template')


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(['git', '-C', str(repo), *args],
                          check=True, capture_output=True).stdout


def is_env_file(path: str) -> bool:
    name = path.rsplit('/', 1)[-1]
    return (name == '.env' or name.startswith('.env.')) and not name.endswith(ENV_TEMPLATE_SUFFIXES)


def load_denylist(file: str | None) -> re.Pattern[str] | None:
    """Why: private names must never be public, and the list itself is never committed."""
    if not file:
        return None
    terms = [t.strip() for t in Path(file).read_text(encoding='utf8').splitlines()]
    terms = [t for t in terms if t and not t.startswith('#')]
    if not terms:
        return None
    return re.compile(r'(?<!\w)(?:' + '|'.join(re.escape(t) for t in terms) + r')(?!\w)', re.I)


MD_LINK = re.compile(r'\]\(([^)\s]+)\)')


def broken_links(path: str, text: str, tracked: frozenset[str]) -> list[str]:
    """Why: PUBLICATION.md, README and the skills name files that must exist."""
    findings: list[str] = []
    base = Path(path).parent
    fenced = False
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith('```'):
            fenced = not fenced
        if fenced:
            continue
        for target in MD_LINK.findall(line):
            target = target.split('#', 1)[0]
            if not target or re.match(r'[a-z][a-z0-9+.-]*:', target, re.I):
                continue
            resolved = os.path.normpath(base / target)
            if resolved not in tracked and not any(t.startswith(resolved + '/') for t in tracked):
                findings.append(f'{path}:{number}: broken-link')
    return findings


def scan_file(repo: Path, path: str, denylist: re.Pattern[str] | None = None,
              tracked: frozenset[str] = frozenset()) -> list[str]:
    findings: list[str] = []
    if is_env_file(path):
        findings.append(f'{path}:1: env-file')
    try:
        data = (repo / path).read_bytes()
    except OSError:
        return findings
    if b'\0' in data:
        return findings
    text = data.decode('utf8', errors='replace')
    for number, line in enumerate(text.splitlines(), 1):
        findings.extend(f'{path}:{number}: {rule.name}'
                        for rule in CONTENT_RULES if rule.pattern.search(line))
        if denylist and denylist.search(line):
            findings.append(f'{path}:{number}: denylist')
    if path.endswith('.md'):
        findings.extend(broken_links(path, text, tracked))
    return findings


def scan_history(repo: Path) -> list[str]:
    emails = git(repo, 'log', '--format=%ae%n%ce').decode('utf8').split('\n')
    return [f'git-log:{number}: commit-email'
            for number, email in enumerate((e for e in emails if e), 1)
            if not NOREPLY.match(email)]


def scan(repo: Path, denylist: re.Pattern[str] | None = None) -> list[str]:
    paths = [p for p in git(repo, 'ls-files', '-z').decode('utf8').split('\0') if p]
    tracked = frozenset(paths)
    findings = [f for p in paths for f in scan_file(repo, p, denylist, tracked)]
    return findings + scan_history(repo)


def main(argv: list[str]) -> int:
    denylist = load_denylist(os.environ.get('PUBLIC_DENYLIST'))
    if denylist is None:
        print('notice: PUBLIC_DENYLIST not set; skipping the private-name check.',
              file=sys.stderr)
    findings = scan(Path(argv[1] if len(argv) > 1 else '.'), denylist)
    for finding in findings:
        print(finding)
    if findings:
        print(f'{len(findings)} finding(s). Rules: '
              + ', '.join(r.name for r in CONTENT_RULES) + ', env-file, commit-email, denylist, broken-link. '
              'See PUBLICATION.md.', file=sys.stderr)
    return 1 if findings else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
