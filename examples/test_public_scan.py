import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCANNER = Path(__file__).resolve().parent.parent/'tools'/'public_scan.py'
NOREPLY = 'someone@users.noreply.github.com'

# Synthetic values are assembled at runtime so this file never matches its own rules.
SECRETS = {
    'url-credentials.txt': ('url-credentials', 'https://' + 'user:' + 'hunter2pass' + '@example.test/x'),
    'auth-header.txt': ('auth-header', 'Authorization: Bearer ' + 'a1b2c3d4' * 4),
    'private-key.txt': ('private-key', '-----BEGIN ' + 'RSA PRIVATE KEY-----'),
    'token.txt': ('token', 'key = ghp_' + 'Z9' * 20),
    'aws.txt': ('token', 'id=AKIA' + 'QWERTYUIOP123456'),
    'home-path.txt': ('home-path', 'cd /home/' + 'alice' + '/project'),
    'win-path.txt': ('home-path', 'C:\\Users\\' + 'alice' + '\\Desktop\\'),
    '.env': ('env-file', 'MODE=test'),
}


def run_git(repo: Path, *args: str, email: str = NOREPLY) -> None:
    env = {**os.environ, 'GIT_AUTHOR_NAME': 'T', 'GIT_COMMITTER_NAME': 'T',
           'GIT_AUTHOR_EMAIL': email, 'GIT_COMMITTER_EMAIL': email}
    subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, env=env)


def make_repo(root: str, files: dict[str, str], email: str = NOREPLY) -> Path:
    repo = Path(root)
    run_git(repo, 'init', '-q')
    for name, text in files.items():
        (repo/name).write_text(text + '\n', encoding='utf8')
    (repo/'binary.bin').write_bytes(b'\0' + SECRETS['token.txt'][1].encode())
    run_git(repo, 'add', '-A')
    run_git(repo, 'commit', '-q', '-m', 'seed', email=email)
    return repo


def scan(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, '-B', str(SCANNER), str(repo)],
                          capture_output=True, text=True)


class PublicScanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix='jev-scan-test-')
        self.addCleanup(self.temporary.cleanup)

    def test_clean_repo_passes(self) -> None:
        repo = make_repo(self.temporary.name, {'notes.txt': 'plain text', '.env.example': 'MODE='})
        result = scan(repo)
        self.assertEqual((result.returncode, result.stdout), (0, ''))

    def test_each_seeded_violation_is_named_by_rule_and_path(self) -> None:
        repo = make_repo(self.temporary.name, {n: text for n, (_, text) in SECRETS.items()})
        result = scan(repo)
        self.assertEqual(result.returncode, 1)
        lines = result.stdout.splitlines()
        for name, (rule, _) in SECRETS.items():
            self.assertIn(f'{name}:1: {rule}', lines)
        self.assertNotIn('binary.bin', result.stdout)

    def test_output_never_contains_matched_values(self) -> None:
        repo = make_repo(self.temporary.name, {n: text for n, (_, text) in SECRETS.items()},
                         email='alice@example.test')
        result = scan(repo)
        self.assertEqual(result.returncode, 1)
        for _, text in SECRETS.values():
            for secret in (text.split()[-1], 'hunter2pass', 'alice'):
                self.assertNotIn(secret, result.stdout + result.stderr)

    def test_non_noreply_commit_email_fails(self) -> None:
        repo = make_repo(self.temporary.name, {'notes.txt': 'plain'}, email='alice@example.test')
        result = scan(repo)
        self.assertEqual(result.returncode, 1)
        self.assertIn('commit-email', result.stdout)


if __name__ == '__main__':
    unittest.main()
