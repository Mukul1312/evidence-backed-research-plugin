# Where a research lives

Read this before writing the first file of a research, and again when finishing its report.

## The rule

One research is one folder. That folder sits inside the project's **research home**, and the home's index lists it. A research never starts a new folder at the top of a repository.

The rule was missing until 7 December 2026. By then four researches for one repository had each made a folder at its top (`research/`, `research-system-design/`, `research-memory-per-project/`, `research-question-format/`). The first had taken the plain name, so the others could not go inside it, and nothing listed them. Putting it right, for those four and one more folder of reading notes, meant moving 515 files and rewriting 62 links and mentions.

## Find the home, in this order

1. **The user named a place.** Use it.
2. **The project has a research home.** A folder that holds earlier research: `research/`, `docs/research/`, or a place the project's own instructions name (`CLAUDE.md`, `AGENTS.md`, a README, a handoff note). Read its index first: its rules for names and layout come before the defaults below. If it has no index, write one that lists what is there, and say so.
3. **The project has research and no home:** folders or reports scattered at the top, or among other documents. Do not add another beside them, and do not move them: permission to research does not cover moving files. Create the home as in 4, list the scattered ones in its index under the paths they have, and tell the user they could be moved there.
4. **No research yet.** Create the home once: `docs/research/` when the project keeps its documents under `docs/`, otherwise `research/` at the top. Write its index with this research as the first row.
5. **No repository, or a research that serves no single project.** If the working folder is itself a research home, use it. Otherwise ask the user where it goes, once, before the first search. When nobody can be asked, use `research/` in the working folder and say so in the report.

Then tell the user the folder, in one line, before the first search. A wrong place costs one sentence to correct then, and a move of every file later.

## Name the folder

`R{n}-{topic}`. `n` is one more than the highest number in the index, and a number is never used twice. `topic` is two to four plain lower-case words joined by hyphens that name the question, not the method: `R4-payment-retries`, not `R4-research` or `R4-web-search`.

A home whose index gives another rule (dates, ticket ids) keeps it. In a home with earlier entries and no stated rule, name the new one as they are named.

## Inside the folder

This is the default; a home's index may set its own. Leave out what a research has no use for. The report is always `index.md`, and the smallest research is `index.md` and `link-audit.md`.

| File | What it is |
|---|---|
| `index.md` | The report: the one page a reader opens |
| `link-audit.md` | Every link the tools returned, built by `scripts/link_audit.py` ([the link audit reference](link-audit.md)) |
| `working-notes.md` | The decision the research serves, its criteria, what was already read, and the working source ledger when there are no branches |
| `RESUME.md` | Where the research stands and how to pick it up in a new session. Written at the start and kept current, because a session can stop at any moment |
| `_PROTOCOL.md` | When delegating: the instructions the agents were given |
| `_handbacks.md`, `parent-checks.md` | When delegating: what each branch handed back, and what the parent checked against the sources |
| `{letter}-{branch}/` | When delegating, one folder for each branch: `00-summary.md`, `_ledger.md`, and one note for each source, `{ID}-{slug}.md` |
| `later/` | Whatever is added after the report is finished: a follow-up check, a trial, a further link audit |

Every page a research writes goes inside its folder; the one exception is its row in the home's index. Copies of sources are kept as [the evidence contract](evidence-contract.md) says, not here. A follow-up that answers the same question goes in that research's `later/`, not in a new folder. A new question is a new research.

In the link audit's commands, the report folder is this folder:

```
python <skill directory>/scripts/link_audit.py write --out <research folder>/link-audit.md \
    --pages <research folder>/index.md --notes <research folder>
python <skill directory>/scripts/link_audit.py check --against <research folder>
```

`--pages` names the report alone, so the audit can tell a link the report names from one that only a note names.

## The home's index

`README.md` in the home, or the index the home already has. One row for each research: its folder, linked to its report; the question in one line; its state (running, or the day it finished); what it holds; and what to read first. Under the table, two or three lines saying that a new research goes in a folder here and how it is named, so that the next session does the same, with this skill or without it.

Add the row when the research starts, with the state "running", and update it when the report is finished. A research that was interrupted is then still listed.
