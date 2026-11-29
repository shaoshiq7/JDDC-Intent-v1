# EcomCare JDDC-derived intent benchmark v1

10,000 raw customer utterances; 214 cases; 9 intent domains; 17 subintents.

Read [data/README.md](data/README.md) for counts and methodology, [data/COUNTS.md](data/COUNTS.md) for the count table, and [data/TEST_CASES.md](data/TEST_CASES.md) for all 214 queries and labels. There are 198 original queries and 16 marked scenario extensions.

This bundle includes the exact upstream source, the original prompt-example snapshot, reviewed annotations, the project taxonomy, and the standard-library-only builder/auditor. From the extracted bundle directory run:

```bash
python tools/build_jddc_benchmark.py audit --source source/chat.txt --output data --taxonomy taxonomy.py --prompt-examples prompt_examples
python tools/build_jddc_benchmark.py build --source source/chat.txt --annotations annotations.jsonl --output rebuilt --taxonomy taxonomy.py --prompt-examples prompt_examples
python -m unittest discover -s tools -p test_builder.py -v
```

The audit validates source bytes, all exported rows, exact counts, taxonomy coverage, source-session isolation, prompt overlap, history provenance, file hashes and a replay of the fixed-seed sample. `build` writes to a new empty directory. Neither command calls a classifier.
