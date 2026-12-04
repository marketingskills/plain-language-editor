#!/usr/bin/env python3
"""Offline editorial lint. Findings are evidence of patterns, not truth or authorship."""
import argparse
import json
import re
import sys
from pathlib import Path
from collections import defaultdict

def extract(path):
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in (".html", ".htm"):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(text, "html.parser")
        for el in soup.select("script,style,nav,footer,aside,form,pre,code,blockquote,table,svg,template,[hidden],[aria-hidden=true],[data-plainlint=ignore]"):
            el.decompose()
        root = soup.find("main") or soup
        out = []
        for el in root.select("p,li,dd,figcaption"):
            if el.find(["p","li","dd","figcaption"]):
                continue
            value = el.get_text(" ", strip=True)
            if value:
                out.append((el.sourceline or 0, value))
        return out
    if path.suffix.lower() not in (".md",".txt"):
        raise ValueError("Expected rendered HTML, Markdown or text")
    blocks = []
    fence = None
    for i, line in enumerate(text.splitlines(),1):
        marker = re.match(r"^\s*(" + chr(96) + r"{3,}|~{3,})",line)
        if marker:
            char = marker[1][0]
            if fence is None: fence = char
            elif fence == char: fence = None
            continue
        if fence or re.match(r"^\s*(?:#|>|\|)|^(?: {4}|\t)",line):
            continue
        line = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+","",line).strip()
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)",r"\1",line)
        line = line.replace("**","").replace("__","")
        if line: blocks.append((i,line))
    return blocks

LABEL = re.compile(r"^([A-Za-z][A-Za-z -]{0,40}):\s+(.+)")
ABSOLUTE = re.compile(r"\b(?:always|never|every|all|guaranteed|certainly|the only|the best|the refrigerant in)\b",re.I)
NUMBER = re.compile(r"\d")
CONTRAST = re.compile(r"^(?:[\w-]+(?:\s+[\w-]+){0,3},\s+not\s+[\w -]+|Not\s+(?:a|an|the)\s+[\w -]+)\.$",re.I)
VAGUE = {"it","this","that","these","those","they","he","she","which"}
EXPL = {"expl"}
SUBJ = {"nsubj","nsubjpass","csubj","csubjpass"}
def subject(root):
    return next((t for t in root.children if t.dep_ in SUBJ),None)

def audit(blocks, nlp, seo=False, embed=None, allow_repeat=(), similarity=.88):
    findings, facts, seen, sentences = [], [], {}, []
    def add(rule, level, line, excerpt, message, **extra):
        findings.append(dict(rule=rule,severity=level,line=line,excerpt=excerpt,message=message,**extra))
    for line, text in blocks:
        if "—" in text: add("H-02","error",line,text,"Replace the em dash with natural sentence punctuation.")
        label = LABEL.match(text)
        if label:
            prefix = nlp(label[1])
            tail = nlp(label[2])
            if not any(t.pos_ in {"VERB","AUX"} for t in prefix) and any(t.pos_ in {"VERB","AUX"} for t in tail):
                add("H-03","error",line,text,"Replace the prose label and colon with a complete sentence. Keep genuine UI labels outside prose.")
        for sent in nlp(text).sents:
            s = sent.text.strip()
            if not s: continue
            root = sent.root
            sub = subject(root)
            finite = root.pos_ in {"VERB","AUX"} and ("Fin" in root.morph.get("VerbForm") or any(t.dep_ in {"aux","auxpass"} and "Fin" in t.morph.get("VerbForm") for t in root.children))
            cop = any(t.dep_ == "cop" for t in root.children)
            imperative = root.pos_ == "VERB" and root.tag_ == "VB" and sub is None
            if CONTRAST.match(s):
                add("H-01","error",line,s,"Replace rhetorical fragment with a complete factual sentence.")
            elif not (finite or cop or imperative) and s.endswith((".","!","?")):
                add("G-01","warning",line,s,"Parser found no clear finite main predicate. Review possible fragment.")
            if ABSOLUTE.search(s):
                add("C-01","warning",line,s,"Check the scope and evidence for absolute or exclusive wording.")
            norm = " ".join(re.findall(r"\w+",s.lower()))
            allowed = any(re.search(p,s,re.I) for p in allow_repeat)
            if len(norm.split()) >= 7 and not allowed:
                if norm in seen:
                    add("R-01","warning",line,s,"Repeated sentence; retain only if context requires it.",other_line=seen[norm])
                else: seen[norm]=line
                sentences.append((line,s,norm))
            if seo and NUMBER.search(s) and not s.endswith("?"):
                if sub is None or sub.lower_ in VAGUE:
                    add("SEO-01","warning",line,s,"Numeric fact may lack a named subject. Name the entity instead of relying on surrounding text.")
                if not (finite or cop):
                    add("SEO-02","warning",line,s,"Numeric fact may lack a clear predicate.")
                if sub is not None and sub.lower_ not in VAGUE and (finite or cop):
                    facts.append(dict(line=line,subject=" ".join(t.text for t in sub.subtree),predicate=root.lemma_,statement=s))
    if embed and len(sentences)>1:
        vectors=embed.encode([s[1] for s in sentences],normalize_embeddings=True,show_progress_bar=False)
        for i,(line,s,norm) in enumerate(sentences):
            for j in range(i):
                other_line, other, other_norm=sentences[j]
                if norm==other_norm: continue
                score=float(vectors[i] @ vectors[j])
                if score>=similarity:
                    add("R-02","warning",line,s,"Possible semantic repetition. Similarity does not prove equivalence.",other_line=other_line,other_excerpt=other,similarity=round(score,4))
    return {"findings":findings,"fact_candidates":facts}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths",nargs="+",type=Path)
    parser.add_argument("--seo",action="store_true")
    parser.add_argument("--model",default="en_core_web_sm")
    parser.add_argument("--embedding-model",help="Optional local sentence-transformer directory (no download)")
    parser.add_argument("--similarity",type=float,default=.88)
    parser.add_argument("--allow-repeat",action="append",default=[],help="Regex for intentional repetition")
    parser.add_argument("--json",action="store_true")
    parser.add_argument("--fail-on-warning",action="store_true")
    args=parser.parse_args()
    import spacy
    spacy.require_cpu()
    nlp=spacy.load(args.model)
    embed=None
    if args.embedding_model:
        from sentence_transformers import SentenceTransformer
        embed=SentenceTransformer(args.embedding_model,device="cpu",local_files_only=True)
    reports=[]
    for path in args.paths:
        report=audit(extract(path),nlp,args.seo,embed,args.allow_repeat,args.similarity)
        reports.append(dict(path=str(path),**report))
    if args.json: print(json.dumps(reports,indent=2,ensure_ascii=False))
    else:
        for report in reports:
            for f in report["findings"]:
                print(f'{report["path"]}:{f["line"]} {f["severity"]} [{f["rule"]}] {f["message"]}\n  {f["excerpt"]}')
            print(f'{report["path"]}: {len(report["findings"])} findings, {len(report["fact_candidates"])} numeric fact candidates')
    return int(any(f["severity"]=="error" or args.fail_on_warning for r in reports for f in r["findings"]))
if __name__=="__main__":
    sys.exit(main())
