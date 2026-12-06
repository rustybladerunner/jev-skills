# Public Jev work

Read README.md, STYLE.md, and PUBLICATION.md. Use the writing guide for all
new public-facing prose; keep commands, measured results, and restrictions exact.
Before every public push or release, run `python -B tools/public_scan.py` with
`PUBLIC_DENYLIST` set (PUBLICATION.md step 2 lists what it enforces). Then review
what it can't: the exact content, newly reachable history, commit and tag
messages, logs, evidence, archives and attachments. A clean scan does not approve
publication. Do not publish unresolved findings or raw private data.
Use synthetic examples or reviewed aggregates, preserve attribution, and retain
the experimental-status and evidence limitations. Report what was checked.

No model calls, installs, spending or publication by default. Follow the user's
actual authorization and run affected offline checks.
