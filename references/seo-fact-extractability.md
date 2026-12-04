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

Run the [Plainlint SEO profile](plainlint.md) against rendered responses from populated, empty, stale and error states. Fix hard errors and record the disposition of contextual findings. Keep a distinct deterministic check for the observed or computed numbers, model provenance and claim scope.

The parser accepts definitions, intransitive predicates, natural passive voice and ordinary contrasts. It extracts candidates without supplying omitted terms. Use configuration to mark the sentences and structured answers that matter to the query.
