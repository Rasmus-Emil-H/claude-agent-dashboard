---
name: agent-dashboard
description: Live local dashboard of the Claude Code agents running on this machine. One card per subagent with its status (running, idle, done), the session it belongs to, the git worktree and branch it works in, commits ahead and uncommitted changes, and a live output window of its latest tool calls, messages and errors. Header shows agent counts, Claude usage and free disk. Optional port mode adds percent of a source repo ported, a per-file port map and the most-blocking unported pieces. Use when the user wants to see, watch or check on several agents working in parallel, asks what the agents are doing, wants an overview or dashboard of background agents, or is running a port or migration with agents.
---

# Agent dashboard

A one-file Python server (stdlib only, plus `git`) that shows what every Claude Code subagent on this machine is doing.

## Run it

```bash
python3 <skill-dir>/scripts/agentboard.py --repo ~/code/app
```

Start it with the Bash tool's `run_in_background`, then open `http://127.0.0.1:8765` (macOS: `open http://127.0.0.1:8765`). It listens on localhost only and refreshes every 3 seconds. Stop it with `pkill -f agentboard.py`.

`--repo` is the git repo whose worktrees the agents work in (default: the current directory). Other options:

| Option | Default | What it sets |
|---|---|---|
| `--base` | `main` | Branch to count commits ahead of |
| `--hours` | `12` | How far back an agent counts as recent |
| `--port` | `8765` | Port to listen on |
| `--transcripts` | `~/.claude/projects/*/*/subagents/agent-*.jsonl` | Where the agent transcripts are |

## What it shows

- **Header:**
  - agents running, idle and done;
  - Claude usage per rolling window, if a statusline writes `~/.claude/usage-latest.json` with `rate_limits` (amber at 70%, red at 85%);
  - free disk space on the repo's volume (amber under 40 GB, red under 20 GB, since parallel worktrees' build output adds up fast);
  - the base branch's HEAD and the last refresh time.
- **Active agents:** one card per running subagent. Idle and finished ones (transcript changed within `--hours`) fold into a collapsed "Idle and finished" section below. Each card has:
  - **status:**
    - running: active in the last 3 minutes;
    - done: it handed its result back;
    - idle: neither of the above.
  - **session:** the project and session it belongs to.
  - **worktree:** found from the paths in its tool calls, with the branch, commits ahead of `--base` and uncommitted files.
  - **first prompt line.**
  - **output window:** its last tool calls (`▸`), messages (`›`) and errors (`✗`). It stays scrolled to the bottom unless you scroll up.
- **Worktrees:** every worktree of `--repo`, with its branch, commits ahead, uncommitted files and last commit.

## Port mode

For a port or rewrite where the target repo mirrors the source's layout, add `--source`:

```bash
python3 <skill-dir>/scripts/agentboard.py --repo ~/code/new-app --source ~/code/old-app
```

This adds:
- **Ported percentage in the header:** the percent of source functions and tests ported.
- **Port map:** a row per source directory with a cell per file (done, partial, stubs only, or missing). Hover a cell for the source file → target file and the counts.
- **Most wanted:** the classes or methods named in stub messages and ignore reasons, ranked by how much they block. These are what to port next.

How it measures:
- **Mapping:** each source file maps to the same path in the target. Pass `--map source_prefix=target_prefix` to remap folders (first match wins). Path segments are converted to snake_case and the extension is swapped; matching ignores `_`, `-` and case.
- **Language presets:** `--source-ext` and `--target-ext` (default `.php` and `.rs`) pick the function and test patterns. Presets exist for `.php`, `.rs`, `.py`, `.go`, `.ts`, `.js`, `.rb`, `.java`, `.kt` and `.cs`. Override them with `--source-fn`, `--target-fn`, `--source-test`, `--target-test` and `--ignored`.
- **Ported:** target functions minus stubs, capped at the source file's count. A stub is a function containing `--marker` (default `is not ported`).
- **Tests:** source cases against active (not skipped) target tests.
- **Most wanted:** counts what stubs and skipped tests say they are waiting for (`--wanted`, default `needs <Name>`).
- **Files:** only tracked or non-ignored files (`git ls-files`).

The numbers only mean something if the port mirrors the source and marks every gap. `references/porting-rules.md` is a template for the target repo's `AGENTS.md` and agent briefs.

## Limits

- **Transcript format:** agent detection reads Claude Code's internal transcript files, whose format may change. If cards stop showing events, check the JSONL keys: `type`, and `message.content[]` with `tool_use`, `tool_result` and `text`.
- **Worktree detection:** an agent's worktree is guessed from the paths in its recent tool calls. An agent that hops between worktrees shows whichever it named most.
- **Port mode counts functions, not behaviour.** The ported tests are what check behaviour.
