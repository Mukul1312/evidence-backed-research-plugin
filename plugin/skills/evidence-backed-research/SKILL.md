---
name: evidence-backed-research
description: Use when a technical investigation, literature review, framework comparison, or project evaluation needs full-paper reading, implementation evidence, and a transparent source trail, especially when search summaries cannot support the decision.
---

# Evidence-backed research

Make a project decision traceable to material actually inspected. Keep source claims, implementation observations, and your recommendations distinct. Scale the investigation to the question; a single factual lookup does not need this workflow.

## 1. Frame the decision

Read the relevant project instructions, facts, documentation, and code. State the decision, success criteria, operating context, and unresolved questions. Reuse answers already present. Respect requested scope, research depth, time, and destination. Report layout stays adaptable; research authorization does not authorize implementation or external publication.

## 2. Start the evidence trail

Settle where this research lives before writing its first file. One research is one folder, inside the project's research home and listed in that home's index; never start a new folder at the top of a repository for a research. Use the place the user named; otherwise the project's existing home and its rules; otherwise create the home once. Read [the research folder reference](references/research-folder.md) for how to find or create the home, name the folder and lay it out. Tell the user the folder before the first search.

In that folder, before searching, establish a working source ledger and URL audit using [the evidence contract](references/evidence-contract.md). Update them as tools return results. Preserve source versions, meaningful locators, retrieval attempts, coverage, and claim evidence. A source can have a failed download and a successful extraction; preserve both observations.

## 3. Discover and divide

Prefer Exa for focused discovery and Firecrawl for full-page/PDF extraction when available. Discover the actual tools exposed by the runtime; tool names and available capabilities differ between Codex and Claude, and between a plugin and a connector. An ordinary search call is not an autonomous research-agent run. When Exa or Firecrawl is missing, it is a hosted server not yet connected in this environment: before the first search, tell the user which one and how to connect it, from [the connecting tools reference](references/connecting-tools.md). If they go on without it, use a suitable available alternative and disclose the access limitation in the report.

Delegate independent research questions when supported and permitted. Choose branches by uncertainty, such as empirical papers, domain failure modes, and implementation verification. Read [the delegation contract](references/delegation-contract.md) when delegating. Keep synthesis and duplicate control with the parent; a small task can be done sequentially.

## 4. Read the evidence

Prioritize original papers, official documentation, and upstream repositories. Retrieve the complete selected paper, including methods, results, discussion, limitations, and references. Read in ordered chunks when extraction or context limits truncate it; record gaps rather than treating an abstract as a completed read.

Track supplements separately. Inspect figures, tables, and scanned pages visually when the conclusion depends on them. Captions do not establish access to the image. When neither reader can open a public page that matters, read it in a separate, empty browser with `python <this skill's directory>/scripts/browser_read.py --out <research folder>/browser-reads <url>`, before calling it inaccessible. Read [the browser reading reference](references/browser-reading.md) first: it gives the order to try, the paid route for Reddit, and where to stop. A CAPTCHA, sign-in page or block is the site's answer, not something to get around. Label inaccessible or partially extracted material explicitly. Freeze the paper version being analyzed; record later versions separately.

For repositories, pin a commit and inspect relevant implementation paths, normalization, matching, dependencies, and tests. A directory listing establishes filenames, not source review. A dataset card establishes documentation, not dataset inspection. Distinguish advertised features, read code, and executed behavior. Use a small synthetic probe when it resolves a material uncertainty and is within scope; label its limits.

## 5. Reconcile and decide

Link consequential claims to source IDs and locators. Check metric definitions, denominators, datasets, comparators, and numerical values before comparing results. Record contradictory evidence and separate demonstrated results from transfer assumptions. Verify decisive delegated claims against their cited excerpts or original material. Recommend what fits the project and specify what remains unvalidated; avoid an unsupported universal or state-of-the-art winner.

## 6. Document and verify

Write the report into the research folder settled in section 2, following the requested destination and existing repository conventions. When layout is unsettled, keep the evidence in the working ledger and propose an adaptable report structure. A useful default is a concise decision report, source-by-source evidence notes, and a separate link audit, laid out as [the research folder reference](references/research-folder.md) lists; combine them if requested. Keep the home's index in step: this research's row says what it asked, its state and where its report is. Preserve existing research when extending it; a follow-up to a finished research goes inside that research's folder, not in a new one.

Publish a link audit with every report. It lists every link a tool returned or was asked for, opened or not. A list of the sources used is not a link audit. Build it from the session's tool records, never from memory or from an agent's own list. In Claude Code or Codex, run `python <this skill's directory>/scripts/link_audit.py write --out <audit file> --pages <report folder> --notes <working notes>` (in Codex, add `--runtime codex`; for pages read through a browser, add `--also-read` with the `browser-reads` folder), link the audit from the report, and state its counts there: links returned, opened, and seen only as search excerpts. Then run `python <this skill's directory>/scripts/link_audit.py check --against <report folder>` (with the same options again). The work is not complete while that check fails. Read [the link audit reference](references/link-audit.md) for scope, limits and other runtimes.

Verify citations, versions, claim locators, access/read labels, counts, and material gaps. Run appropriate document checks. Stop when the decision has sufficient evidence or remaining access limits are explicit; do not grow the bibliography for its own sake. Describe coverage as recoverable evidence when records are incomplete, and report completion without claiming unseen material was read.
