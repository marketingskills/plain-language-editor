# SEO writing and extractable facts

Use this profile for published factual SEO pages, especially computed knowledge products. Plain English remains the goal. A triple is a semantic relationship, not a mandatory sentence shape or a search ranking guarantee.

## Authoring contract

- Lead each factual section with the direct answer. Name the entity, use a specific predicate and state the object, value or attribute. Prefer one independently verifiable claim per sentence.
- Keep essential qualifiers with the claim: unit, date or period, geography, population, comparison basis, condition and source when applicable. Do not invent missing qualifiers.
- A numerical fact must make sense without the previous paragraph or heading. Avoid pronoun-only subjects and vague demonstratives in key fact sentences.
- Natural copular sentences, passive voice where appropriate, functional UI labels, commands, questions and headings are allowed. Do not force prose into mechanical subject-verb-object order.
- Use the same computed fact and scope across related pages. Put data validation in application tests; an NLP parser cannot verify factual truth.
- Do not use label-and-colon lead-ins as prose, rhetorical fragments or em dashes. Genuine metadata labels, navigation, headings, tables and quotations are not prose.
- Repeat essential qualifiers where needed for standalone comprehension. Remove redundant explanations that add no new information.

Example (illustrative, not market data):
Bad: "That is the median for a 25 lb cylinder."
Better: "R-410A costs a median $10 per pound in the US on 1 December 2026 for new 25 lb cylinders."
The entity is R-410A, the relationship is cost, the value is $10 per pound. The remaining fields qualify the claim.

## Build gate

Run the existing Node preflight and the NLP checker on actual rendered pages, not only templates. Test populated, empty, stale and error states. The NLP CLI exits 1 on hard violations; use --fail-on-warning only after calibrating against a representative corpus. Never weaken a rule or add a broad exclusion just to pass a build. Review warnings, record narrow justified exceptions, and keep regression fixtures for both accepted and rejected examples.

The optional embedding model must be supplied as a local directory. Similarity indicates a candidate for review, not proof of repetition. No model verifies facts, citations, causality or Google ranking eligibility. The current CLI reports candidate subjects and predicates for numeric sentences, not a complete knowledge graph.
