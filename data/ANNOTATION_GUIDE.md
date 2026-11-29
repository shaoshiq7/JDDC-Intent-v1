# EcomCare JDDC intent annotation guide

Version: 1.0. Annotation date: 2026-11-27.

This is the annotation contract for a project-specific intent challenge set derived from the pinned JDDC dialogue file. It defines **9 primary intent domains and 17 domain/action pairs**. These are EcomCare labels, not official JDDC intent annotations.

## Counting units

| Quantity | Unit and rule |
| --- | --- |
| 10,000 raw samples | Exactly 10,000 nonempty, normalized-query-deduplicated **customer utterances** copied from the source file. A customer utterance is one original TSV row whose role field is `0`. Agent replies and the source header do not count. |
| 214 test cases | Exactly 214 query-plus-optional-history records, anchored to 214 different source customer rows in **214 different sessions**. One case counts once, even when it contains multiple intents. |
| 9 intent domains | The nine distinct `primary` values in the taxonomy below. |
| 17 subintents | The seventeen distinct `(primary, action)` pairs below; action strings alone are not unique subintent names. |

The upstream README's “10,000” refers to sessions. That is different from the project's fixed 10,000-utterance sample. The corpus must be parsed and counted; the README's session count must not be substituted for an utterance count.

The raw pool is coverage-enriched: preserve all 214 selected source anchors, then fill the remaining positions using the documented fixed seed and deduplication rules. This is a directed coverage challenge set, not an estimate of the natural production distribution. Do not describe the final 214 cases as a simple random sample.

## Taxonomy and decision boundaries

The machine-readable contract is `BUSINESS_TAXONOMY` in the EcomCare intent module. The table has exactly 17 rows. Example snippets below are **illustrations of label boundaries**, not claims of verbatim JDDC text and not prompt examples to load into the classifier.

| Domain | Action | Positive definition | Boundary |
| --- | --- | --- | --- |
| ORDER | QUERY | Ask for the existence, status, contents, amount, or other information of a specific order. | Shipment progress, dispatch time, or arrival belongs to `LOGISTICS/QUERY`. |
| ORDER | MODIFY | Request or ask about changing an existing order's address, recipient, contact phone, delivery time, or other order field. | Changing a profile's default address or bound phone without changing an order belongs to `ACCOUNT/MODIFY`. |
| ORDER | CANCEL | Request or ask about cancelling an unfulfilled order, including an order that should no longer be delivered. | Return, exchange, or repair of a received item belongs to after-sales. Cancellation is not cart removal. |
| AFTER_SALES | APPLY | Initiate a concrete return, exchange, repair, or other after-sales service request. | A request for procedure, eligibility, service progress, or fault advice alone belongs to `AFTER_SALES/CONSULT`. |
| AFTER_SALES | CONSULT | Ask how to obtain after-sales service, ask about an existing service request's progress, or seek advice about a purchased item's fault. | A general platform policy belongs to `POLICY/CONSULT`; refund money arrival belongs to `PAYMENT/QUERY`. |
| POLICY | CONSULT | Ask about general platform or merchant rules, including promotion rules, price protection, invoice rules, and general return or warranty policy. | An individual after-sales process or service request belongs to `AFTER_SALES/CONSULT`. Individual payment or refund funds belong to `PAYMENT/QUERY`. |
| LOGISTICS | QUERY | Ask about dispatch, shipment tracking, delivery, arrival, courier contact, missing parcels, or shipping delay. | A non-shipping order status belongs to `ORDER/QUERY`; changing an order's delivery details belongs to `ORDER/MODIFY`. |
| ACCOUNT | QUERY | Ask about account login/access problems, membership, points, balance, or personal account information without requesting a change. | Payment execution or payment failure belongs to `PAYMENT/QUERY`. Product information is not account information. |
| ACCOUNT | MODIFY | Request or ask about changing account credentials, bound phone, profile information, or account-level default details. | Changing a phone or address for one existing order belongs to `ORDER/MODIFY`. |
| PAYMENT | QUERY | Ask about payment methods, inability to pay, payment status, charges, or the timing/location/amount of refunded funds. | Requesting cancellation or a return is separately labelled only when it is also an active request. |
| PRODUCT | QUERY | Ask about product attributes, specification, compatibility, availability, stock, or suitability. | Diagnosing a purchased item's fault for service belongs to `AFTER_SALES/CONSULT`. |
| PRODUCT | COMPARE | Ask for an explicit comparison or choice between two or more products or product options. | Merely mentioning two products does not establish a comparison. “Is this the same replacement as my original?” is not automatically product selection. |
| CART | QUERY | Ask to view cart contents or ask about cart state, displayed prices, availability, or a cart-specific fault. | A placed order is no longer a cart operation. |
| CART | ADD | Request or ask about placing a product into the shopping cart. | Buying a product or adding an item to an already placed order does not automatically mean cart addition. |
| CART | REMOVE | Request or ask about removing a product from the shopping cart. | Cancelling an existing order belongs to `ORDER/CANCEL`. Removing a default address belongs to `ACCOUNT/MODIFY`. |
| COMPLAINT | APPLY | Make an explicit complaint or request formal escalation, complaint submission, or complaint-channel assistance. | Frustration, insults, a negative evaluation, or a request to hurry alone is not sufficient. |
| COMPLAINT | QUERY | Ask for the progress, result, handler, or resolution of an already raised complaint. | A new explicit complaint belongs to `COMPLAINT/APPLY`; an ordinary service request's progress is not complaint progress. |

Domain totals by taxonomy are: ORDER 3; AFTER_SALES 2; POLICY 1; LOGISTICS 1; ACCOUNT 2; PAYMENT 1; PRODUCT 2; CART 3; COMPLAINT 2. Their sum is 17. `OTHER` is a conversational fallback and is not a tenth business domain. Legacy `PROMOTION` is mapped to policy and is not an eighteenth pair.

## Semantic annotation procedure

1. Read the exact customer utterance and enough preceding turns from the **same session** to understand it. Later replies may help source exploration, but must not be included in test input or used to assume facts unavailable at the query time.
2. Identify the user's active request at this turn. Do not label requests that are negated, abandoned, already completed, quoted only as background, or mentioned by the agent alone.
3. Assign the complete set of supported domain/action pairs. Use one pair for a single request. Use multiple pairs only for separately actionable requests or separately answerable questions that remain active.
4. Record a short rationale tied to the source wording and, where relevant, the supplied history. If an ambiguity changes the gold label, include genuine earlier context or reject the candidate.
5. Keep the source line, session, and original text attached. Record any transformation explicitly. Do not call the EcomCare classifier to determine the gold labels or select cases by whether that classifier passes.
6. Have a separate agent review source fidelity, label boundaries, context, and transformations. The primary agent resolves disagreements and records the resolution before freezing the dataset.

The annotation method is **AI-assisted semantic annotation with independent agent review and primary-agent adjudication**. It must not be described as human annotation, expert human adjudication, or official JDDC labels. Set `annotation_status: adjudicated` only after those review and resolution steps actually occur; the field describes this project's annotation workflow, not a human-review claim.

## Multiple intents and context

`expected_intents` is an unordered set represented as an array of unique `{primary, action}` objects. Exact-set evaluation must require all intended labels and reject extra labels. A case with two labels still counts as one of 214 cases. Counts summed across label occurrences may exceed 214; any count table must identify whether it counts cases by a designated main label or all label occurrences.

For example, a user who asks where a package is and explicitly asks to file a complaint has two active requests: `LOGISTICS/QUERY` and `COMPLAINT/APPLY`. A user who only says delivery is slow has a logistics request when the wording supports it; dissatisfaction alone does not add a complaint label. “Do not cancel it; tell me when it will arrive” does not add `ORDER/CANCEL`.

A standalone case must be understandable from `query` alone. A contextual case may include `history: [{role, content, source_line}]`, using only real earlier turns from its source session. Roles are `user` and `assistant`. Preserve chronological order; record source line numbers. Do not insert invented history, later agent responses, gold labels, or explanations of the intended answer into the model input.

Optional `previous_turns` must be real earlier customer utterances in that session. Avoid supplying two different or contradictory representations of prior context. Coreference such as “this one,” “change it,” or “has it finished?” requires enough real history to resolve the referent. Reject a candidate when its meaning remains uncertain after the available preceding history.

An explicit request to change an order is still `ORDER/MODIFY` when a required address value is missing. Missing slots do not change the business intent. Clarification expectations, if annotated, must distinguish an operationally required slot from a value intentionally removed by source anonymization.

## Verbatim, adaptation, and slots

For `transformation: verbatim`, `query` must exactly match the source text field, including its spelling, punctuation, masking, and whitespace. Do not silently normalize it; normalization is used only for deduplication and overlap checks.

For `transformation: adapted`, preserve exact `source_query` and add a specific `adaptation_reason`. The final query must retain a defensible connection to the source scenario. Examples include resolving a referent from genuine source context or making an observed cart operation explicit. A new semantic request added merely to fill a taxonomy quota is a **scenario extension**, and must be labelled as such in the transformation explanation and reporting. An adapted case must not be counted or described as a verbatim original utterance. Prefer authentic source examples when they cover the required pair.

The 10,000 raw records always contain source utterances, even when some associated test queries are adapted. Count and report verbatim versus adapted test cases separately. Each source anchor can contribute only one final case, and each session can contribute only one case.

Keep upstream anonymization markers such as `[数字x]`, `[电话x]`, `[地址x]`, `[姓名x]`, and `[ORDERID_…]`. They are corpus placeholders, not genuine recoverable business values. Do not invent an order number, phone number, address, payment amount, or product identifier to complete a slot. Only annotate an `expected_slots` value when it is explicitly present, operationally meaningful, and covered by the declared slot policy. An empty slot object does not assert that an utterance contains no entities; it means that this case has no slot-value gold target.

## Isolation and freezing

All 214 source sessions are held out. No utterance from those sessions may enter the project's development, prompt-example, fine-tuning, or knowledge-index input. Within the 10,000-row sample, place the selected source anchors and other sampled utterances from their sessions in the held-out source pool. Put the remaining sessions in the development pool; those two pools must partition the sample exactly.

Check normalized final queries and source queries against existing prompt examples. Also check source IDs and session IDs wherever provenance is available. Exact checks do not prove absence of semantic paraphrases; review obvious semantic duplicates separately. General business tasks can legitimately resemble prompt examples, but a copied or lightly paraphrased example is not an independent case.

“Independent” here means held out from this project's prompt/development data and not used to tune this classifier. The corpus is public, so this process cannot establish that a foundation model never encountered it during pretraining. This challenge set is not a new official JDDC split.

Freeze the annotations and data fingerprints before evaluating the classifier. Do not modify the classifier using this test set and then report its performance on the same set as an untouched holdout. A changed benchmark or annotation policy requires a new version and documented rationale.

## Release review checklist

- Confirm the pinned source's byte count, Git blob SHA-1, SHA-256, header handling, role mapping, and original 1-based line numbering.
- Confirm exactly 10,000 unique raw customer utterances, 214 test cases, 214 test sessions, 9 domains, and all 17 distinct pairs.
- Confirm every test anchor occurs in the raw sample and matches the original source line; verify every supplied context turn against an earlier source row.
- Confirm no duplicate case IDs, normalized final queries, normalized anchor queries, source anchors, or test sessions.
- Confirm all expected-intent sets follow the semantic boundaries above; reject inferred cart, comparison, complaint, or account labels that the actual wording does not support.
- Report main-label case counts separately from multilabel occurrence counts; their denominators differ.
- Count all verbatim, adapted, single-intent, multi-intent, and contextual cases explicitly. Do not imply every case exercises every feature.
- Verify sample-pool partitioning, session isolation, and prompt overlap checks. Keep evaluation material out of RAG ingestion.
- Preserve review outcomes, disagreement resolutions, source fingerprints, artifact hashes, sampling seed, and build/audit commands.
- Report classification scores only from a subsequent actual run with a named dataset version, engine, configuration, and per-case results. Dataset integrity checks are not classifier accuracy.
