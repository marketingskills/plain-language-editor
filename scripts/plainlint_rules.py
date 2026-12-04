"""Editorial policy, parser diagnostics, and evidence-bearing findings."""
from collections import defaultdict
from decimal import Decimal
from itertools import combinations
import re

from plainlint_facts import (
    CONTEXT, QUALIFIERS, RELATION, STANDALONE_NUMBER, VAGUE, entities, finite, measurements, relationship, subject,
)


# Keep rule IDs stable. Examples and expected severities live in the labelled fixtures.
RULES = {
    "H-01": ("error", "Write the contrast as a complete factual sentence."),
    "H-02": ("error", "Replace the em dash with sentence punctuation."),
    "H-03": ("error", "Turn the prose label into part of a complete sentence."),
    "H-04": ("error", "Remove the announcement and state the finding directly."),
    "H-05": ("error", "Remove the stock filler or state a concrete fact."),
    "H-06": ("error", "Replace placeholder text with verified content."),
    "H-07": ("error", "Explain what the internal system state means for the reader."),
    "H-08": ("error", "Give the opening fragment a subject and main verb."),
    "G-01": ("warning", "Check for a finite main predicate."),
    "G-02": ("warning", "Check for an explicit subject or valid command."),
    "G-03": ("warning", "Check whether the pronoun has an obvious referent."),
    "G-04": ("warning", "Check whether subordinate clauses bury the main fact."),
    "G-05": ("warning", "Review the independent propositions for unrelated facts."),
    "G-06": ("warning", "Unpack the noun stack or schema-shaped phrasing."),
    "G-07": ("warning", "Name the actor if the passive hides who decided or acted."),
    "G-08": ("warning", "Review whether this long sentence needs splitting."),
    "C-01": ("warning", "Verify the evidence and scope of the universal, causal, or predictive claim."),
    "C-02": ("warning", "Potential numerical contradiction under the same extracted scope."),
    "SEO-01": ("warning", "Give this fact a standalone subject or named entity."),
    "SEO-02": ("warning", "Check that the numeric fact has a clear predicate."),
    "SEO-03": ("warning", "Give the numeric value an explicit unit or denominator."),
    "SEO-04": ("warning", "Name the comparison target."),
    "SEO-05": ("warning", "State the required factual qualifiers in the fact itself."),
    "SEO-06": ("error", "The configured fact contract is unsatisfied."),
    "A-01": ("warning", "Review whether the opening answers the heading directly."),
    "A-02": ("error", "The opening does not satisfy the configured answer contract."),
    "R-01": ("warning", "Review exact or near-exact repetition."),
    "R-02": ("warning", "Review semantic repetition. Cosine similarity measures proximity."),
}
PATTERNS = {
    "H-01": r"^(?:[\w-]+(?:\s+[\w-]+){0,3},\s+not\s+[\w -]+|Not\s+(?:a|an|the)\s+[\w -]+)[.!?]$",
    "H-02": "—",
    "H-04": (r"\b(?:the key takeaway|the real question is|make no mistake|this is where it gets interesting|"
             r"here (?:is|are) (?:an overview|what (?:you need to know|we cover))|the following (?:section|table) covers|"
             r"let me know if you(?:'|’)d like|what really matters is|it(?:'|’)s worth noting that)\b"),
    "H-05": r"\b(?:in today(?:'|’)s fast-paced world|this changes everything|navigate the ever-evolving landscape|at the end of the day)\b",
    "H-06": r"\b(?:lorem ipsum|insert (?:text|date|source|price) here|TODO|TBD)\b|\[(?:DATE|SOURCE|PRICE|VALUE)\]|\$X\b",
    "H-07": r"\b(?:canonical slug|parser version|database row|read-only access scope|benchmark payload|enum value)\b",
    "H-08": r"^(?:for (?:reference|context|comparison)|in (?:other words|short)|a (?:quick|brief|short|important) (?:note|example|caveat))[.!]$",
}
PATTERNS = {rule: re.compile(pattern, re.I) for rule, pattern in PATTERNS.items()}
LABEL = re.compile(r"^([\w][\w -]{0,40}):\s+\S")
PUNCT = re.compile(r"[^\w%$°/.-]+")
QUOTED = re.compile(r'“[^”]*”|"[^"]*"')
ABSOLUTE = {"always", "never", "every", "all", "only", "guarantee", "best"}
CAUSAL = {"cause", "force", "ensure", "guarantee", "drive", "prove"}
INTRO = re.compile(r"^(?:several factors|many factors|(?:this|the following) (?:section|table|guide)|understanding .+ can help)\b", re.I)


def exact_keys(obj, allowed):
    if not isinstance(obj, dict) or set(obj) - allowed:
        raise ValueError(f"expected configuration keys from {sorted(allowed)}")


class AuditConfig:
    def __init__(self, data):
        exact_keys(data, {"roles", "rules", "model", "entities", "qualifiers", "fact_types",
                          "fact_contracts", "answer_contracts", "exceptions", "terminology", "unit_aliases"})
        self.roles = data.get("roles", {})
        if set(self.roles.values()) - {"prose", "ui", "caption", "key-fact", "structured"}:
            raise ValueError("invalid configured content role")
        self.severities = data.get("rules", {})
        for rule, severity in self.severities.items():
            if rule not in RULES or severity not in {"error", "warning"}:
                raise ValueError(f"unknown rule or severity: {rule}")
            if RULES[rule][0] == "error" and severity != "error":
                raise ValueError(f"cannot weaken mandatory rule {rule}")
        self.model = data.get("model", {})
        exact_keys(self.model, {"name", "version", "spacy_version", "embedding_revision"})
        self.embedding_revision = self.model.get("embedding_revision")
        self.entities = {}
        for canonical, aliases in data.get("entities", {}).items():
            for alias in [canonical, *aliases]:
                if self.entities.setdefault(alias.lower(), canonical) != canonical:
                    raise ValueError(f"ambiguous entity alias {alias}")
        self.entity_pattern = re.compile(r"(?<![\w-])(?:" + "|".join(
            re.escape(a) for a in sorted(self.entities, key=len, reverse=True)
        ) + r")(?![\w-])", re.I) if self.entities else None
        self.unit_aliases = {key.lower(): unit for key, unit in data.get("unit_aliases", {}).items()}
        self.qualifiers = {key: re.compile(pattern, re.I) for key, pattern in data.get("qualifiers", {}).items()}
        self.fact_types = []
        for name, spec in data.get("fact_types", {}).items():
            exact_keys(spec, {"pattern", "required"})
            self.fact_types.append((name, re.compile(spec["pattern"], re.I), spec.get("required", [])))
        self.fact_contracts = data.get("fact_contracts", [])
        for contract in self.fact_contracts:
            exact_keys(contract, {"path", "selector", "fact_type", "require", "optional"})
            re.compile(contract["path"])
        self.answer_contracts = data.get("answer_contracts", [])
        for contract in self.answer_contracts:
            exact_keys(contract, {"path", "heading", "opening", "structured"})
            re.compile(contract["path"])
            re.compile(contract["opening"], re.I)
        self.selectors = tuple(dict.fromkeys([*self.roles, *(c["selector"] for c in self.fact_contracts),
                                             *(c["heading"] for c in self.answer_contracts),
                                             *(c["structured"] for c in self.answer_contracts if "structured" in c)]))
        self.exceptions = data.get("exceptions", [])
        for ex in self.exceptions:
            exact_keys(ex, {"path", "dom", "rule", "excerpt", "other_excerpt", "reason"})
            if ex.get("rule") not in {"R-01", "R-02"} or not all(
                isinstance(ex.get(key), str) and ex[key].strip()
                for key in ("path", "dom", "excerpt", "other_excerpt", "reason")
            ):
                raise ValueError("repetition exceptions require exact path, DOM, excerpts and reason")
        self.terminology = [re.compile(rf"\b{re.escape(term)}\b", re.I) for term in data.get("terminology", [])]

    def check_model(self, meta, spacy_version):
        actual = {"name": meta["name"], "version": meta["version"], "spacy_version": spacy_version}
        for field, value in actual.items():
            if field in self.model and self.model[field] != value:
                raise ValueError(f"model {field} is {value!r}, expected {self.model[field]!r}")

    def required(self, fact, fields):
        return [field for field in fields if not (fact.get(field) or fact["qualifiers"].get(field))]


def normal(text):
    return " ".join(PUNCT.sub(" ", text.lower()).split())


def imperative(root):
    return (root.pos_ == "VERB" and root.tag_ == "VB"
            and not any(t.dep_ in {"aux", "mark"} and t.lower_ != "do" for t in root.children))


def compound_tokens(token):
    for child in token.children:
        if child.dep_ == "compound" and child.pos_ in {"NOUN", "PROPN"}:
            yield child
            yield from compound_tokens(child)


def noun_stack(sent, terminology):
    for token in sent:
        if token.pos_ not in {"NOUN", "PROPN"}:
            continue
        modifiers = list(compound_tokens(token))
        if len(modifiers) >= 3:
            start = min(t.i for t in modifiers)
            stack = sent.doc[start:token.i + 1].text
            for term in terminology:
                stack = term.sub("term", stack)
            if len(stack.split()) >= 4:
                return True
    return False


def parse_docs(nlp, blocks):
    # Using POS and dependencies in tests must never silently degrade to a blank pipeline.
    for block, doc in zip(blocks, nlp.pipe(block.text for block in blocks), strict=True):
        if not doc.has_annotation("DEP") or not doc.has_annotation("TAG"):
            raise ValueError(f"parser returned incomplete annotations for {block.location}")
        yield block, doc


def analyse(blocks, nlp, seo, embed, legacy_repeat, similarity, cfg, path):
    findings, facts, repeated, scoped_facts = [], [], [], defaultdict(list)
    openings = {}
    metrics = dict(sentences=0, numeric_sentences=0, extractable_numeric_sentences=0,
                   headings=0, answered_headings=0)

    def add(rule, block, excerpt, message=None, **extra):
        default, description = RULES[rule]
        ex = next((e for e in cfg.exceptions
                   if (e["path"], e["dom"], e["rule"], e["excerpt"], e["other_excerpt"]) ==
                   (path, block.dom, rule, excerpt, extra.get("other_excerpt"))), None)
        findings.append(dict(rule=rule, severity=cfg.severities.get(rule, default),
                             line=block.line, location=block.location, excerpt=excerpt,
                             message=message or description, **({"exception": ex["reason"]} if ex else {}),
                             **extra))

    prose = [b for b in blocks if b.role in {"prose", "caption", "key-fact"}]
    for block, doc in parse_docs(nlp, prose):
        block_sentences = []
        masked_block = QUOTED.sub(lambda match: " " * len(match[0]), block.text)
        for sent in doc.sents:
            text = sent.text
            if not any(t.is_alpha for t in sent):
                continue
            block_sentences.append(text)
            metrics["sentences"] += 1
            unquoted = masked_block[sent.start_char:sent.end_char].strip()
            root = sent.root
            sub = subject(root)
            has_predicate = finite(root)
            for rule, pattern in PATTERNS.items():
                if rule == "H-01" and has_predicate and sub is not None:
                    continue
                if pattern.search(unquoted):
                    add(rule, block, text)
            label = LABEL.match(unquoted)
            if label and not any(t.pos_ in {"VERB", "AUX"} and t.idx < sent.start_char + label.end(1)
                                 for t in sent):
                add("H-03", block, text)
            if unquoted and not (has_predicate or imperative(root)) and text.endswith((".", "!", "?")):
                add("G-01", block, text)
            elif has_predicate and sub is None and not imperative(root) and not any(t.dep_ == "expl" for t in sent):
                add("G-02", block, text)
            if sub is not None and sub.lower_ in VAGUE - {"there", "which"} and sub.dep_ != "expl":
                add("G-03", block, text)
            if sum(t.dep_ in {"advcl", "ccomp", "relcl", "acl"} for t in sent) >= 3:
                add("G-04", block, text)
            # Review subject-bearing coordinated clauses. Grammatical coordination alone is valid.
            if sum(t.dep_ in {"conj", "parataxis"} and subject(t) is not None for t in sent) >= 1:
                add("G-05", block, text)
            if noun_stack(sent, cfg.terminology) or re.search(
                r"\b(?:status|type|condition|category) (?:field|value|flag)\b", unquoted, re.I
            ):
                add("G-06", block, text)
            if (sub is not None and sub.dep_ == "nsubjpass" and
                    root.lemma_ in {"approve", "require", "ban", "recommend", "decide", "verify", "exclude"}
                    and not any(t.dep_ == "agent" for t in root.children)):
                add("G-07", block, text)
            if sum(not t.is_punct for t in sent) > 38:
                add("G-08", block, text)
            if has_predicate and not text.endswith("?") and any(
                (t.lemma_.lower() in ABSOLUTE and (t.dep_ in {"det", "advmod", "amod"} or t == root))
                or (t.lemma_.lower() in CAUSAL and t.pos_ == "VERB")
                or (t.lower_ == "will" and root.lemma_ in {"rise", "fall", "increase", "decrease", "cost", "reach"})
                for t in sent
            ):
                add("C-01", block, text)

            if len(normal(text).split()) >= 7 and not any(re.search(p, text, re.I) for p in legacy_repeat):
                repeated.append((block, text, "sentence"))
            if not seo or text.endswith("?") or not unquoted:
                continue
            values = measurements(text, cfg.unit_aliases)
            important = bool(values) or block.role == "key-fact"
            fact = relationship(sent, root, block, cfg, values)
            if values:
                metrics["numeric_sentences"] += 1
            if important and (sub is None or sub.lower_ in VAGUE or CONTEXT.search(unquoted)):
                add("SEO-01", block, text)
            if values and not has_predicate:
                add("SEO-02", block, text)
            if RELATION.search(unquoted) and important and (not fact or "comparison_target" not in fact["qualifiers"]):
                add("SEO-04", block, text)
            if block.role == "key-fact" and STANDALONE_NUMBER.search(unquoted) and not values:
                add("SEO-03", block, text)
            if fact:
                facts.append(fact)
                scoped_facts[id(block)].append(fact)
                if values and not fact["unresolved_subject"] and not CONTEXT.search(unquoted):
                    metrics["extractable_numeric_sentences"] += 1
                for kind, _, required in cfg.fact_types:
                    missing = cfg.required(fact, required)
                    if kind in fact["fact_types"] and missing and important:
                        add("SEO-05", block, text, missing=missing, fact_type=kind)
        if len(block_sentences) > 1:
            repeated.append((block, block.text, "paragraph"))
        if block_sentences:
            openings[id(block)] = block_sentences[0]

    repetitions(repeated, embed, similarity, cfg, add)
    if seo:
        audit_headings(blocks, openings, cfg, path, metrics, add)
        for contract in cfg.fact_contracts:
            if not re.fullmatch(contract["path"], path):
                continue
            matched = [b for b in blocks if contract["selector"] in b.selector_hits]
            if not matched and not contract.get("optional"):
                add("SEO-06", blocks[0], contract["selector"], "Required rendered fact block is absent.")
            for block in matched:
                candidates = [f for f in scoped_facts[id(block)] if contract["fact_type"] in f["fact_types"]]
                if not any(not f["unresolved_subject"] and not cfg.required(f, contract["require"]) for f in candidates):
                    add("SEO-06", block, block.text, required=contract["require"], fact_type=contract["fact_type"])
        contradictions(prose, scoped_facts, add)
    return {"findings": findings, "fact_candidates": facts, "metrics": metrics}


def scope_signature(text, cfg):
    names = {entity["canonical"] for entity in entities(text, cfg)}
    values = {(v["unit"], Decimal(v["value"])) for v in measurements(text, cfg.unit_aliases)}
    dates = {match[0].lower() for match in QUALIFIERS["observation_date"].finditer(text)}
    return names, values, dates


def repetitions(entries, model, threshold, cfg, add):
    normalized = [normal(text) for _, text, _ in entries]
    words = [set(text.split()) for text in normalized]
    scopes = [scope_signature(text, cfg) for _, text, _ in entries]
    vectors = model.encode([text for _, text, _ in entries], normalize_embeddings=True,
                           show_progress_bar=False) if model is not None and entries else None
    for i, j in combinations(range(len(entries)), 2):
        other, before, previous_role = entries[i]
        block, text, role = entries[j]
        if role != previous_role:
            continue
        union = words[i] | words[j]
        lexical = len(words[i] & words[j]) / len(union) if union else 0
        score = float(vectors[i] @ vectors[j]) if vectors is not None else 0
        metadata = dict(other_line=other.line, other_location=other.location, other_excerpt=before, scope=role)
        exact = normalized[i] == normalized[j]
        if not exact and any(left and right and left != right for left, right in zip(scopes[i], scopes[j])):
            continue
        if exact or lexical >= .88:
            add("R-01", block, text, similarity=round(lexical, 4), **metadata)
        elif vectors is not None and score >= threshold:
            add("R-02", block, text, similarity=round(score, 4), **metadata)


def audit_headings(blocks, openings, cfg, path, metrics, add):
    for heading in [b for b in blocks if b.role == "heading"]:
        contracts = [c for c in cfg.answer_contracts if re.fullmatch(c["path"], path)
                     and c["heading"] in heading.selector_hits]
        if heading.tag == "h3" and not heading.text.endswith("?") and not contracts:
            continue
        candidates = [b for b in blocks if any(parent is heading for parent in b.headings)]
        opening = next((b for b in candidates if id(b) in openings or b.role == "structured"), None)
        first = openings.get(id(opening), opening.text if opening else "")
        metrics["headings"] += 1
        if contracts:
            passed = True
            for contract in contracts:
                candidate = next((b for b in candidates if id(b) in openings
                                  or contract.get("structured") in b.selector_hits), None)
                value = openings.get(id(candidate), candidate.text if candidate else "")
                if not re.search(contract["opening"], value, re.I):
                    add("A-02", candidate or heading, value or heading.text, heading=heading.text)
                    passed = False
            metrics["answered_headings"] += passed
            continue
        heading_entities = {e["canonical"] for e in entities(heading.text, cfg)}
        first_entities = {e["canonical"] for e in entities(first, cfg)}
        topic = set(re.findall(r"\b[a-z]{4,}\b", heading.text.lower())) - {
            "what", "which", "where", "when", "does", "than", "with", "much", "into", "about"
        }
        opening_terms = set(re.findall(r"\b[a-z]{4,}\b", first.lower()))
        weak_question = heading.text.endswith("?") and (
            bool(heading_entities - first_entities) or (topic and not topic & opening_terms)
        )
        if not first or INTRO.search(first) or weak_question:
            add("A-01", opening or heading, first or heading.text, heading=heading.text)
        else:
            metrics["answered_headings"] += 1
    for contract in cfg.answer_contracts:
        if re.fullmatch(contract["path"], path) and not any(
            b.role == "heading" and contract["heading"] in b.selector_hits for b in blocks
        ):
            add("A-02", blocks[0], contract["heading"], "Configured heading is absent.")


def contradictions(blocks, scoped_facts, add):
    previous = {}
    qualifiers = ("observation_date", "geography", "measurement_basis", "condition", "cylinder_weight")
    for block in blocks:
        for fact in scoped_facts[id(block)]:
            prices = [v for v in fact["values"] if v["unit"].startswith(("$", "USD"))]
            scope = [fact["qualifiers"].get(name, []) for name in qualifiers]
            if (len(prices) != 1 or not fact["entity"] or "price" not in fact["fact_types"]
                    or not all(scope) or fact["modality"] or fact["negation"] or
                    fact["qualifiers"].get("comparison_target") or fact["qualifiers"].get("uncertainty")):
                continue
            price = prices[0]
            key = (fact["entity"], fact["predicate"], price["unit"],
                   "median" if re.search(r"\bmedian\b", fact["statement"], re.I) else "unspecified",
                   *[tuple(normal(v["text"]) for v in values) for values in scope])
            if key in previous:
                value, peer = previous[key]
                if Decimal(value) != Decimal(price["value"]):
                    add("C-02", block, fact["statement"], other_excerpt=peer["statement"],
                        other_location=peer["location"])
            else:
                previous[key] = (price["value"], fact)
