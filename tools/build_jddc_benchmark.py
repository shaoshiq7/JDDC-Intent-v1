"""Build and independently audit a traceable, session-held-out JDDC benchmark.

This standard-library-only utility never imports the classifier or upstream code.
The annotation file is a reviewed input, not labels inferred by this builder.
Use ``build --help`` and ``audit --help`` for the command-line interface.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import random
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

SOURCE_REPOSITORY = "https://github.com/SimonJYang/JDDC-Baseline-Seq2Seq"
SOURCE_COMMIT = "cbc12bdadd91277b09f0455b9f5c57e5b8c13462"
SOURCE_BLOB_SHA = "41d410b815d92c25cf511783912cfbd6f9a86411"
SOURCE_BYTES = 20_851_182
SOURCE_HEADER = "session_id\tuser_id\twaiter_send\tis_transfer\tis_repeat\tcontent\t"
ANNOTATION_METHOD = (
    "AI-assisted semantic annotation with independent agent review; "
    "no human annotation claimed"
)
NORMALIZATION = "Unicode NFKC, casefold, remove all Unicode whitespace"
ARTIFACTS = (
    "raw_sample.jsonl", "intent_test.jsonl", "heldout_source_pool.jsonl",
    "development_pool.jsonl",
)
def default_taxonomy_path() -> Path:
    """Find the project contract from either work/jddc or a copied repo tool."""
    for parent in Path(__file__).resolve().parents:
        for relative in ("app/intent/taxonomy.py", "outputs/EcomCare/app/intent/taxonomy.py"):
            candidate = parent / relative
            if candidate.is_file():
                return candidate
    return Path(__file__).resolve().parents[2] / "outputs/EcomCare/app/intent/taxonomy.py"


DEFAULT_TAXONOMY = default_taxonomy_path()


class DatasetError(ValueError):
    """A source, annotation or split violates the benchmark contract."""


class SourceFormatError(DatasetError):
    """Preserve line-level evidence for a source that cannot be safely parsed."""

    def __init__(self, anomalies: list[dict[str, Any]]) -> None:
        self.anomalies = anomalies
        super().__init__("Source TSV anomalies: " + json.dumps(anomalies[:10], ensure_ascii=False))


def require(condition: Any, message: str) -> None:
    if not condition:
        raise DatasetError(message)


def normalized_query(value: str) -> str:
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encoded_json(value: Any, *, pretty: bool = False) -> bytes:
    return (json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        indent=2 if pretty else None, separators=None if pretty else (",", ":"),
        allow_nan=False,
    ) + "\n").encode("utf-8")


def encoded_jsonl(rows: list[dict[str, Any]]) -> bytes:
    return b"".join(encoded_json(row) for row in rows)


def read_jsonl(path: Path, *, allow_empty: bool = False) -> list[dict[str, Any]]:
    rows = []
    for number, line in enumerate(path.read_bytes().decode("utf-8-sig").split("\n"), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except (json.JSONDecodeError, ValueError) as exc:
            raise DatasetError(f"{path.name}:{number}: invalid JSON") from exc
        require(isinstance(row, dict), f"{path.name}:{number}: expected an object")
        rows.append(row)
    require(rows or allow_empty, f"Empty JSONL file: {path.name}")
    return rows


def load_taxonomy(path: Path) -> dict[str, tuple[str, ...]]:
    """Read the literal taxonomy without executing project modules."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    except (SyntaxError, UnicodeError) as exc:
        raise DatasetError(f"Cannot parse taxonomy: {path}") from exc
    value = None
    for statement in tree.body:
        if isinstance(statement, ast.AnnAssign):
            target, node = statement.target, statement.value
            names = [target.id] if isinstance(target, ast.Name) else []
        elif isinstance(statement, ast.Assign):
            names = [t.id for t in statement.targets if isinstance(t, ast.Name)]
            node = statement.value
        else:
            continue
        if "BUSINESS_TAXONOMY" in names:
            try:
                value = ast.literal_eval(node)
            except (ValueError, TypeError) as exc:
                raise DatasetError("BUSINESS_TAXONOMY must be a literal mapping") from exc
    require(isinstance(value, dict) and value, "Missing BUSINESS_TAXONOMY literal")
    for primary, actions in value.items():
        require(isinstance(primary, str) and primary, "Invalid taxonomy domain")
        require(isinstance(actions, (list, tuple)) and actions, "Invalid taxonomy actions")
        require(all(isinstance(a, str) and a for a in actions), "Invalid taxonomy action")
        require(len(set(actions)) == len(actions), "Duplicate taxonomy action")
    require(len(value) == 9 and sum(map(len, value.values())) == 17,
            "Taxonomy must contain exactly 9 domains and 17 domain/action pairs")
    return {primary: tuple(actions) for primary, actions in value.items()}


def load_source(path: Path, *, canonical: bool = True) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    data = path.read_bytes()
    blob_sha = hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()
    if canonical:
        require(len(data) == SOURCE_BYTES, f"Canonical source size mismatch: {len(data)}")
        require(blob_sha == SOURCE_BLOB_SHA, "Canonical source Git blob SHA mismatch")
    try:
        text = data.decode("utf-8")
    except UnicodeError as exc:
        raise DatasetError("Source must be UTF-8") from exc
    rows = []
    sessions = set()
    roles: Counter[str] = Counter()
    physical_lines = text.split("\n")
    if physical_lines[-1] == "":
        physical_lines.pop()  # A final LF terminates a row; it is not an extra blank row.
    header_rows = 0
    embedded_tab_text_rows = 0
    anomalies = []
    for number, physical_line in enumerate(physical_lines, 1):
        line = physical_line.rstrip("\r")
        if number == 1 and line == SOURCE_HEADER:
            header_rows = 1
            continue
        fields = line.split("\t", 6)
        if len(fields) < 7:
            anomalies.append({"source_line": number, "field_count": len(fields),
                              "source_line_sha256": digest(line.encode("utf-8")),
                              "error": "expected at least 7 TSV fields"})
            continue
        session, role, query = fields[0], fields[2], fields[6]
        embedded_tab_text_rows += "\t" in query
        require(bool(session.strip()), f"Source line {number}: empty session ID")
        require(role in {"0", "1"}, f"Source line {number}: invalid role {role!r}")
        sessions.add(session)
        roles[role] += 1
        rows.append({
            "source_line": number,
            "source_dialogue_id": session,
            "source_role": "user" if role == "0" else "assistant",
            "source_query": query,
            "source_id": f"jddc:{session}:{number}",
            "source_line_sha256": digest(line.encode("utf-8")),
        })
    if anomalies:
        raise SourceFormatError(anomalies)
    require(bool(rows), "Source is empty")
    user_rows = [r for r in rows if r["source_role"] == "user"]
    return rows, {
        "repository": SOURCE_REPOSITORY,
        "commit": SOURCE_COMMIT if canonical else None,
        "path": "data/chat.txt" if canonical else path.name,
        "raw_url": f"https://raw.githubusercontent.com/SimonJYang/JDDC-Baseline-Seq2Seq/{SOURCE_COMMIT}/data/chat.txt" if canonical else None,
        "sha256": digest(data), "git_blob_sha1": blob_sha,
        "byte_count": len(data), "canonical_source_verified": canonical,
        "total_rows": len(rows), "physical_rows": len(physical_lines),
        "header_rows": header_rows, "parse_anomalies": [], "session_count": len(sessions),
        "embedded_tab_text_rows": embedded_tab_text_rows,
        "row_parser": "Split physical LF-delimited rows at the first 6 tabs only; preserve all remaining tabs in text; remove terminal CR; skip only the exact first-row header",
        "user_rows": roles["0"], "assistant_rows": roles["1"],
        "nonempty_user_rows": sum(bool(normalized_query(r["source_query"])) for r in user_rows),
        "distinct_normalized_user_queries": len({normalized_query(r["source_query"]) for r in user_rows if normalized_query(r["source_query"])}),
        "upstream_readme_unit": "10000 sessions; the project's sample unit is a user utterance",
        "upstream_intent_labels": False,
        "license_declaration": "No LICENSE file or declared repository license at the pinned commit",
        "source_line_sha256_definition": "SHA-256 of UTF-8 TSV row without its newline",
    }


def validate_labels(labels: Any, taxonomy: dict[str, tuple[str, ...]], case: str) -> list[dict[str, str]]:
    require(isinstance(labels, list) and labels, f"{case}: expected_intents must be nonempty")
    seen = set()
    result = []
    for label in labels:
        require(isinstance(label, dict), f"{case}: intent must be an object")
        primary, action = label.get("primary"), label.get("action")
        require(isinstance(primary, str) and primary in taxonomy and action in taxonomy[primary],
                f"{case}: unknown label {primary}/{action}")
        require((primary, action) not in seen, f"{case}: duplicate intent label")
        seen.add((primary, action))
        result.append({"primary": primary, "action": action})
    return result


def validate_history(history: Any, source: dict[str, Any], source_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Match supplied context to an ordered subsequence of earlier source rows."""
    require(isinstance(history, list), f"Line {source['source_line']}: history must be an array")
    previous = [r for r in source_rows if r["source_dialogue_id"] == source["source_dialogue_id"] and r["source_line"] < source["source_line"]]
    cursor = 0
    result = []
    for turn in history:
        require(isinstance(turn, dict) and turn.get("role") in {"user", "assistant"}
                and isinstance(turn.get("content"), str) and turn["content"].strip(),
                f"Line {source['source_line']}: invalid history role/content")
        match = None
        for index in range(cursor, len(previous)):
            candidate = previous[index]
            if candidate["source_role"] == turn["role"] and candidate["source_query"] == turn["content"]:
                if "source_line" in turn and turn["source_line"] != candidate["source_line"]:
                    continue
                match, cursor = candidate, index + 1
                break
        require(match is not None, f"Line {source['source_line']}: history does not match earlier source dialogue")
        result.append({"role": turn["role"], "content": turn["content"], "source_line": match["source_line"]})
    return result


def make_cases(annotations: list[dict[str, Any]], source_rows: list[dict[str, Any]], source_sha: str,
               taxonomy: dict[str, tuple[str, ...]], test_size: int) -> list[dict[str, Any]]:
    require(len(annotations) == test_size, f"Expected {test_size} annotations, received {len(annotations)}")
    by_line = {r["source_line"]: r for r in source_rows}
    sessions, source_lines = set(), set()
    owners: dict[str, int] = {}
    cases = []
    for number, annotation in enumerate(annotations, 1):
        line = annotation.get("source_line")
        require(type(line) is int and line in by_line, f"Annotation {number}: invalid source_line")
        source = by_line[line]
        require(source["source_role"] == "user", f"Source line {line}: annotation points to non-user role")
        require(line not in source_lines, f"Source line {line}: duplicate annotation source")
        session = source["source_dialogue_id"]
        require(session not in sessions, f"Source line {line}: duplicate test session {session}")
        query, transformation = annotation.get("query"), annotation.get("transformation")
        require(isinstance(query, str) and normalized_query(query), f"Source line {line}: empty query")
        require(transformation in {"verbatim", "adapted"}, f"Source line {line}: invalid transformation")
        require(isinstance(annotation.get("rationale"), str) and annotation["rationale"].strip(),
                f"Source line {line}: missing semantic annotation rationale")
        if transformation == "verbatim":
            require(query == source["source_query"], f"Source line {line}: verbatim query differs from source original")
            if "source_query" in annotation:
                require(annotation["source_query"] == source["source_query"], f"Source line {line}: wrong source_query")
            adaptation_reason = None
        else:
            require(annotation.get("source_query") == source["source_query"], f"Source line {line}: adapted source_query differs from source original")
            adaptation_reason = annotation.get("adaptation_reason", annotation.get("reason"))
            require(isinstance(adaptation_reason, str) and adaptation_reason.strip(), f"Source line {line}: adapted query needs adaptation_reason")
            require(query != source["source_query"], f"Source line {line}: unchanged query must be marked verbatim")
        for text in (source["source_query"], query):
            normalized = normalized_query(text)
            require(normalized, f"Source line {line}: empty normalized original query")
            require(normalized not in owners or owners[normalized] == line,
                    f"Source line {line}: duplicate normalized source/annotated query")
            owners[normalized] = line
        labels = validate_labels(annotation.get("expected_intents"), taxonomy, f"Source line {line}")
        case = {
            "id": f"jddc-intent-{number:03d}", "origin": "jddc",
            **source, "source_sha256": source_sha,
            "query": query, "expected_intents": labels,
            "rationale": annotation["rationale"], "transformation": transformation,
            "annotation_status": "adjudicated", "annotation_method": ANNOTATION_METHOD,
            "split": "test", "history": validate_history(annotation.get("history", []), source, source_rows),
        }
        if adaptation_reason is not None:
            case["adaptation_reason"] = adaptation_reason
        for key in ("expected_slots", "needs_clarification", "previous_turns", "review_rationale", "reviewer", "annotation_notes"):
            if key in annotation:
                case[key] = annotation[key]
        require(isinstance(case.get("expected_slots", {}), dict), f"Source line {line}: expected_slots must be an object")
        require("needs_clarification" not in case or isinstance(case["needs_clarification"], bool), f"Source line {line}: invalid needs_clarification")
        previous_turns = case.get("previous_turns", [])
        require(isinstance(previous_turns, list) and all(isinstance(x, str) for x in previous_turns), f"Source line {line}: previous_turns must be string array")
        # previous_turns triggers classifier state; require actual earlier user turns.
        if previous_turns:
            validate_history([{"role": "user", "content": x} for x in previous_turns], source, source_rows)
        sessions.add(session)
        source_lines.add(line)
        cases.append(case)
    return cases


def coverage(cases: list[dict[str, Any]], taxonomy: dict[str, tuple[str, ...]]) -> dict[str, Any]:
    pairs, domains, transformations = Counter(), Counter(), Counter()
    for row in cases:
        transformations[row["transformation"]] += 1
        for label in row["expected_intents"]:
            pairs[f"{label['primary']}/{label['action']}"] += 1
            domains[label["primary"]] += 1
    required = {f"{p}/{a}" for p, actions in taxonomy.items() for a in actions}
    missing = sorted(required - pairs.keys())
    require(not missing, f"Missing business intent/action coverage: {', '.join(missing)}")
    return {
        "domain_count": len(domains), "sub_intent_count": len(pairs),
        "domain_label_counts": dict(sorted(domains.items())),
        "sub_intent_label_counts": dict(sorted(pairs.items())),
        "transformation_counts": dict(sorted(transformations.items())),
        "multi_intent_cases": sum(len(r["expected_intents"]) > 1 for r in cases),
        "count_definition": "Label incidence counts; a multi-intent case contributes to every assigned label",
        "missing_sub_intents": missing,
    }


def prompt_records(paths: list[Path]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Read every JSON/JSONL prompt example, with fail-closed parsing."""
    records, files = [], []
    seen_paths = set()
    def walk(value: Any) -> None:
        if isinstance(value, dict):
            if any(k in value for k in ("query", "source_query", "source_id", "source_dialogue_id", "session_id", "source_session_id")):
                records.append(value)
            for child in value.values():
                if isinstance(child, (list, dict)):
                    walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
    for requested in paths:
        require(requested.exists(), f"Prompt path does not exist: {requested}")
        candidates = sorted(requested.rglob("*")) if requested.is_dir() else [requested]
        for path in candidates:
            if not path.is_file() or path.suffix.lower() not in {".jsonl", ".json"}:
                continue
            resolved = path.resolve()
            if resolved in seen_paths:
                continue
            seen_paths.add(resolved)
            data = path.read_bytes()
            label = path.relative_to(requested).as_posix() if requested.is_dir() else path.name
            files.append({"path": label, "sha256": digest(data), "byte_count": len(data)})
            if path.suffix.lower() == ".jsonl":
                walk(read_jsonl(path, allow_empty=True))
            else:
                try:
                    walk(json.loads(data.decode("utf-8-sig")))
                except (json.JSONDecodeError, UnicodeError) as exc:
                    raise DatasetError(f"Invalid prompt JSON: {path}") from exc
    return records, files


def check_prompt_leakage(cases: list[dict[str, Any]], source_rows: list[dict[str, Any]], prompts: list[dict[str, Any]]) -> dict[str, Any]:
    sessions = {r["source_dialogue_id"] for r in cases}
    # Include every source utterance from held-out sessions, even outside the 10000 sample.
    heldout_rows = [r for r in source_rows if r["source_dialogue_id"] in sessions]
    queries = {normalized_query(r[key]) for r in cases for key in ("source_query", "query")}
    source_ids = {r["source_id"] for r in heldout_rows}
    leaks = []
    for index, row in enumerate(prompts, 1):
        reasons = []
        if any(isinstance(row.get(k), str) and row[k] in sessions for k in ("source_dialogue_id", "source_session_id", "session_id")):
            reasons.append("source_dialogue_id")
        if isinstance(row.get("source_id"), str) and row["source_id"] in source_ids:
            reasons.append("source_id")
        if any(isinstance(row.get(k), str) and normalized_query(row[k]) in queries for k in ("query", "source_query")):
            reasons.append("normalized_query")
        if reasons:
            leaks.append({"prompt_record": index, "reasons": reasons})
    require(not leaks, f"Prompt leakage detected: {json.dumps(leaks[:10], ensure_ascii=False)}")
    return {
        "status": "passed", "prompt_records_checked": len(prompts),
        "heldout_full_source_rows_checked": len(heldout_rows),
        "heldout_sessions_checked": len(sessions),
        "check_scope": "Exact normalized test original/final query; source ID and dialogue ID include all original rows in held-out sessions",
        "semantic_paraphrase_leakage": "Not measured by exact checks; independent annotation review is recorded separately",
    }


def sample_source(source_rows: list[dict[str, Any]], cases: list[dict[str, Any]], source_sha: str,
                  sample_size: int, seed: int) -> list[dict[str, Any]]:
    require(type(sample_size) is int and sample_size >= len(cases), "sample_size must be at least test_size")
    anchors = {r["source_line"] for r in cases}
    heldout_sessions = {r["source_dialogue_id"] for r in cases}
    reserved = {normalized_query(r[k]) for r in cases for k in ("query", "source_query")}
    candidates: dict[str, dict[str, Any]] = {}
    for row in source_rows:
        if row["source_role"] != "user":
            continue
        norm = normalized_query(row["source_query"])
        if norm and norm not in reserved:
            # Stable earliest source row represents duplicate raw utterances.
            candidates.setdefault(norm, row)
    need = sample_size - len(anchors)
    require(len(candidates) >= need, f"Insufficient distinct user utterances: need {need}, available {len(candidates)}")
    selected = random.Random(seed).sample(list(candidates.values()), need)
    by_line = {r["source_line"]: r for r in source_rows}
    selected.extend(by_line[line] for line in sorted(anchors))
    sample = []
    for row in sorted(selected, key=lambda r: r["source_line"]):
        sample.append({
            **row, "origin": "jddc", "source_sha256": source_sha,
            "query": row["source_query"],
            "split": "test_holdout" if row["source_dialogue_id"] in heldout_sessions else "development",
            "is_test_anchor": row["source_line"] in anchors,
            "sampling_method": "coverage_enriched_sample",
        })
    return sample


def audit_records(source_rows: list[dict[str, Any]], source_info: dict[str, Any],
                  sample: list[dict[str, Any]], cases: list[dict[str, Any]],
                  heldout: list[dict[str, Any]], development: list[dict[str, Any]],
                  taxonomy: dict[str, tuple[str, ...]], prompts: list[dict[str, Any]],
                  sample_size: int, test_size: int) -> dict[str, Any]:
    require(len(sample) == sample_size, f"Expected {sample_size} raw sample rows, received {len(sample)}")
    require(len(cases) == test_size, f"Expected {test_size} test cases, received {len(cases)}")
    # Reconstruct the cases from source rows; this revalidates roles, text, labels,
    # distinct sessions and the provenance of any conversation history.
    rebuilt = make_cases(cases, source_rows, source_info["sha256"], taxonomy, test_size)
    for actual, expected in zip(cases, rebuilt, strict=True):
        for key, value in expected.items():
            require(actual.get(key) == value, f"{actual.get('id')}: invalid case field {key}")
    case_ids = {r["id"] for r in cases}
    require(len(case_ids) == len(cases), "Duplicate test case ID")
    sessions = {r["source_dialogue_id"] for r in cases}
    anchors = {r["source_line"] for r in cases}
    source_index = {r["source_line"]: r for r in source_rows}
    lines, queries = set(), set()
    for row in sample:
        line = row.get("source_line")
        require(type(line) is int and line in source_index, "Invalid raw sample source_line")
        original = source_index[line]
        require(original["source_role"] == "user", f"Raw sample source line {line} is not a user")
        for key, value in original.items():
            require(row.get(key) == value, f"Raw source line {line}: field {key} differs from original")
        require(row.get("query") == original["source_query"], f"Raw source line {line}: query changed")
        norm = normalized_query(row["query"])
        require(norm and line not in lines and norm not in queries, f"Raw sample duplicate line or normalized query: {line}")
        require(row.get("source_sha256") == source_info["sha256"], f"Raw source line {line}: wrong source_sha256")
        require(row.get("origin") == "jddc" and row.get("sampling_method") == "coverage_enriched_sample", f"Raw source line {line}: wrong provenance")
        expected_split = "test_holdout" if row["source_dialogue_id"] in sessions else "development"
        require(row.get("split") == expected_split, f"Raw source line {line}: wrong session split")
        require(row.get("is_test_anchor") is (line in anchors), f"Raw source line {line}: wrong anchor flag")
        lines.add(line)
        queries.add(norm)
    require(anchors <= lines, "Raw sample is missing test anchors")
    require([r["source_line"] for r in sample] == sorted(lines), "Raw sample must be in source-line order")
    require(heldout == [r for r in sample if r["split"] == "test_holdout"], "Heldout pool differs from sample partition")
    require(development == [r for r in sample if r["split"] == "development"], "Development pool differs from sample partition")
    heldout_sessions = {r["source_dialogue_id"] for r in heldout}
    development_sessions = {r["source_dialogue_id"] for r in development}
    require(heldout_sessions == sessions and not sessions & development_sessions, "Development/test sessions overlap")
    case_queries = {normalized_query(r[k]) for r in cases for k in ("query", "source_query")}
    require(not case_queries & {normalized_query(r["query"]) for r in development}, "Development/test normalized query overlap")
    return {
        "status": "passed", "sample_size": len(sample), "test_size": len(cases),
        "sample_unit": "distinct normalized original user utterance",
        "sampling_method": "coverage_enriched_sample",
        "test_unique_session_count": len(sessions),
        "heldout_source_pool_size": len(heldout), "development_pool_size": len(development),
        "sample_source_re_read": "passed", "source_role_check": "passed",
        "source_query_match": "passed", "normalized_query_deduplication": "passed",
        "session_disjointness": "passed", "test_anchor_inclusion": "passed",
        "history_source_match": "passed", "coverage": coverage(cases, taxonomy),
        "prompt_leakage": check_prompt_leakage(cases, source_rows, prompts),
        "classifier_invoked": False, "prediction_metrics": None,
    }


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def build_dataset(source: Path, annotations: Path, output: Path, taxonomy_path: Path = DEFAULT_TAXONOMY,
                  prompt_paths: list[Path] | None = None, *, sample_size: int = 10_000,
                  test_size: int = 214, seed: int = 20261127, canonical_source: bool = True) -> dict[str, Any]:
    require(type(test_size) is int and test_size > 0, "test_size must be positive")
    taxonomy = load_taxonomy(taxonomy_path)
    try:
        source_rows, source_info = load_source(source, canonical=canonical_source)
    except SourceFormatError as exc:
        atomic_write(output / "source_parse_anomalies.json", encoded_json({
            "status": "failed", "source_sha256": digest(source.read_bytes()),
            "anomaly_count": len(exc.anomalies), "anomalies": exc.anomalies,
            "policy": "No malformed row is silently dropped; benchmark generation stopped",
        }, pretty=True))
        raise
    annotation_rows = read_jsonl(annotations)
    cases = make_cases(annotation_rows, source_rows, source_info["sha256"], taxonomy, test_size)
    prompts, prompt_files = prompt_records(prompt_paths or [])
    sample = sample_source(source_rows, cases, source_info["sha256"], sample_size, seed)
    heldout = [r for r in sample if r["split"] == "test_holdout"]
    development = [r for r in sample if r["split"] == "development"]
    audit = audit_records(source_rows, source_info, sample, cases, heldout, development,
                          taxonomy, prompts, sample_size, test_size)
    datasets = dict(zip(ARTIFACTS, (sample, cases, heldout, development), strict=True))
    payloads = {name: encoded_jsonl(rows) for name, rows in datasets.items()}
    manifest = {
        "schema_version": "ecomcare-jddc-intent-v1", "source": source_info,
        "sampling": {
            "method": "coverage_enriched_sample", "sample_size": sample_size,
            "unit": "distinct normalized original user utterance", "test_size": test_size,
            "seed": seed, "rng": "Python random.Random.sample with source-order candidates",
            "anchor_rule": "All reviewed annotation source utterances included before random fill",
            "deduplication": NORMALIZATION,
            "duplicate_representative": "Earliest source row, except reviewed test anchors take priority",
            "test_query_exclusion": "Random fill excludes normalized test original and adapted queries",
            "selection_bias": "Coverage-enriched annotated anchors; not an unbiased estimate of natural traffic proportions",
        },
        "annotation": {
            "status": "adjudicated", "method": ANNOTATION_METHOD,
            "input_file": annotations.name, "input_sha256": digest(annotations.read_bytes()),
            "label_owner": "EcomCare project taxonomy; not upstream JDDC labels",
            "review_scope": "Semantic review is supplied by the annotation authors; this tool validates structural and source contracts",
        },
        "taxonomy": {"domains": taxonomy, "sha256": digest(taxonomy_path.read_bytes())},
        "split_policy": "All sampled utterances from every test session are test_holdout; all other sampled sessions are development",
        "prompt_examples": {"files": prompt_files, "records_checked": len(prompts)},
        "artifacts": {name: {"sha256": digest(payloads[name]), "byte_count": len(payloads[name]), "rows": len(rows)} for name, rows in datasets.items()},
        "builder_sha256": digest(Path(__file__).read_bytes()),
        "coverage": audit["coverage"], "classifier_invoked": False,
    }
    payloads["manifest.json"] = encoded_json(manifest, pretty=True)
    audit["artifact_hashes"] = {name: info["sha256"] for name, info in manifest["artifacts"].items()}
    audit["manifest_sha256"] = digest(payloads["manifest.json"])
    payloads["audit.json"] = encoded_json(audit, pretty=True)
    # Do not replace an input while publishing output artifacts.
    protected = {source.resolve(), annotations.resolve(), taxonomy_path.resolve()}
    require(not any((output / name).resolve() in protected for name in payloads), "Output would overwrite an input")
    if output.exists() and any(output.iterdir()):
        require(
            all((output / name).is_file() and (output / name).read_bytes() == payload
                for name, payload in payloads.items()),
            "Dataset version already exists with different artifacts; use a new output directory",
        )
        return audit_dataset(source, output, taxonomy_path, prompt_paths or [],
                             sample_size=sample_size, test_size=test_size,
                             canonical_source=canonical_source)
    for name, payload in payloads.items():
        atomic_write(output / name, payload)
    return audit_dataset(source, output, taxonomy_path, prompt_paths or [], sample_size=sample_size,
                         test_size=test_size, canonical_source=canonical_source)


def audit_dataset(source: Path, output: Path, taxonomy_path: Path = DEFAULT_TAXONOMY,
                  prompt_paths: list[Path] | None = None, *, sample_size: int = 10_000,
                  test_size: int = 214, canonical_source: bool = True) -> dict[str, Any]:
    """Re-read exported artifacts and the original source; never trust manifest counts."""
    taxonomy = load_taxonomy(taxonomy_path)
    source_rows, source_info = load_source(source, canonical=canonical_source)
    manifest_data = (output / "manifest.json").read_bytes()
    manifest = json.loads(manifest_data)
    require(manifest.get("source") == source_info, "Manifest source provenance mismatch")
    require(manifest.get("sampling", {}).get("sample_size") == sample_size and manifest.get("sampling", {}).get("test_size") == test_size, "Manifest target count mismatch")
    require(manifest.get("taxonomy", {}).get("sha256") == digest(taxonomy_path.read_bytes()), "Taxonomy file hash changed")
    expected_taxonomy = {k: list(v) for k, v in taxonomy.items()}
    require(manifest.get("taxonomy", {}).get("domains") == expected_taxonomy, "Manifest taxonomy differs from source taxonomy")
    datasets = {}
    for name in ARTIFACTS:
        data = (output / name).read_bytes()
        info = manifest.get("artifacts", {}).get(name, {})
        require(info.get("sha256") == digest(data) and info.get("byte_count") == len(data), f"Artifact byte/hash mismatch: {name}")
        datasets[name] = read_jsonl(output / name, allow_empty=True)
        require(info.get("rows") == len(datasets[name]), f"Artifact row count mismatch: {name}")
    prompts, prompt_files = prompt_records(prompt_paths or [])
    require(manifest.get("prompt_examples") == {"files": prompt_files, "records_checked": len(prompts)}, "Prompt source files changed or were omitted from audit")
    report = audit_records(source_rows, source_info, *[datasets[name] for name in ARTIFACTS],
                           taxonomy, prompts, sample_size, test_size)
    seed = manifest.get("sampling", {}).get("seed")
    require(type(seed) is int, "Manifest must record an integer sampling seed")
    replayed_sample = sample_source(source_rows, datasets["intent_test.jsonl"], source_info["sha256"], sample_size, seed)
    require(datasets["raw_sample.jsonl"] == replayed_sample, "Raw sample differs from fixed-seed source replay")
    require(manifest.get("coverage") == report["coverage"], "Manifest label coverage mismatch")
    require(manifest.get("annotation", {}).get("status") == "adjudicated" and manifest.get("annotation", {}).get("method") == ANNOTATION_METHOD, "Wrong manifest annotation method/status")
    report["artifact_hashes"] = {name: digest((output / name).read_bytes()) for name in ARTIFACTS}
    report["manifest_sha256"] = digest(manifest_data)
    stored_audit = json.loads((output / "audit.json").read_bytes())
    require(stored_audit == report, "Stored audit report differs from independent source/artifact audit")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("build", "audit"):
        sub = commands.add_parser(command)
        sub.add_argument("--source", required=True, type=Path, help="Original pinned JDDC chat.txt, preserving its header and bytes")
        sub.add_argument("--output", required=True, type=Path)
        sub.add_argument("--taxonomy", type=Path, default=DEFAULT_TAXONOMY)
        sub.add_argument("--prompt-examples", action="append", type=Path, default=[], help="JSON/JSONL file or directory; repeatable")
        sub.add_argument("--sample-size", type=int, default=10_000)
        sub.add_argument("--test-size", type=int, default=214)
        sub.add_argument("--allow-test-source", action="store_true", help="Accept a noncanonical source for small synthetic utility tests; recorded as unverified")
        if command == "build":
            sub.add_argument("--annotations", required=True, type=Path)
            sub.add_argument("--seed", type=int, default=20261127)
    args = parser.parse_args()
    if args.allow_test_source and args.sample_size == 10_000 and args.test_size == 214:
        parser.error("--allow-test-source is restricted to nonproduction target counts")
    kwargs = {"sample_size": args.sample_size, "test_size": args.test_size, "canonical_source": not args.allow_test_source}
    try:
        if args.command == "build":
            report = build_dataset(args.source, args.annotations, args.output, args.taxonomy,
                                   args.prompt_examples, seed=args.seed, **kwargs)
        else:
            report = audit_dataset(args.source, args.output, args.taxonomy, args.prompt_examples, **kwargs)
    except (DatasetError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({k: report[k] for k in ("status", "sample_size", "test_size", "test_unique_session_count", "coverage")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
