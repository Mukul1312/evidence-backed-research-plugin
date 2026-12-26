# Evidence and provenance contract

Use this contract during research and when auditing or extending an existing report. The serialized format and final document layout can follow the project. Stable IDs and independent evidence dimensions matter more than a particular filename or schema.

## Source record

For each material source, retain:

- Stable source ID, title, authors/organization, publication and access dates where known, canonical URL, and version. For code, retain repository, commit, and relevant file paths; for datasets, the revision and what was actually inspected.
- The question it informs and why it was selected, rejected, or left pending.
- Retrieval attempts: exact requested URL, tool/method, outcome, and the available local artifact or excerpt. Record timestamps when observed; do not invent historical times.
- Read coverage: main text sections/pages read, missing extraction ranges, tables/figures inspected, and separate supplement coverage. Include who read the material when delegated.
- Consequential findings with section/page/table/code-line locators and short supporting excerpts or faithful notes. Preserve denominators, metric definitions, population, comparison, and uncertainty for numerical findings.
- Limitations, conflicting evidence, transfer assumptions, and which report claims the source supports.

Keep copyrighted source artifacts in an appropriate working location when permitted; publish links and concise evidence notes rather than copying entire papers into a report. Retain enough task-scoped evidence to survive context compaction. Do not depend solely on ephemeral tool caches.

## URL observation record

Capture URLs as they appear in research tool responses, not only the final citations. Preserve variants and discovered provenance. Decode markup escapes and separate Markdown delimiters; avoid manufacturing broken URLs through a broad regex. If automated extraction cannot parse a returned fragment, retain it as an incomplete string with that label.

Record discovery, access, and reading independently:

| Dimension | Examples                                                                                   |
| --------- | ------------------------------------------------------------------------------------------ |
| Discovery | Search hit, embedded reference, API tree entry, source permalink constructed in the report |
| Access    | Not requested, requested, returned content, failed request, unresolved outcome             |
| Reading   | Not read, metadata only, partial text, full main text, specific code files reviewed        |

These are observations at a particular time/by a particular researcher. An initially unopened reference may later be fully read. Merge exact duplicate URL entries while retaining their observations. Different URL variants can point to the same source ID. Do not infer that a redirect destination or embedded link was independently requested.

The published link audit lists every link a tool returned or was asked for: search results nobody opened, rejected candidates and failed retrievals included. A list of the sources used is not a link audit; label it as what it is and publish the audit beside it. State how many links were returned, how many were opened, and how many were seen only as search excerpts. Returned and unopened is not rejected: say which it was.

Links that merely appear inside the text of a fetched page (navigation, assets, author pages, public API examples, URI templates) are a separate class. Include them when the user asks for every discovered link, separately from substantive sources; otherwise say that they are left out. A URI template is not an actual endpoint request. Omit secrets or private access tokens; label redaction without publishing them. Use task-scoped research records rather than unrelated conversation or browser histories.

## Example: preserve a failed attempt and a partial success

This fictional record describes extraction coverage, not scientific findings:

```json
{
  "source_id": "P3-S1",
  "url": "https://papers.example.org/p3/supplement.docx",
  "discovered_in": { "source_id": "P3", "locator": "Supplementary materials" },
  "attempts": [
    { "method": "direct download", "outcome": "failed", "detail": "HTTP 403" },
    { "method": "document extractor", "outcome": "text returned" }
  ],
  "coverage": {
    "read": "Tables S1-S3 and surrounding extracted text",
    "images": "captions available; image contents not inspected"
  },
  "limitations": ["Image-dependent claims remain unverified"]
}
```

## Completion checks

Check that claims resolve to sources and locators, and that access/read labels agree with the available evidence. Count source records and unique URL entries separately; full-text mirrors and source files are not additional papers. Review any classification that turns filenames into source-code inspection or a snippet into a full-paper read.

Check the published link audit against the tool records, not against the ledger: every link a tool returned or was asked for must appear in it, and the counts the report states must be the audit's counts. Where `scripts/link_audit.py` supports the runtime, its `check` must pass.

When reconstructing earlier work, identify which retained records were available and which were truncated or missing. State what can be recovered. Before describing links or results as lost, read the session's saved tool records: they keep every call and result, including those of an agent that stopped before writing its list. A source URL inventory is not a browser/network log; hidden redirects and unreturned links cannot be guaranteed. New browsing does not reconstruct the exact historical result set.
