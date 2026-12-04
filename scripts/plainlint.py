#!/usr/bin/env python3
"""Audit editorial prose and extract candidate facts with local models."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import URLError

# Keep the original script entry point and import API usable.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from plainlint_content import Block, documents, read_blocks
from plainlint_rules import RULES, AuditConfig, analyse


def extract(path):
    return [(block.line, block.text) for block in read_blocks(path.read_text(encoding="utf-8"), path.suffix)
            if block.role in {"prose", "caption"}]


def audit(blocks, nlp, seo=False, embed=None, allow_repeat=(), similarity=.88, *, config=None, path=""):
    """Audit blocks. Legacy (line, text) pairs are still accepted."""
    config = config or AuditConfig({})
    blocks = [block if isinstance(block, Block) else Block(block[0], block[1]) for block in blocks]
    start = time.perf_counter()
    report = analyse(blocks, nlp, seo, embed, allow_repeat, similarity, config, path)
    report["runtime_ms"] = round((time.perf_counter() - start) * 1000, 2)
    return report


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", help="audit PATH … or crawl ORIGIN")
    parser.add_argument("--manifest", type=Path, help="JSON array of approved paths for crawl")
    parser.add_argument("--profile", choices=["general", "seo"], default="general")
    parser.add_argument("--seo", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--model", default="en_core_web_sm")
    parser.add_argument("--embedding-model", type=Path, help="Local sentence-transformer snapshot directory")
    parser.add_argument("--similarity", type=float, default=.88)
    parser.add_argument("--allow-repeat", action="append", default=[], help=argparse.SUPPRESS)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--baseline", type=Path, help="Previous JSON audit report for contextual warnings")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--fail-on-warning", action="store_true")
    args = parser.parse_args(argv)
    args.command = args.inputs.pop(0) if args.inputs[0] in {"audit", "crawl"} else "audit"
    if not args.inputs or (args.command == "crawl" and (len(args.inputs) != 1 or not args.manifest)):
        parser.error("provide input paths or a single crawl origin with --manifest")
    if args.command == "audit" and args.manifest:
        parser.error("--manifest applies to crawl")
    if not 0 < args.similarity <= 1:
        parser.error("--similarity must be greater than zero and at most one")
    if (args.profile == "seo" or args.seo) and args.allow_repeat:
        parser.error("the SEO profile requires exact, justified repetition exceptions in --config")
    return args


def key(path, finding):
    return (path, finding["rule"], finding["excerpt"], finding.get("other_excerpt", ""))


def main(argv=None):
    args = parse_args(argv)
    start = time.perf_counter()
    try:
        config = AuditConfig(json.loads(args.config.read_text()) if args.config else {})
        import spacy
        spacy.require_cpu()
        nlp = spacy.load(args.model)
        config.check_model(nlp.meta, spacy.__version__)
        if not {"parser", "tagger"}.issubset(nlp.pipe_names):
            raise ValueError("the NLP model must supply a dependency parser and tagger")
        embed = None
        if args.embedding_model:
            if not args.embedding_model.is_dir():
                raise ValueError("the embedding snapshot directory does not exist")
            snapshot = args.embedding_model.resolve()
            if config.embedding_revision and snapshot.name != config.embedding_revision:
                raise ValueError("embedding snapshot does not match the configured revision")
            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["TRANSFORMERS_OFFLINE"] = "1"
            from sentence_transformers import SentenceTransformer
            embed = SentenceTransformer(str(snapshot), device="cpu", local_files_only=True)
        elif config.embedding_revision:
            raise ValueError("this configuration requires a local embedding snapshot")

        baseline = Counter()
        if args.baseline:
            for page in json.loads(args.baseline.read_text()):
                baseline.update(key(page["path"], finding) for finding in page["findings"]
                                if finding["severity"] == "warning")
        reports = []
        for path, body, suffix in documents(args):
            blocks = read_blocks(body, suffix, config)
            if not any(block.role in {"prose", "caption", "key-fact"} for block in blocks):
                raise ValueError(f"{path}: no eligible editorial prose extracted")
            report = audit(blocks, nlp, args.seo or args.profile == "seo", embed,
                           args.allow_repeat, args.similarity, config=config, path=path)
            if not report["metrics"]["sentences"]:
                raise ValueError(f"{path}: parser returned no eligible sentences")
            for finding in report["findings"]:
                identity = key(path, finding)
                if finding["severity"] == "warning" and baseline[identity] > 0:
                    baseline[identity] -= 1
                    finding["baseline"] = True
            reports.append(dict(path=path, model=nlp.meta["name"], model_version=nlp.meta["version"],
                                spacy_version=spacy.__version__,
                                embedding_snapshot=args.embedding_model.resolve().name if embed else None,
                                **report))
        if not reports:
            raise ValueError("no documents audited")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ImportError, RuntimeError, URLError) as exc:
        print(f"plainlint: audit failed: {exc}", file=sys.stderr)
        return 2

    if args.json or args.format == "json":
        print(json.dumps(reports, indent=2, ensure_ascii=False))
    else:
        for report in reports:
            for finding in report["findings"]:
                location = finding["location"]
                heading = f' under "{location["heading"]}"' if location.get("heading") else ""
                baseline_label = " (reviewed)" if finding.get("baseline") else ""
                print(f'{report["path"]}:{location["line"]} {location["dom"]}{heading} '
                      f'{finding["severity"]}{baseline_label} [{finding["rule"]}] {finding["message"]}'
                      f'\n  {finding["excerpt"]}')
            print(f'{report["path"]}: {report["metrics"]["sentences"]} sentences, '
                  f'{len(report["fact_candidates"])} relationships, {len(report["findings"])} findings')
        print(f"{len(reports)} pages in {time.perf_counter() - start:.2f} seconds")
    return int(any(not finding.get("exception") and (finding["severity"] == "error" or
                   (args.fail_on_warning and not finding.get("baseline")))
                   for report in reports for finding in report["findings"]))


if __name__ == "__main__":
    sys.exit(main())
