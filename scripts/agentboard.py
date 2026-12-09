#!/usr/bin/env python3
import argparse
import collections
import glob
import html
import http.server
import json
import os
import pathlib
import re
import shutil
import subprocess
import threading
import time

parser = argparse.ArgumentParser(description="Live dashboard of the Claude Code agents running on this machine, optionally with a port's progress.")
parser.add_argument("--repo", default=".", help="git repo whose worktrees agents work in (default: current directory)")
parser.add_argument("--source", help="port mode: repo being ported from")
parser.add_argument("--target", help="port mode: repo being ported to (mirrors the source's layout); defaults to --repo")
parser.add_argument("--base", default="main", help="target branch that finished work merges into")
parser.add_argument("--port", type=int, default=8765)
parser.add_argument("--map", action="append", default=[], help="source_prefix=target_prefix, first match wins (default: same layout)")
parser.add_argument("--source-ext", default=".php", help="extension of source files; picks the function/test patterns")
parser.add_argument("--target-ext", default=".rs", help="extension of target files; picks the function/test patterns")
parser.add_argument("--source-fn", help="regex for a source function (default: preset for --source-ext)")
parser.add_argument("--target-fn", help="regex for a target function (default: preset for --target-ext)")
parser.add_argument("--source-test", help="regex for a source test case (default: preset)")
parser.add_argument("--target-test", help="regex for a target test case (default: preset)")
parser.add_argument("--ignored", help="regex for a skipped target test (default: preset)")
parser.add_argument("--marker", default="is not ported", help="text every unported stub contains")
parser.add_argument("--wanted", default=r"needs ([A-Z]\w*(?:(?:::|\.)\w+)?)", help="regex whose first group names what a stub or skipped test is waiting for")
parser.add_argument("--transcripts", default="~/.claude/projects/*/*/subagents/agent-*.jsonl")
parser.add_argument("--hours", type=float, default=12, help="show agents active within this many hours")
parser.add_argument("--usage", default="~/.claude/usage-latest.json", help="optional statusline JSON with rate_limits")
args = parser.parse_args()

PRESETS = {
    ".php": (r"^\s*(?:(?:public|protected|private|static|final|abstract)\s+)*function\s+(\w+)\s*\(", r"function\s+test\w+\s*\(|#\[Test\]", r"markTestSkipped|markTestIncomplete"),
    ".rs": (r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:const\s+)?(?:unsafe\s+)?fn\s+(\w+)", r"#\[(?:\w+::)?test\]", r"#\[ignore"),
    ".py": (r"^\s*(?:async\s+)?def\s+(\w+)", r"^\s*(?:async\s+)?def\s+test_\w+", r"@(?:pytest\.mark\.)?skip|@unittest\.skip"),
    ".go": (r"^func\s+(?:\([^)]*\)\s*)?(\w+)", r"^func\s+Test\w+", r"t\.Skip\("),
    ".ts": (r"^\s*(?:export\s+)?(?:async\s+)?function\s+(\w+)|^\s*(?:public|private|protected|static|async|\s)*(\w+)\s*\([^)]*\)\s*(?::[^{]+)?\{", r"\b(?:it|test)\(", r"\b(?:it|test|describe)\.skip\(|\bx(?:it|test)\("),
    ".js": (r"^\s*(?:export\s+)?(?:async\s+)?function\s+(\w+)|^\s*(?:static\s+|async\s+)*(\w+)\s*\([^)]*\)\s*\{", r"\b(?:it|test)\(", r"\b(?:it|test|describe)\.skip\(|\bx(?:it|test)\("),
    ".rb": (r"^\s*def\s+(?:self\.)?(\w+[?!]?)", r"^\s*(?:it|test)\s+['\"]|^\s*def\s+test_\w+", r"^\s*(?:skip|xit|pending)\b"),
    ".java": (r"^\s*(?:(?:public|protected|private|static|final|abstract|synchronized)\s+)*[\w<>\[\],\s]+\s+(\w+)\s*\([^)]*\)\s*(?:throws[^{]+)?\{", r"@Test\b", r"@(?:Disabled|Ignore)\b"),
    ".kt": (r"^\s*(?:(?:public|private|protected|internal|override|suspend|open)\s+)*fun\s+(?:<[^>]+>\s*)?(?:\w+\.)?(\w+)", r"@Test\b", r"@(?:Disabled|Ignore)\b"),
    ".cs": (r"^\s*(?:(?:public|private|protected|internal|static|virtual|override|async|abstract)\s+)+[\w<>\[\],?\s]+\s+(\w+)\s*\(", r"\[(?:Fact|Test|TestMethod|Theory)\b", r"Skip\s*="),
}
source_preset = PRESETS.get(args.source_ext, PRESETS[".php"])
target_preset = PRESETS.get(args.target_ext, PRESETS[".rs"])
args.source_fn = args.source_fn or source_preset[0]
args.target_fn = args.target_fn or target_preset[0]
args.source_test = args.source_test or source_preset[1]
args.target_test = args.target_test or target_preset[1]
args.ignored = args.ignored or target_preset[2]

REPO = pathlib.Path(args.repo).expanduser().resolve()
SOURCE = pathlib.Path(args.source).expanduser().resolve() if args.source else None
TARGET = pathlib.Path(args.target).expanduser().resolve() if args.target else REPO
MAPS = [m.split("=", 1) for m in args.map] or [["", ""]]
SOURCE_FN, TARGET_FN = re.compile(args.source_fn, re.M), re.compile(args.target_fn, re.M)
SOURCE_TEST, TARGET_TEST, IGNORED = re.compile(args.source_test), re.compile(args.target_test), re.compile(args.ignored)
WANTED = re.compile(args.wanted)
SKIP_DIRS = {"vendor", "node_modules", "target", ".git", "storage", "bootstrap"}


def snake(segment):
    segment = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", segment)
    segment = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", segment)
    segment = re.sub(r"([A-Za-z])([0-9])", r"\1_\2", segment)
    return segment.replace("-", "_").lower()


def key(path):
    return re.sub(r"[_\-]", "", str(path).lower())


def files(root, ext):
    listed = subprocess.run(["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard", f"*{ext}"], capture_output=True, text=True).stdout
    for rel in listed.splitlines():
        if not set(rel.split("/")) & SKIP_DIRS:
            yield root / rel


def read(path):
    try:
        return path.read_text(errors="replace")
    except OSError:
        return ""


def target_for(rel):
    for src, dst in MAPS:
        if rel.startswith(src):
            rest = rel[len(src):-len(args.source_ext)]
            return dst + "/".join(snake(p) for p in rest.split("/")) + args.target_ext
    return None


def port_map():
    targets = {key(p.relative_to(TARGET).with_suffix("")): p for p in files(TARGET, args.target_ext)}
    groups = collections.OrderedDict()
    totals = collections.Counter()
    for path in sorted(files(SOURCE, args.source_ext)):
        rel = str(path.relative_to(SOURCE))
        mapped = target_for(rel)
        if mapped is None:
            continue
        text = read(path)
        is_test = bool(SOURCE_TEST.search(text))
        want = len(SOURCE_TEST.findall(text)) if is_test else max(len(SOURCE_FN.findall(text)), 1)
        found = targets.get(key(pathlib.Path(mapped).with_suffix("")))
        have = stubs = 0
        if found:
            body = read(found)
            if is_test:
                have = max(len(TARGET_TEST.findall(body)) - len(IGNORED.findall(body)), 0)
                stubs = len(IGNORED.findall(body))
            else:
                stubs = body.count(args.marker)
                have = max(len(TARGET_FN.findall(body)) - stubs, 0)
        done = min(have, want)
        status = "missing" if not found else "done" if done >= want else "stub" if done == 0 else "partial"
        group = "/".join(rel.split("/")[:-1][:2]) or "."
        g = groups.setdefault(group, {"name": group, "want": 0, "done": 0, "files": []})
        g["want"] += want
        g["done"] += done
        g["files"].append({"source": rel, "target": str(found.relative_to(TARGET)) if found else mapped, "want": want, "done": done, "stubs": stubs, "status": status})
        totals["tests_want" if is_test else "code_want"] += want
        totals["tests_done" if is_test else "code_done"] += done
        totals[status] += 1
    wanted = collections.Counter()
    for p in files(TARGET, args.target_ext):
        for m in WANTED.finditer(read(p)):
            wanted[m.group(1)] += 1
    return {"groups": list(groups.values()), "totals": totals, "wanted": wanted.most_common(15)}


def git(*cmd, cwd=REPO):
    try:
        return subprocess.run(["git", "-C", str(cwd), *cmd], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def worktrees():
    trees, current = [], {}
    for line in git("worktree", "list", "--porcelain").splitlines() + [""]:
        if not line:
            if current:
                trees.append(current)
            current = {}
        elif line.startswith("worktree "):
            current["path"] = line[9:]
        elif line.startswith("branch "):
            current["branch"] = line[7:].removeprefix("refs/heads/")
    for t in trees:
        branch = t.get("branch", "")
        t["ahead"] = int(git("rev-list", "--count", f"{args.base}..{branch}").strip() or 0) if branch else 0
        t["dirty"] = len(git("status", "--porcelain", cwd=t["path"]).splitlines())
        t["last"] = git("log", "-1", "--format=%cr · %s", cwd=t["path"]).strip()
    return trees


def tail_lines(path, size=400_000):
    with open(path, "rb") as f:
        f.seek(max(os.path.getsize(path) - size, 0))
        return f.read().decode(errors="replace").splitlines()[1:]


def first_prompt(path):
    with open(path, errors="replace") as f:
        for line in f:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            content = entry.get("message", {}).get("content")
            if entry.get("type") == "user" and content:
                text = content if isinstance(content, str) else " ".join(c.get("text", "") for c in content if isinstance(c, dict))
                return " ".join(text.split())[:240]
    return ""


def describe(item):
    data = item.get("input") or {}
    detail = data.get("description") or (data.get("command") or "").split("\n")[0] or data.get("file_path") or data.get("pattern") or data.get("summary") or ""
    return (f"▸ {detail}" if data.get("description") else f"▸ {item.get('name')}: {detail}")[:220]


def agents(trees):
    cutoff = time.time() - args.hours * 3600
    paths = [p for p in glob.glob(os.path.expanduser(args.transcripts)) if os.path.getmtime(p) > cutoff]
    out = []
    for path in sorted(paths, key=os.path.getmtime, reverse=True):
        events, mentions, handed_back = [], collections.Counter(), False
        for line in tail_lines(path):
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            content = entry.get("message", {}).get("content")
            if not isinstance(content, list):
                continue
            for item in content:
                if not isinstance(item, dict):
                    continue
                if entry.get("type") == "assistant" and item.get("type") == "text" and item.get("text", "").strip():
                    events.append("› " + " ".join(item["text"].split())[:220])
                elif item.get("type") == "tool_use":
                    handed_back = item.get("name") == "SubagentHandback"
                    events.append(describe(item))
                    blob = json.dumps(item.get("input", {}))
                    for t in trees:
                        for spelled in {t["path"], t["path"].replace(str(pathlib.Path.home()), "~")}:
                            mentions[t["path"]] += len(re.findall(re.escape(spelled) + r"(?![\w-])", blob))
                elif item.get("type") == "tool_result" and item.get("is_error"):
                    text = item.get("content")
                    text = text if isinstance(text, str) else " ".join(c.get("text", "") for c in text or [] if isinstance(c, dict))
                    events.append("✗ " + " ".join(text.split())[:200])
        age = time.time() - os.path.getmtime(path)
        tree = next((t for t in trees if t["path"] == (mentions.most_common(1)[0][0] if mentions and mentions.most_common(1)[0][1] else None)), None)
        project = pathlib.Path(path).parents[2].name.lstrip("-").split("-")
        out.append({
            "id": pathlib.Path(path).stem.removeprefix("agent-"),
            "session": "/".join(project[-2:]) + " · " + pathlib.Path(path).parents[1].name[:8],
            "status": "running" if age < 180 and not handed_back else "done" if handed_back else "idle",
            "age": int(age),
            "prompt": first_prompt(path),
            "tree": tree,
            "events": events[-14:],
        })
    return out


def header():
    disk = shutil.disk_usage(REPO)
    usage = {}
    try:
        limits = json.load(open(os.path.expanduser(args.usage))).get("rate_limits", {})
        usage = {k: v.get("used_percentage") for k, v in limits.items() if isinstance(v, dict)}
    except (OSError, ValueError):
        pass
    return {"source": str(SOURCE) if SOURCE else None, "target": str(TARGET), "base": args.base, "disk_free_gb": round(disk.free / 1e9), "usage": usage, "head": git("log", "-1", "--format=%h %s", args.base).strip()}


state = {"map": None, "map_at": 0}
lock = threading.Lock()


def snapshot():
    with lock:
        if SOURCE and time.time() - state["map_at"] > 30:
            state["map"], state["map_at"] = port_map(), time.time()
        if time.time() - state.get("trees_at", 0) > 10:
            state["trees"], state["trees_at"] = worktrees(), time.time()
        trees = state["trees"]
        return {"header": header(), "map": state["map"], "worktrees": trees, "agents": agents(trees), "at": time.strftime("%H:%M:%S")}


PAGE = pathlib.Path(__file__).with_name("agentboard.html")


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/state":
            body, kind = json.dumps(snapshot()).encode(), "application/json"
        elif self.path == "/":
            title = f"{SOURCE.parent.name}/{SOURCE.name} → {TARGET.parent.name}/{TARGET.name}" if SOURCE else "Claude Code agents"
            body, kind = PAGE.read_text().replace("{{TITLE}}", html.escape(title)).encode(), "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    print(f"agentboard on http://127.0.0.1:{args.port}", flush=True)
    http.server.ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
