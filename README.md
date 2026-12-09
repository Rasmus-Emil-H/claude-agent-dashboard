# agent-dashboard

A live local dashboard of the [Claude Code](https://claude.com/claude-code) agents running on your machine: what each one is doing right now, which branch it works on, and how far the overall job has come.

![Dashboard showing four running agents with live output, port progress, a port map and the most-wanted list](assets/screenshot.png)

- **Active agents:** one card per running subagent, with:
  - its git branch, commits ahead and uncommitted files;
  - the session it belongs to and its prompt;
  - a live output window of its latest tool calls (`▸`), messages (`›`) and errors (`✗`).

  Idle and finished agents fold into a collapsed section below.
- **Header:** agents running, idle and done; Claude usage per rolling window; free disk space; the base branch's HEAD.
- **Worktrees:** every worktree of the repo, with its branch, commits ahead, uncommitted files and last commit.
- **Port mode** (optional): when the agents are porting or rewriting a codebase into a mirrored layout, this adds:
  - the percent of source functions and tests ported;
  - a port map with one cell per source file;
  - a "most wanted" list of the unported pieces that block the most code.

It is one Python file using only the standard library, plus `git`, and a static HTML page. Nothing to install, no build step. It listens on `127.0.0.1` only.

## Install

As a Claude Code skill, so Claude starts it when you ask what your agents are doing:

```bash
git clone <this repo> ~/.claude/skills/agent-dashboard
```

Or run it directly; the script doesn't depend on Claude Code beyond reading its transcript files.

## Run

```bash
python3 ~/.claude/skills/agent-dashboard/scripts/agentboard.py --repo ~/code/my-app
open http://127.0.0.1:8765
```

| Option | Default | What it sets |
|---|---|---|
| `--repo` | current directory | git repo whose worktrees the agents work in |
| `--base` | `main` | branch to count commits ahead of |
| `--hours` | `12` | how far back an agent counts as recent |
| `--port` | `8765` | port to listen on |
| `--transcripts` | `~/.claude/projects/*/*/subagents/agent-*.jsonl` | where Claude Code writes subagent transcripts |
| `--usage` | `~/.claude/usage-latest.json` | optional JSON with `rate_limits.<window>.used_percentage`; a status line script can write it from the data Claude Code passes it |

The page refreshes every 3 seconds.

## Port mode

```bash
python3 scripts/agentboard.py --repo ~/code/new-app --source ~/code/legacy-app \
  --source-ext .php --target-ext .rs --map app/=src/
```

- **Mapping:** each source file maps to the target path with the same layout. Pass `--map source_prefix=target_prefix` to remap folders; the first match wins. Each path segment is converted to snake_case, and the lookup ignores `_`, `-` and case.
- **Language presets:** function and test patterns come from presets for `.php`, `.rs`, `.py`, `.go`, `.ts`, `.js`, `.rb`, `.java`, `.kt` and `.cs`. Override them with `--source-fn`, `--target-fn`, `--source-test`, `--target-test` and `--ignored`.
- **Ported functions:** a target function counts as ported unless it contains the stub marker (`--marker`, default `is not ported`). Skipped target tests don't count.
- **Most wanted:** collects what stubs and skipped tests say they are waiting for (`needs <Name>` by default; change it with `--wanted`).

The percentages are only honest if the port mirrors the source and marks every gap. [`references/porting-rules.md`](references/porting-rules.md) is a template for your `AGENTS.md` or `CLAUDE.md`, and for agent briefs.

## Limits

- **Agent detection** reads Claude Code's transcript files, whose format is internal and may change.
- **An agent's worktree** is guessed from the paths in its recent tool calls.
- **Port mode** counts functions, not behaviour. Ported tests are what check behaviour.
