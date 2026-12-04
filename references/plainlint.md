# Plainlint

The SEO profile is required for public factual pages. Read the [authoring contract](seo-fact-extractability.md) before writing and run the gate on rendered responses. Keep the general profile for ordinary prose and editing. The Node pattern preflight remains a separate skill-wide diagnostic.

## Installation and use

Check out a reviewed release or commit and use Python 3.11 in a virtual environment.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes -r requirements-nlp.txt
python -m pip check
export PATH="$PWD/bin:$PATH"

plainlint audit page.html --profile seo --config editorial.json
plainlint audit ./rendered-pages --profile seo --config editorial.json --format json
plainlint audit draft.md --profile general
plainlint crawl http://127.0.0.1:3000 --manifest routes.json --profile seo --format json
```

The Python entry point `python scripts/plainlint.py FILE --seo --json` remains available. The lock includes spaCy 3.8.7 and the English small pipeline 3.8.0. spaCy 3.8.7 imports Click directly. The Typer release that broke PR #4 had stopped supplying Click as a dependency. The lock uses Typer 0.15.4, Click 8.1.8 and Weasel 0.4.1. The Weasel pin avoids a second distribution writing the same `typer` module via `typer-slim`. Compile locks with the command in each file's header and review diffs along with a clean install and `python -m spacy info en_core_web_sm`.

Exit 0 means the audit ran and its thresholds passed. Exit 1 means it produced findings that failed the selected thresholds. Exit 2 means invocation, setup, extraction or retrieval failed. The crawl takes a JSON array of unique origin-relative paths. It uses loopback only, refuses redirects, sends one request at a time, requires 200 HTML for each route, and emits no partial success report. Directories use `index.html` paths as canonical routes. Render and audit all applicable data and interaction states using separate directories or manifests.

## Optional local models

The CPython 3.11 Linux x86-64 CPU lock in `requirements-embeddings.txt` includes the base parser, `en_core_web_trf` 3.8.0, Sentence Transformers 3.4.1 and CPU PyTorch 2.6.0. Install it in a separate environment. Run `--model en_core_web_trf` to investigate disputed small-parser results, and update any site model contract for that diagnostic run.

Provision the MiniLM snapshot once. The audit opens the named local snapshot with network access disabled.

```sh
python -m pip install --require-hashes -r requirements-embeddings.txt
python - <<'PY'
from huggingface_hub import snapshot_download
print(snapshot_download(
    "sentence-transformers/all-MiniLM-L6-v2",
    revision="c9745ed1d9f207416be6d2e6f8de32d1f16199bf",
    allow_patterns=["*.json", "*.txt", "model.safetensors"],
))
PY
plainlint audit rendered.html --profile seo --embedding-model /path/to/snapshots/c9745ed1d9f207416be6d2e6f8de32d1f16199bf
```

Neither parser downloads a pipeline at audit time. Embedding cosine is a review signal. Look at changes in entity, unit, date, qualifier or viewpoint before deciding whether to merge passages. Numerical contradictions use comparable extracted scope. Verify against the source records before treating a warning as an error.

## Rule catalogue

The IDs and default severities are authoritative in [the checker](../scripts/plainlint_rules.py). [Labelled fixtures](../tests/semantic-fixtures.json) provide rejected text, accepted alternatives, content roles, explanations and candidate facts for each representative rule.

| Rules | Default | Scope |
| --- | --- | --- |
| H-01 to H-08 | Error | Rhetorical contrast, em dash, colon labels in prose, meta-commentary, filler, placeholder copy, unnecessary internal terminology and fragment-led prose |
| G-01 to G-08 | Warning | Finite predicates, subjects, demonstratives, subordinate clauses, concurrent propositions, noun stacks, passive voice and sentence length |
| SEO-01 to SEO-05 | Warning | Standalone subjects, predicates, units, comparison targets and fact-type qualifiers |
| SEO-06 | Error | Missing configured factual relationship or required qualifier |
| A-01 | Warning | Uncertain answer alignment or missing meaningful section opening |
| A-02 | Error | Configured answer-first contract fails |
| R-01 and R-02 | Warning | Exact/lexical overlap and optional semantic similarity |
| C-01 and C-02 | Warning | Claims whose certainty requires evidence and potentially conflicting comparable numerics |

Grammatical diagnostics use dependency and morphology annotations. NLP ambiguities stay warnings unless a site explicitly sets an error contract. Headings, table data, control labels and direct quotations have different roles. Captions, table notes and factual text from rendered results stay in scope. Review false positives in context, preserve sourced claims, and test actual underlying facts in the application.

## Configuration

Use a JSON object with these optional fields.

| Field | Meaning |
| --- | --- |
| `model` | Expected pipeline metadata `name`, `version` and `spacy_version`. An `embedding_revision` additionally requires a snapshot directory of that name. |
| `roles` | CSS selector to `prose`, `caption`, `key-fact`, `structured` or `ui`. Prefer narrow selectors for real UI roles. |
| `entities` | Canonical entity to literal alias list. Ambiguous aliases fail configuration. |
| `terminology` | Literal names of established domain terms for noun-stack diagnostics. |
| `unit_aliases` | Literal normalization for recognized units, such as a site-declared currency for a displayed dollar sign. The display unit is retained. |
| `qualifiers` | Named case-insensitive regular expressions. The first participating capture group, or the full match, becomes an evidence span. Use explicit wording. |
| `fact_types` | Name to object with a `pattern` and optional `required` list. Missing recognized qualifiers produce a review warning. |
| `fact_contracts` | Objects with full-match `path` regex, `selector`, `fact_type` and `require` fields. `optional: true` permits absence of the block in an appropriate rendered state. Matching blocks always need a complete candidate. |
| `answer_contracts` | Objects with full-match `path` regex, CSS `heading` selector and `opening` regex. A CSS `structured` selector may match an eligible table or calculator opening. |
| `rules` | Rule IDs mapped to severity. A mandatory rule cannot be downgraded. |
| `exceptions` | Repetition rule, exact route, DOM selector string from the report, both exact excerpts and a reason. Excepted findings remain in JSON for review. |

Structured JSON includes the route, line, DOM path, heading, sentence, evidence spans, parsed relationships and page processing time. Spans are offsets in the whitespace-normalized displayed sentence. Candidate confidence labels describe extraction, with no numerical probability assigned. Missing context stays missing. Whole-block source links and offsets are reported when the relationship wording carries them.

A previous report supplied with `--baseline` marks exact warning occurrences reviewed. `--fail-on-warning` fails on new warnings. Hard errors and extraction failures always fail. Use protected reviews for rule changes, role exclusions, fixtures, baselines and lock updates. Keep the gate as a required PR status and pair it with deterministic application test assertions for computed values.

## Evaluation

Run `node --test` and `python -m unittest discover -s tests`. The labelled dataset measures targeted rule precision and recall on contrast pairs. Cases also exercise decimal quantities, chemical names, dates, neutral grammatical contrast and semantic evidence spans. The dataset is small and curated. Its scores do not estimate real-world accuracy.

The checker surfaces candidate relationships and common writing problems. Contracts cover explicit assertions and patterns the site defines. Claim verification, intentional information gain, evidence quality and natural cadence still require the application's data tests and editorial judgment. The tool does not model Google's ranking algorithm.

### Model evaluation

On 17 lead sentences and technical examples from rendered gas pages and writing fixtures, both English parsers recovered a finite predicate and subject in all 17. On a two-thread local CPU the small parser took 0.13 seconds for the sample and the transformer took 2.10 seconds, excluding load. This sample measures the stated grammatical criterion only. The small model remains the required baseline.

A local `cross-encoder/nli-deberta-v3-small` experiment at revision `fa2804872c3b4bd748f38c0185cc85775361e735` called a changed median a contradiction under identical scope. It also called all four non-comparable pairs contradictions when one claim changed the date, refrigerant, cylinder condition or listed-versus-delivered basis. It recognized “per pound” and “per lb” as equivalent. The checker uses structured scope for numerical contradictions. NLI is excluded from release enforcement.
