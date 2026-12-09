# Porting rules template

Paste this into the target repo's `AGENTS.md` or `CLAUDE.md`, and fill in the language pair and the mapping table.

## Same repo, new language

The team that knows the source repo has to find every class, function and test in the target where the source has it, under the same name. The port is not a redesign.

| Source | Target |
|---|---|
| `app/<Dir>/<Class>.php` | `src/<dir>/<class>.rs` |
| `tests/<Suite>/<Name>Test.php` | `tests/<suite>/<name>_test.rs` |

### 1:1 means 1:1

- **One source class, one target file, same place.**
  - A subclass gets its own file under its base's folder, as in the source.
  - Never fold subclasses into one `match`, switch or enum.
- **Inheritance:** if the target language lacks inheritance:
  - The base's overridable methods become a trait or interface named after the base. The source's base bodies are its defaults.
  - Each subclass implements exactly what its source class overrides.
  - The base resolves the subclass the way the source does.
- **Every function keeps its source name,** in the target's casing. It also keeps whether it is static, its parameter order and its meaning.
  - Optional parameters become an optional type in the same position.
  - Nullable returns become an optional type.
  - Throwing functions return a result or error type.
- **Same order as the source file,** so the two can be read side by side.
  - Don't merge, split or rename functions.
- **A name the target can't use** (it collides with a generated or reserved item) keeps its source name. Move it into an extension trait or interface rather than renaming it.
- **The mirror is the structure, not the code style.** Inside a function, write the target language idiomatically. Keep the same behaviour, but don't transliterate line by line.
- **Shared helpers have one home.** Check the base branch before writing a helper outside your own files. Extend that one copy rather than starting a second.
- **Request-scoped state** (current user, admin, locale) also has one port, which every caller uses. Never add a parameter or hard-code an answer in one function.
- **Can't port it? Say so; never approximate.**
  - Keep the function, in its place, failing with `"<Class>::<method> is not ported: <reason>"`.
  - Keep its tests, ignored with `needs <Class>::<method> ported`.
  - A function that returns something plausible but different is worse than one that errors.

### Tests

- A unit isn't ported until the source tests covering it are ported next to it, case for case, under the mirrored path.
- Tests that compare target output with the source's live output are extra, and live apart from the mirrored suite.

### Agents

- One worktree and branch per agent, cut from the base branch.
- One commit per source file, so work can be cherry-picked and an interrupted agent loses at most one file.
- Each agent rebases onto the base and reuses shared files that landed there before it reports.
- Keep at most about four compiling agents at once. Each worktree's build output can reach gigabytes.
