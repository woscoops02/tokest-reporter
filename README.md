# tokest-reporter

`tokest-reporter` walks a directory tree, estimates how many tokens each text
file would cost a model, and prints per-file totals plus a per-extension
summary. Estimates come from a pluggable heuristic, so the numbers stay
explainable even when no tokenizer is installed.

```console
$ python src/tokest.py docs/ --model heuristic-v1 --top 3
model: heuristic-v1
files: 12
total tokens: 8642
    2310  docs/ingest.md
    1904  docs/nginx-log-notes.md
    1622  docs/schema.md
    2806  .md
```

## How it works

Every file is read as UTF-8 with replacement for undecodable bytes. Files
larger than 2 MiB and files containing a NUL byte are skipped, so binaries and
vendored blobs never pollute the report. Estimates are sorted by token count
before the `--top` slice is applied.

The `heuristic-v1` model blends three cheap signals:

- characters divided by four, the classic English ratio
- word count with a penalty for tokens longer than eight characters
- syllable count, which tracks subword splits a little better

CJK characters are added one for one after the blend.

## Options

| Flag | Default | Purpose |
| --- | --- | --- |
| `paths` | required | Files or directories to scan |
| `--model` | `heuristic-v1` | One of `chars`, `words`, `syllables`, `heuristic-v1` |
| `--top` | `0` | Show only the N largest files |
| `--json` | off | Emit a machine-readable report |
| `--db` | none | Store the run and per-file totals in SQLite |

## Output format

The JSON report keeps the model name, the total, and one record per file with
characters, words, tokens, and the heuristic that produced the number. The
SQLite store writes one `runs` row per invocation and one `file_totals` row per
file, which makes it easy to compare two models over time.

## Project layout

- `src/tokest.py` — argument parsing, tree walking, report rendering, storage
- `src/heuristics.py` — estimator functions and the dataclass registry
- `tests/` — unittest coverage for heuristics, reports, and the CLI

## Development and tests

```console
$ python -m unittest discover -s tests -v
$ python -m py_compile src/tokest.py src/heuristics.py
```

The code targets Python 3.10 and uses only the standard library.

## Limitations

Heuristics are approximations, not tokenizer output; treat them as budgets.
Skipped files are not listed in the report, so totals cover text files only.
