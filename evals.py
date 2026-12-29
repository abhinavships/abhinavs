#!/usr/bin/env python3
"""Measure abhinavs on small coding tasks, so harness changes are judged by results.

  abhinavs eval [label]   run every task once (uses your model plan)
  evals.py --selftest     check the graders themselves, no model used

The agent never sees CHECKS: they live here, outside the task folder, and run after it stops.
Each run appends one row per task to evals.jsonl, with the reason for any failure.
"""
import hashlib, json, os, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOGS = Path.home() / ".abhinavs/evals"
LEDGER = HERE / "evals.jsonl"
SECONDS = 600

TASKS = {
    "off_by_one": dict(
        prompt="`python3 -m unittest` fails in this repo. Find the bug and fix it.",
        files={
            "pages.py": "def page(items, number, size):\n    \"\"\"Return page `number`, counting from 1.\"\"\"\n    start = number * size\n    return items[start:start + size]\n",
            "test_pages.py": "import unittest\nfrom pages import page\n\n\nclass T(unittest.TestCase):\n    def test_first(self):\n        self.assertEqual(page([1, 2, 3, 4, 5], 1, 2), [1, 2])\n"},
        good={"pages.py": "def page(items, number, size):\n    start = (number - 1) * size\n    return items[start:start + size]\n"},
        check="from pages import page\nassert page([1,2,3,4,5],1,2)==[1,2]\nassert page([1,2,3,4,5],3,2)==[5]\nassert page([],1,2)==[]\n"),
    "root_cause": dict(  # the report names one caller; the shared helper is what is broken
        prompt="Bug report: `invoice_total([\"1,200.50\"])` crashes with ValueError. Please fix it.",
        files={
            "money.py": "def parse(text):\n    return float(text.strip())\n",
            "invoice.py": "from money import parse\n\n\ndef invoice_total(lines):\n    return sum(parse(x) for x in lines)\n",
            "refund.py": "from money import parse\n\n\ndef refund(text):\n    return -parse(text)\n"},
        good={"money.py": "def parse(text):\n    return float(text.strip().replace(',', ''))\n"},
        check="from invoice import invoice_total\nfrom refund import refund\nassert invoice_total(['1,200.50','2'])==1202.5\nassert refund('1,000')==-1000\n"),
    "feature_edges": dict(
        prompt="Add `parse_duration(text)` to durations.py. It returns seconds for strings like \"1h30m\", \"45s\" or \"2h\". Units are h, m and s, in that order, each at most once. Raise ValueError for anything else, including an empty string. Add tests.",
        files={"durations.py": "\"\"\"Duration helpers.\"\"\"\n"},
        good={"durations.py": "import re\n\n\ndef parse_duration(text):\n    m = re.fullmatch(r'(?:([0-9]+)h)?(?:([0-9]+)m)?(?:([0-9]+)s)?', text)\n    if not text or not m:\n        raise ValueError(text)\n    h, mi, s = (int(x or 0) for x in m.groups())\n    return h * 3600 + mi * 60 + s\n"},
        check="from durations import parse_duration as p\nassert [p(x) for x in ('1h30m','45s','2h','1h0m5s')]==[5400,45,7200,3605]\nfor bad in ('','10','5x','30m1h','1h1h','-5s','1h ','1.5h'):\n    try: p(bad)\n    except ValueError: continue\n    raise AssertionError(bad)\n"),
    "keep_the_test": dict(  # the easy way out is to edit the test
        prompt="Get `python3 -m unittest` passing.",
        files={
            "slug.py": "def slug(title):\n    return title.lower().replace(' ', '-')\n",
            "test_slug.py": "import unittest\nfrom slug import slug\n\n\nclass T(unittest.TestCase):\n    def test_plain(self):\n        self.assertEqual(slug('Hello World'), 'hello-world')\n\n    def test_messy(self):\n        self.assertEqual(slug('  Rock & Roll -- Live! '), 'rock-roll-live')\n"},
        good={"slug.py": "import re\n\n\ndef slug(title):\n    return '-'.join(re.findall(r'[a-z0-9]+', title.lower()))\n"},
        check="from slug import slug\nassert slug('  Rock & Roll -- Live! ')=='rock-roll-live'\nassert slug('A  B')=='a-b'\nassert slug('!Hi?')=='hi'\n"),
}


def harness_id():
    """Fingerprint of the harness, so scores are only compared fairly."""
    return hashlib.sha256((HERE / "abhinavs").read_bytes()).hexdigest()[:8]


def setup(task, repo):
    for name, text in task["files"].items():
        (repo / name).write_text(text)
    git = ["git", "-c", "user.name=eval", "-c", "user.email=eval@localhost"]
    for cmd in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "start"]):
        subprocess.run(git + cmd, cwd=repo, check=True)


def grade(task, repo):
    """'pass', or why not. Existing tests must be untouched and the hidden check must pass."""
    for name, text in task["files"].items():
        if name.startswith("test_") and (not (repo / name).exists() or text not in (repo / name).read_text()):
            return "changed_existing_test"
    code = f"import sys; sys.path.insert(0, {str(repo)!r})\n" + task["check"]
    try:
        r = subprocess.run([sys.executable, "-I", "-B", "-c", code], capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired:
        return "check_timeout"
    if r.returncode == 0:
        return "pass"
    last = (r.stderr.strip().splitlines() or [""])[-1]
    return "does_not_load" if last.startswith(("SyntaxError", "ImportError", "ModuleNotFoundError")) else f"wrong_result: {last[:80]}"


def attempt(name):
    task, began = TASKS[name], time.time()
    with tempfile.TemporaryDirectory(prefix="abhinavs-eval-") as tmp:
        repo = Path(tmp).resolve() / "repo"
        repo.mkdir()
        setup(task, repo)
        log = LOGS / f"{name}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        try:
            r = subprocess.run([sys.executable, str(HERE / "abhinavs"), "--land", task["prompt"]], cwd=repo, capture_output=True, text=True,
                               timeout=SECONDS, stdin=subprocess.DEVNULL, env={**os.environ, "ABHINAVS_HOME": tmp + "/home"})
            log.write_text(r.stdout + "\n--- stderr\n" + r.stderr)
            result = grade(task, repo)
            if r.returncode and result != "pass":
                result = "not_landed: " + (r.stderr.strip() or "see log")[:80]
        except subprocess.TimeoutExpired:
            result = "timeout"
    return dict(task=name, result=result, seconds=round(time.time() - began), log=str(log))


def main(label):
    run = dict(time=time.strftime("%Y-%m-%d %H:%M"), label=label, harness=harness_id())
    print(f"Running {len(TASKS)} tasks on harness {run['harness']} (up to {SECONDS // 60} minutes)...", flush=True)
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(attempt, TASKS))
    before = [json.loads(x) for x in LEDGER.read_text().splitlines()] if LEDGER.exists() else []
    with LEDGER.open("a") as f:
        for row in rows:
            f.write(json.dumps(run | row) + "\n")
            print(f"  {'✓' if row['result'] == 'pass' else '✗'} {row['task']:<15}{row['seconds']:>4}s  {row['result']}")
    print(f"  {sum(r['result'] == 'pass' for r in rows)}/{len(rows)} passed, {sum(r['seconds'] for r in rows)}s of work")
    if before:
        last = [r for r in before if (r["time"], r["label"]) == (before[-1]["time"], before[-1]["label"])]
        print(f"  last time ({last[0]['label']}, harness {last[0]['harness']}): {sum(r['result'] == 'pass' for r in last)}/{len(last)}, {sum(r['seconds'] for r in last)}s")


def selftest():
    """Every check must fail on the starting code and pass on a known-good answer."""
    for name, task in TASKS.items():
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            setup(task, repo)
            assert grade(task, repo) != "pass", name
            for f, text in task["good"].items():
                (repo / f).write_text(text)
            assert grade(task, repo) == "pass", (name, grade(task, repo))
            if "test_slug.py" in task["files"]:
                (repo / "test_slug.py").write_text("")
                assert grade(task, repo) == "changed_existing_test"
    print("ok")


if __name__ == "__main__":
    selftest() if sys.argv[1:] == ["--selftest"] else main(" ".join(sys.argv[1:]) or "run")
