# EcomCare JDDC-derived intent benchmark v1

Frozen on 2026-11-28. This release contains **10,000 original customer utterances** and **214 intent test cases**, covering **9 domains and 17 domain/action pairs**.

## Exact counts

| Domain | Subintents | Cases | Breakdown |
| --- | ---: | ---: | --- |
| ORDER / 订单 | 3 | 54 | QUERY: 18, MODIFY: 18, CANCEL: 18 |
| AFTER_SALES / 售后 | 2 | 44 | APPLY: 22, CONSULT: 22 |
| POLICY / 政策 | 1 | 20 | CONSULT: 20 |
| LOGISTICS / 物流 | 1 | 24 | QUERY: 24 |
| ACCOUNT / 账户 | 2 | 14 | QUERY: 8, MODIFY: 6 |
| PAYMENT / 支付 | 1 | 20 | QUERY: 20 |
| PRODUCT / 商品 | 2 | 20 | QUERY: 14, COMPARE: 6 |
| CART / 购物车 | 3 | 10 | QUERY: 4, ADD: 3, REMOVE: 3 |
| COMPLAINT / 投诉 | 2 | 8 | APPLY: 5, QUERY: 3 |
| **Total** | **17** | **214** | **9 domains** |

The 214 cases use **214 different source sessions**. They comprise **198 verbatim source queries and 16 explicitly marked scenario extensions**. The latter retain their original source query and explain every adaptation. Labels follow the EcomCare taxonomy and were created with AI-assisted semantic annotation, separate-agent review and primary-agent adjudication; they are not official JDDC labels or human annotations.

## Source and sampling

- Source: [SimonJYang/JDDC-Baseline-Seq2Seq](https://github.com/SimonJYang/JDDC-Baseline-Seq2Seq/tree/cbc12bdadd91277b09f0455b9f5c57e5b8c13462), `data/chat.txt`.
- Commit: `cbc12bdadd91277b09f0455b9f5c57e5b8c13462`; Git blob SHA-1: `41d410b815d92c25cf511783912cfbd6f9a86411`.
- File bytes: 20,851,182; SHA-256: `da864d869818b55642cad0bf6c5ffd1a45333148e922cd1bb16b24a40f3bc68c`.
- Actual parsed source: 212,807 dialogue rows, 10,945 sessions, 98,143 customer utterances, and 114,664 agent utterances; the header is excluded.
- The 10,000-unit sample counts customer utterances, not sessions. Normalization uses Unicode NFKC, case folding and whitespace removal for deduplication; stored source text remains verbatim.
- Coverage-enriched selection includes all 214 source anchors and fills the remaining 9,786 positions with fixed-seed sampling (`20261127`). This is a coverage challenge set, not a production-distribution estimate.
- Sample partitions: **419 held-out utterances + 9,581 development utterances = 10,000**. All rows from a test session stay outside the development partition. The 214 labelled cases are anchored in the raw sample, not an extra 214 raw utterances.

## Files and validation

`raw_sample.jsonl` contains the 10,000 original utterances. `intent_test.jsonl` contains the 214 labelled test cases; each includes source line, session ID, source hash, expected intent, annotation rationale and transformation type. `TEST_CASES.md` is the readable case catalogue. `manifest.json`, `audit.json` and `review_all_final.json` record provenance, exact counts, split checks and semantic review.

All 214 cases in this version have one intent label each. The benchmark checks intent/action recognition; it does not assign full slot or clarification gold labels. Freeze this version before evaluating a classifier. The release records dataset validation, not classification accuracy.

Exact normalized-query, source-ID and session-ID overlap checks passed against **955 existing prompt records**. These checks do not certify semantic paraphrase isolation or absence from a foundation model's pretraining data. Test cases must not be added to prompts, training data or the RAG knowledge index.

## Reproduce from the project

```bash
python scripts/build_jddc_benchmark.py audit --source ../JDDC-Intent-v1/source/chat.txt --output data/ecomcare/jddc_v1 --prompt-examples data/prompt_examples
python scripts/evaluate_ecomcare.py intent --dataset data/ecomcare/jddc_v1/intent_test.jsonl --engine validate --expected-count 214 --require-coverage --output data/ecomcare/reports/jddc-v1-validation.json
```

For an accuracy run, use the same dataset path with `--engine live` and a separately named output report. Scores must come from that run's individual predictions.

The upstream repository does not declare a license at the pinned commit. Its source attribution is retained; this package does not assign a new license to the upstream corpus.
