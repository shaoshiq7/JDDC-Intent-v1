"""Utility contract tests with a small, explicitly synthetic TSV source."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

import build_jddc_benchmark as builder


class BuilderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="jddc-builder-test-")
        self.root = Path(self.temporary.name)
        self.source = self.root / "synthetic_chat.txt"
        self.annotations = self.root / "annotations.jsonl"
        self.taxonomy = self.root / "taxonomy.py"
        self.output = self.root / "result"
        taxonomy = {
            "ORDER": ("QUERY", "MODIFY", "CANCEL"),
            "AFTER_SALES": ("APPLY", "CONSULT"), "POLICY": ("CONSULT",),
            "LOGISTICS": ("QUERY",), "ACCOUNT": ("QUERY", "MODIFY"),
            "PAYMENT": ("QUERY",), "PRODUCT": ("QUERY", "COMPARE"),
            "CART": ("QUERY", "ADD", "REMOVE"), "COMPLAINT": ("APPLY", "QUERY"),
        }
        self.taxonomy.write_text("BUSINESS_TAXONOMY = " + repr(taxonomy), encoding="utf-8")
        self.lines = []
        for index in range(32):
            session = f"synthetic-session-{index:03d}"
            for role, text in (("0", f"Synthetic original request {index}"),
                               ("1", f"Synthetic assistant reply {index}"),
                               ("0", f"Synthetic additional request {index}")):
                self.lines.append("\t".join((session, "unused", role, "unused", "unused", "unused", text)))
        self.write_source()
        self.rows = []
        for index, (primary, action) in enumerate((p, a) for p, actions in taxonomy.items() for a in actions):
            self.rows.append({
                "source_line": index * 3 + 1,
                "query": f"Synthetic original request {index}",
                "expected_intents": [{"primary": primary, "action": action}],
                "rationale": "Synthetic utility test fixture only, not a semantic annotation.",
                "transformation": "verbatim",
            })
        self.write_annotations()

    def tearDown(self):
        self.temporary.cleanup()

    def write_source(self):
        self.source.write_text("\n".join(self.lines) + "\n", encoding="utf-8", newline="\n")

    def write_annotations(self):
        self.annotations.write_bytes(builder.encoded_jsonl(self.rows))

    def build(self, **kwargs):
        return builder.build_dataset(
            self.source, self.annotations, self.output, self.taxonomy,
            sample_size=25, test_size=17, seed=7, canonical_source=False, **kwargs,
        )

    def audit(self):
        return builder.audit_dataset(self.source, self.output, self.taxonomy,
                                     sample_size=25, test_size=17, canonical_source=False)

    def test_build_is_reproducible_and_sessions_are_held_out(self):
        first = self.build()
        before = {p.name: p.read_bytes() for p in self.output.iterdir()}
        self.assertEqual(first, self.build())
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.output.iterdir()})
        sample = builder.read_jsonl(self.output / "raw_sample.jsonl")
        cases = builder.read_jsonl(self.output / "intent_test.jsonl")
        holdout = builder.read_jsonl(self.output / "heldout_source_pool.jsonl")
        development = builder.read_jsonl(self.output / "development_pool.jsonl")
        self.assertEqual(len(sample), 25)
        self.assertEqual(len(cases), 17)
        self.assertEqual(len({r["source_dialogue_id"] for r in cases}), 17)
        self.assertFalse({r["source_dialogue_id"] for r in holdout} & {r["source_dialogue_id"] for r in development})
        self.assertEqual(len(holdout) + len(development), 25)
        self.assertEqual(first["coverage"]["domain_count"], 9)
        self.assertEqual(first["coverage"]["sub_intent_count"], 17)
        self.assertEqual(first, self.audit())

    def test_bad_source_role_is_rejected(self):
        self.lines[0] = self.lines[0].replace("\t0\t", "\tinvalid\t")
        self.write_source()
        with self.assertRaisesRegex(builder.DatasetError, "invalid role"):
            self.build()

    def test_exact_header_is_skipped_without_renumbering_source_lines(self):
        self.lines.insert(0, builder.SOURCE_HEADER)
        self.write_source()
        for row in self.rows:
            row["source_line"] += 1
        self.write_annotations()
        self.build()
        source_rows, info = builder.load_source(self.source, canonical=False)
        self.assertEqual(info["header_rows"], 1)
        self.assertEqual(info["physical_rows"], 97)
        self.assertEqual(info["total_rows"], 96)
        self.assertEqual(source_rows[0]["source_line"], 2)
        cases = builder.read_jsonl(self.output / "intent_test.jsonl")
        self.assertEqual(cases[0]["source_line"], 2)
        self.assertEqual(cases[0]["source_id"], "jddc:synthetic-session-000:2")

    def test_unicode_line_separators_inside_content_are_preserved(self):
        embedded = "Synthetic original\u0085request\u2028zero\u2029with\vseparators"
        self.lines[0] = self.lines[0].rsplit("\t", 1)[0] + "\t" + embedded
        self.rows[0]["query"] = embedded
        self.write_source()
        self.write_annotations()
        # JSONL serializes NEL literally; its record reader must also preserve it.
        self.build()
        source_rows, info = builder.load_source(self.source, canonical=False)
        self.assertEqual(info["total_rows"], 96)
        self.assertEqual(source_rows[0]["source_query"], embedded)

    def test_embedded_tabs_in_query_are_preserved(self):
        original = "\tSynthetic\trequest 0\t"
        self.lines[0] = self.lines[0].rsplit("\t", 1)[0] + "\t" + original
        self.rows[0]["query"] = original
        self.write_source()
        self.write_annotations()
        self.build()
        source_rows, info = builder.load_source(self.source, canonical=False)
        self.assertEqual(info["embedded_tab_text_rows"], 1)
        self.assertEqual(source_rows[0]["source_query"], original)
        self.assertEqual(builder.read_jsonl(self.output / "intent_test.jsonl")[0]["query"], original)

    def test_fewer_than_seven_fields_is_rejected_with_line_audit_evidence(self):
        self.lines[4] = self.lines[4].rsplit("\t", 1)[0]
        self.write_source()
        with self.assertRaises(builder.SourceFormatError) as raised:
            builder.load_source(self.source, canonical=False)
        self.assertEqual(raised.exception.anomalies[0]["source_line"], 5)
        self.assertEqual(raised.exception.anomalies[0]["field_count"], 6)
        self.assertEqual(len(raised.exception.anomalies[0]["source_line_sha256"]), 64)

    def test_assistant_anchor_is_rejected(self):
        self.rows[0]["source_line"] = 2
        self.rows[0]["query"] = "Synthetic assistant reply 0"
        self.write_annotations()
        with self.assertRaisesRegex(builder.DatasetError, "non-user role"):
            self.build()

    def test_wrong_original_text_is_rejected(self):
        self.rows[0]["query"] = "Fabricated original"
        self.write_annotations()
        with self.assertRaisesRegex(builder.DatasetError, "differs from source original"):
            self.build()

    def test_same_session_different_source_lines_is_rejected(self):
        self.rows[1]["source_line"] = 3
        self.rows[1]["query"] = "Synthetic additional request 0"
        self.write_annotations()
        with self.assertRaisesRegex(builder.DatasetError, "duplicate test session"):
            self.build()

    def test_duplicate_normalized_original_is_rejected(self):
        self.lines[3] = self.lines[3].rsplit("\t", 1)[0] + "\tＳｙｎｔｈｅｔｉｃ original request 0"
        self.rows[1]["query"] = "Ｓｙｎｔｈｅｔｉｃ original request 0"
        self.write_source()
        self.write_annotations()
        with self.assertRaisesRegex(builder.DatasetError, "duplicate normalized"):
            self.build()

    def test_duplicate_adapted_query_is_rejected(self):
        for index in (0, 1):
            self.rows[index].update({"transformation": "adapted", "source_query": self.rows[index]["query"],
                                     "query": "Same adapted evaluation request", "adaptation_reason": "Utility fixture"})
        self.write_annotations()
        with self.assertRaisesRegex(builder.DatasetError, "duplicate normalized"):
            self.build()

    def test_missing_subintent_coverage_is_rejected(self):
        self.rows[-1]["expected_intents"] = deepcopy(self.rows[0]["expected_intents"])
        self.write_annotations()
        with self.assertRaisesRegex(builder.DatasetError, "Missing business intent/action coverage"):
            self.build()

    def test_adapted_query_requires_original_and_reason(self):
        self.rows[0].update(transformation="adapted", query="Adapted request")
        self.write_annotations()
        with self.assertRaisesRegex(builder.DatasetError, "adapted source_query"):
            self.build()
        self.rows[0]["source_query"] = "Synthetic original request 0"
        self.write_annotations()
        with self.assertRaisesRegex(builder.DatasetError, "adaptation_reason"):
            self.build()
        self.rows[0]["adaptation_reason"] = "Explicit synthetic utility fixture"
        self.write_annotations()
        self.build()
        case = builder.read_jsonl(self.output / "intent_test.jsonl")[0]
        self.assertEqual(case["source_query"], "Synthetic original request 0")
        self.assertEqual(case["query"], "Adapted request")

    def test_prompt_query_source_and_session_leakage_are_rejected(self):
        prompt_file = self.root / "prompt.jsonl"
        for row in (
            {"query": "  SYNTHETIC original request 0 "},
            {"source_id": "jddc:synthetic-session-000:1"},
            {"source_dialogue_id": "synthetic-session-000", "query": "Unrelated"},
            {"source_id": "jddc:synthetic-session-000:2"},
        ):
            with self.subTest(prompt=row):
                prompt_file.write_bytes(builder.encoded_jsonl([row]))
                with self.assertRaisesRegex(builder.DatasetError, "Prompt leakage"):
                    self.build(prompt_paths=[prompt_file])

    def test_other_heldout_session_text_is_not_a_test_query_overlap(self):
        prompt_file = self.root / "prompt.jsonl"
        prompt_file.write_bytes(builder.encoded_jsonl([{"query": "Synthetic assistant reply 0"}]))
        self.build(prompt_paths=[prompt_file])

    def test_exact_source_history_is_checked(self):
        self.rows[0]["source_line"] = 3
        self.rows[0]["query"] = "Synthetic additional request 0"
        self.rows[0]["history"] = [
            {"role": "user", "content": "Synthetic original request 0"},
            {"role": "assistant", "content": "Synthetic assistant reply 0"},
        ]
        self.write_annotations()
        self.build()
        self.rows[0]["history"][0]["content"] = "Invented earlier context"
        self.write_annotations()
        with self.assertRaisesRegex(builder.DatasetError, "history does not match"):
            self.build()

    def test_artifact_tamper_is_detected(self):
        self.build()
        path = self.output / "raw_sample.jsonl"
        rows = builder.read_jsonl(path)
        rows[0]["query"] = "Changed after build"
        path.write_bytes(builder.encoded_jsonl(rows))
        with self.assertRaisesRegex(builder.DatasetError, "Artifact byte/hash mismatch"):
            self.audit()

    def test_rehashed_wrong_source_text_is_still_detected(self):
        self.build()
        path = self.output / "raw_sample.jsonl"
        rows = builder.read_jsonl(path)
        rows[0]["query"] = "Changed after build"
        data = builder.encoded_jsonl(rows)
        path.write_bytes(data)
        manifest_path = self.output / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["artifacts"][path.name].update(sha256=builder.digest(data), byte_count=len(data))
        manifest_path.write_bytes(builder.encoded_json(manifest, pretty=True))
        with self.assertRaisesRegex(builder.DatasetError, "query changed"):
            self.audit()

    def test_changed_annotations_cannot_overwrite_a_frozen_version(self) -> None:
        self.build()
        original_files = {p.name: p.read_bytes() for p in self.output.iterdir()}
        self.rows[0]["expected_intents"], self.rows[1]["expected_intents"] = (
            self.rows[1]["expected_intents"], self.rows[0]["expected_intents"]
        )
        self.write_annotations()
        with self.assertRaisesRegex(builder.DatasetError, "use a new output directory"):
            self.build()
        self.assertEqual(original_files, {p.name: p.read_bytes() for p in self.output.iterdir()})

    def test_real_source_contract_is_not_skipped_by_default(self):
        with self.assertRaisesRegex(builder.DatasetError, "Canonical source size mismatch"):
            builder.load_source(self.source)


if __name__ == "__main__":
    unittest.main()
