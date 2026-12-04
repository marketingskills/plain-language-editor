"""Conservative, span-backed extraction. Candidates describe the text's claims."""
from decimal import Decimal
import re


SUBJECT = {"nsubj", "nsubjpass", "csubj", "csubjpass"}
VAGUE = {"it", "this", "that", "these", "those", "they", "he", "she", "which", "there"}
CONTEXT = re.compile(r"\b(?:that figure|the former|the latter|this price|these figures|those numbers)\b", re.I)
NUMBER = r"[-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
BOUNDARY = r"(?![\w/])"
MEASUREMENT = re.compile(
    rf"(?<![\w.-])(?:(?P<currency>USD\s*|\$)(?P<money>{NUMBER})"
    rf"(?P<per>\s*(?:/|per\s+)(?:lb|pounds?|kg|kilograms?|cylinders?){BOUNDARY})?"
    rf"|(?P<number>{NUMBER})\s*(?P<unit>%|°\s*[FC]{BOUNDARY}|psia\b|psig\b|psi\b|kPa\b|"
    rf"bar(?:\s+absolute|\s+gauge)?\b|kg\b|lb\b|pounds?\b|kilograms?\b|"
    rf"sellers?\b|offers?\b|listings?\b|times\b|×))", re.I
)
QUALIFIERS = {
    "geography": r"\b(?:U\.S\.(?!\w)|US\b|United States\b|Canada\b|UK\b|United Kingdom\b|European Union\b)",
    "observation_date": (r"\b\d{4}-\d{2}-\d{2}\b|\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
                         r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|"
                         r"Dec(?:ember)?)\.? \d{1,2},? \d{4}\b|\b(?:in|since|during) (?:19|20)\d{2}\b"),
    "measurement_basis": (r"\b(?:advertised (?:offers?|prices?|cylinders?)|list(?:ed)? prices?|asking prices?|"
                          r"public (?:seller )?(?:listings?|offers?)|delivered prices?|completed sales|"
                          r"model estimates?|absolute pressure|gauge pressure|median (?:asking|list(?:ed)?) price)\b"),
    "condition": r"\b(?:new|virgin|reclaimed|recovered|recycled)(?=\s+(?:and\s+)?(?:[\w.]+[ -]){0,3}(?:cylinders?|refrigerant|offers?|stock)\b)",
    "comparison_target": r"\b(?:than|versus|vs\.?|compared (?:with|to))\s+([^.;,]+)",
    "uncertainty": r"\b(?:approximately|about|roughly|estimated|typically|likely|could|may|might)\b",
    "cylinder_weight": rf"(?<![\w-]){NUMBER}\s*(?:lb|kg|pounds?)\s+(?:\([^)]*\)\s+)?cylinders?\b",
    "pressure_state": r"\b(?:bubble|dew)(?:[ -]point)?\b",
    "pressure_reference": r"\b(?:psig|psia|(?:absolute|gauge) pressure)\b",
    "sample_size": rf"\b(?:{NUMBER}|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:independent\s+)?(?:US\s+)?(?:sellers?|offers?|listings?)\b",
    "source_reference": r"\b(?:according to|from data (?:by|from)|source:)\s+([^.;]+)|\b\d+ CFR (?:Part )?[\d.]+\b",
}
QUALIFIERS = {name: re.compile(pattern, re.I) for name, pattern in QUALIFIERS.items()}
PRICE = re.compile(r"\b(?:price|cost|median|advertis\w+|list(?:s|ed)?|sell\w*)\b", re.I)
STANDALONE_NUMBER = re.compile(rf"(?<![\w.-]){NUMBER}(?![\w-]|\.\d)")
RELATION = re.compile(r"\b(?:more|less|higher|lower|dearer|cheaper)\b", re.I)


def span(text, start, end):
    return {"text": text[start:end], "start": start, "end": end}


def token_span(token, sentence, subtree=False):
    left = token.left_edge if subtree else token
    right = token.right_edge if subtree else token
    return span(sentence.text, left.idx - sentence.start_char,
                right.idx - sentence.start_char + len(right))


def subject(root):
    return next((token for token in root.children if token.dep_ in SUBJECT), None)


def predicate(root):
    return next((token for token in root.children if token.dep_ == "cop"), root)


def finite(root):
    verb = predicate(root)
    return any(token.tag_ in {"VBZ", "VBP", "VBD", "MD"} or "Fin" in token.morph.get("VerbForm")
               for token in [verb, *(t for t in root.children if t.dep_ in {"aux", "auxpass"})])


def measurements(text, aliases):
    values = []
    for match in MEASUREMENT.finditer(text):
        unit = match["unit"]
        if match["currency"]:
            per = re.sub(r"^\s*(?:/|per\s+)\s*", "", match["per"] or "", flags=re.I).lower()
            per = {"pounds": "lb", "pound": "lb", "kilograms": "kg", "kilogram": "kg",
                   "cylinders": "cylinder"}.get(per, per)
            unit = ("USD" if match["currency"].strip() == "USD" else "$") + (f"/{per}" if per else "")
        number = match["money"] or match["number"]
        value = Decimal(number.replace(",", "").replace("−", "-"))
        values.append(dict(span(text, *match.span()), value=str(value),
                           unit=aliases.get(unit.lower(), unit), display_unit=unit))
    return values


def entities(text, config):
    return [dict(span(text, *m.span()), canonical=config.entities[m[0].lower()])
            for m in config.entity_pattern.finditer(text)] if config.entity_pattern else []


def relationship(sent, root, block, config, values):
    text = sent.text
    sub = subject(root)
    if sub is None or not finite(root):
        return None
    verb = predicate(root)
    full_subject = token_span(sub, sent, subtree=True)
    mentions = entities(text, config)
    subject_entities = [m for m in mentions if full_subject["start"] <= m["start"] < full_subject["end"]]
    if root != verb:
        obj = token_span(root, sent)
    else:
        complement = next((t for t in root.children if t.dep_ in {"attr", "dobj", "oprd", "acomp", "dative", "ccomp"}), None)
        if complement is None:
            complement = next((t for t in root.children if t.dep_ in {"prep", "agent"}), None)
        obj = token_span(complement, sent, subtree=True) if complement is not None else None
    qualifiers = {}
    for name, pattern in (QUALIFIERS | config.qualifiers).items():
        matches = [span(text, *(m.span(1) if m.lastindex and m[1] else m.span())) for m in pattern.finditer(text)]
        if matches:
            qualifiers[name] = matches
    sources = [{"label": label, "href": href} for label, href in block.links
               if label and label in text and href.startswith(("https://", "http://"))]
    if sources:
        qualifiers["linked_sources"] = sources

    kinds = [name for name, pattern, _ in config.fact_types if pattern.search(text)]
    if not kinds and any((v["unit"] or "").startswith(("$", "USD")) for v in values) and PRICE.search(text):
        kinds = ["price"]
    modal = [token_span(t, sent) for t in root.children if t.tag_ == "MD"]
    negation = [token_span(t, sent) for t in root.children if t.dep_ == "neg"]
    unresolved = sub.lower_ in VAGUE or (sub.pos_ == "PRON" and sub.lower_ not in {"we", "you", "i"})
    return {
        "line": block.line, "location": block.location, "statement": text,
        "sentence_span": [sent.start_char, sent.end_char],
        "subject": full_subject["text"], "subject_span": full_subject,
        "predicate": verb.lemma_, "predicate_span": token_span(verb, sent),
        "object": obj, "entity": subject_entities[0]["canonical"] if len(subject_entities) == 1 else None,
        "entities": mentions, "fact_types": kinds, "values": values, "qualifiers": qualifiers,
        "modality": modal, "negation": negation, "unresolved_subject": unresolved,
        "confidence": "tentative" if unresolved or obj is None or modal else "parsed",
    }
