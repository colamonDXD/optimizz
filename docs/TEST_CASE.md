# Deliverable 02: Test case, evaluation method and results

All numbers on this page come from **live `agnes-3.0-flash` runs** on 30 Nov 2026 (raw data: [`benchmarks/results.csv`](../benchmarks/results.csv)). No mock or dev-backend numbers appear here.

## 1. Test inputs

Five student-style operators, each written as a slow Python loop over rows (`optune/operators.py`). Inputs are float32 standard-normal arrays with fixed seeds.

| Operator | Original (slow) code | Visible shapes (shown to Agnes) | Hidden shapes (never shown) | Tolerance (rtol / atol) | Library baseline |
|---|---|---|---|---|---|
| `softmax` | per-row max, exp, normalise | 64x128, 128x256 | 37x211, 1x1000, 500x7 | 1e-5 / 1e-6 | `scipy.special.softmax` |
| `log_softmax` | per-row log-sum-exp | 64x128, 128x256 | 33x97, 1x800, 300x5 | 1e-5 / 1e-6 | `scipy.special.log_softmax` |
| `layer_norm` | per-row mean/var normalise | 64x128, 128x256 | 41x129, 1x512, 400x9 | 1e-4 / 1e-5 | none |
| `rms_norm` | per-row RMS normalise | 64x128, 128x256 | 29x191, 1x600, 350x11 | 1e-4 / 1e-5 | none |
| `gelu` | per-element `math.erf` loop | 32x64, 64x128 | 17x83, 1x300, 200x3 | 1e-5 / 1e-6 | `scipy.special.erf` formula |

**Red Team inputs.** For each candidate, Agnes picks up to 6 attack kinds from a fixed safe list. Code builds the arrays, so Agnes never supplies raw data: `zeros`, `constant`, `huge` (x1e4), `tiny` (x1e-30), `negative_large`, `nan_row`, `inf_row`, `single_row`, `single_col`, `wide` (4x4096), `tall` (4096x4). If the Red Team reply is empty or unparseable, a fixed fallback set runs instead and is logged, so a gate can never pass with zero attacks.
Attack kinds Agnes actually chose in this benchmark: `single_row` x16, `nan_row` x16, `huge` x13, `inf_row` x12, `wide` x12, `constant` x11, `negative_large` x8, `tall` x5, `zeros` x4, `tiny` x2, `single_col` x2.

## 2. Evaluation method

| Check | How | Pass rule |
|---|---|---|
| Correctness gate | Original and candidate run in separate sandbox processes on every visible, hidden and attack input. Outputs are compared with `np.allclose(..., equal_nan=True)` | Every input within tolerance. Same shape. No exception. Inputs where the original itself fails are skipped |
| Timing | Largest visible shape. 3 warm-up calls, then the **median of 15** timed calls, each in a fresh process, single-threaded BLAS | speedup = original median / candidate median |
| Control run | The original is timed a second time as if it were the candidate | ratio within 1.0 ± 0.10, otherwise flagged "noisy" |
| Beyond noise | | speedup > 1 + max(5%, control deviation) |
| Memory | `tracemalloc` peak of one call, candidate / original | ≤ 1.1x is "ok". Higher is shown, not hidden |
| Retries | At most `OPTUNE_MAX_ATTEMPTS` = 3 propose → red team → gate attempts. Failures are fed back to Agnes | |

**Baselines (same inputs, same machine, same process setup):** (1) the original code, (2) **single-shot Agnes**: one propose call with no feedback and no red team, judged by the same gate (its speed counts only if it passes), (3) a SciPy library function where one exists.

## 3. Results (live Agnes, 3 repeats per operator)

| Operator | Correct (runs passing gate) | Speedup vs original (median) | Single-shot Agnes | SciPy | Control run fair (0.9-1.1) | Peak memory (median) |
|---|---|---|---|---|---|---|
| `softmax` | 3/3 | **5.97x** | 6.44x (gate 3/3) | 6.47x | 2/3 (ratios 0.99, 0.94, 1.89) | 1.61x |
| `log_softmax` | 3/3 | **9.04x** | 6.09x (gate 3/3) | 5.62x | 3/3 (ratios 0.96, 1.0, 1.07) | 2.11x |
| `layer_norm` | 3/3 | **30.20x** | 24.69x (gate 3/3) | none | 2/3 (ratios 1.3, 1.04, 0.96) | 1.62x |
| `rms_norm` | 3/3 | **34.58x** | 40.44x (gate 3/3) | none | 0/3 (ratios 1.21, 1.42, 1.7) | 1.62x |
| `gelu` | 3/3 | **2.34x** | 29.59x (gate 2/3) | 51.01x | 3/3 (ratios 0.99, 0.96, 0.98) | 1.99x |

15 live runs (5 operators x 3 repeats): **15/15 passed the full gate**. 57 Agnes API calls, 8 retries, 0 unrecovered API failures, 15,168 input / 12,754 output tokens, est. cost $0.0027.

**Read these numbers honestly:**
- **Correctness: 15/15 live runs passed every visible, hidden-shape and Red Team check.**
- **Timing noise is real and is flagged, not hidden.** 5 of 15 runs had a control ratio outside 0.9-1.1 (all 3 `rms_norm` runs, plus 1 each for `softmax` and `layer_norm`). The UI marks those *"noisy, do not trust"*. `log_softmax` and `gelu` had fair timing in all 3 runs.
- **Known weakness, found by this benchmark:** OpTune accepts the *first* rewrite that passes the gate, not the fastest. On `gelu`, two of three accepted rewrites still looped in Python (1.44x and 2.34x), while single-shot Agnes reached 58x in one run by calling SciPy's `erf` (median of its 2 passing runs: 29.6x). Next step: keep iterating while a faster correct candidate is likely.
- **Memory:** most rewrites use 1.6-2.1x the original's peak memory (one `gelu` run used 9.9x). The UI shows this in red next to the speedup. It does not block approval.
- **Reliability:** 8 HTTP 429 rate-limit retries, all recovered, with **0 unrecovered API failures**. In 3 runs (4 attempts), Agnes's Red Team reply could not be parsed, so the fixed fallback attack set ran (logged in the run).

Medians across repeats. Speedup varies between repeats because laptop timing is noisy. The control-run column shows how fair each timing was.

<details><summary>Every run (raw)</summary>

| Operator | Run | Status | Attempts | Visible | Hidden | Red Team | Speedup | Single-shot | SciPy | Control | Memory | Calls | Retries | Tokens in/out | Cost $ | Wall s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| softmax | 1 | awaiting_review | 1 | 2/2 | 3/3 | 6/6 | 3.41 | 6.44 | 5.89 | 0.99 | 1.61 | 3 | 0 | 780/521 | 0.00012 | 17.04 |
| softmax | 2 | awaiting_review | 1 | 2/2 | 3/3 | 6/6 | 5.97 | 5.54 | 6.47 | 0.94 | 1.61 | 3 | 0 | 847/602 | 0.00013 | 25.94 |
| softmax | 3 | awaiting_review | 1 | 2/2 | 3/3 | 6/6 | 13.06 | 12.72 | 8.91 | 1.89 | 1.61 | 3 | 0 | 784/503 | 0.00011 | 16.96 |
| log_softmax | 1 | awaiting_review | 1 | 2/2 | 3/3 | 6/6 | 9.04 | 5.0 | 3.51 | 0.96 | 2.11 | 3 | 0 | 854/1769 | 0.00031 | 33.75 |
| log_softmax | 2 | awaiting_review | 1 | 2/2 | 3/3 | 5/5 | 7.85 | 7.52 | 6.42 | 1.0 | 1.98 | 3 | 0 | 811/632 | 0.00014 | 17.11 |
| log_softmax | 3 | awaiting_review | 1 | 2/2 | 3/3 | 6/6 | 9.67 | 6.09 | 5.62 | 1.07 | 2.11 | 3 | 0 | 872/464 | 0.00011 | 14.69 |
| layer_norm | 1 | awaiting_review | 1 | 2/2 | 3/3 | 6/6 | 32.2 | 24.69 | - | 1.3 | 1.62 | 3 | 0 | 852/535 | 0.00012 | 12.5 |
| layer_norm | 2 | awaiting_review | 1 | 2/2 | 3/3 | 6/6 | 30.2 | 24.77 | - | 1.04 | 1.62 | 7 | 4 | 844/447 | 0.00011 | 52.2 |
| layer_norm | 3 | awaiting_review | 1 | 2/2 | 3/3 | 6/6 | 26.95 | 19.34 | - | 0.96 | 1.62 | 3 | 0 | 864/503 | 0.00012 | 13.95 |
| rms_norm | 1 | awaiting_review | 1 | 2/2 | 3/3 | 6/6 | 34.58 | 34.96 | - | 1.21 | 1.62 | 3 | 0 | 777/400 | 0.0001 | 23.28 |
| rms_norm | 2 | awaiting_review | 1 | 2/2 | 3/3 | 6/6 | 34.38 | 40.44 | - | 1.42 | 1.13 | 6 | 3 | 808/475 | 0.00011 | 23.03 |
| rms_norm | 3 | awaiting_review | 1 | 2/2 | 3/3 | 6/6 | 49.35 | 50.58 | - | 1.7 | 1.62 | 3 | 0 | 1328/968 | 0.00021 | 24.66 |
| gelu | 1 | awaiting_review | 2 | 2/2 | 3/3 | 6/6 | 57.58 | 0.97 | 33.7 | 0.99 | 1.99 | 5 | 0 | 1880/2554 | 0.00048 | 35.16 |
| gelu | 2 | awaiting_review | 1 | 2/2 | 3/3 | 6/6 | 2.34 | - | 54.16 | 0.96 | 9.92 | 3 | 0 | 924/1215 | 0.00023 | 20.12 |
| gelu | 3 | awaiting_review | 2 | 2/2 | 3/3 | 6/6 | 1.44 | 58.22 | 51.01 | 0.98 | 1.0 | 6 | 1 | 1943/1166 | 0.00027 | 27.67 |

</details>

## 4. Failures and retries (every one, with the reason)

| Run | Stage | What happened |
|---|---|---|
| log_softmax #1 | API | Red Team returned no usable attacks; ran the fixed fallback attack set instead |
| log_softmax #1 | attempt 1 red team | reply unusable, fallback attack set used |
| layer_norm #2 | API | HTTP 429: retry 1/4 in 1.2s |
| layer_norm #2 | API | HTTP 429: retry 2/4 in 2.2s |
| layer_norm #2 | API | HTTP 429: retry 3/4 in 4.0s |
| layer_norm #2 | API | HTTP 429: retry 4/4 in 8.2s |
| rms_norm #2 | API | HTTP 429: retry 1/4 in 1.1s |
| rms_norm #2 | API | HTTP 429: retry 2/4 in 2.1s |
| rms_norm #2 | API | HTTP 429: retry 3/4 in 4.0s |
| rms_norm #3 | API | Red Team returned no usable attacks; ran the fixed fallback attack set instead |
| rms_norm #3 | attempt 1 red team | reply unusable, fallback attack set used |
| gelu #1 | API | Red Team returned no usable attacks; ran the fixed fallback attack set instead |
| gelu #1 | API | Red Team returned no usable attacks; ran the fixed fallback attack set instead |
| gelu #1 | attempt 1 gate | visible_32x64: error: AttributeError: module 'numpy' has no attribute 'special'; visible_64x128: error: AttributeError: module 'numpy' has no attribute 'special'; hidden_17x83: err |
| gelu #1 | attempt 1 red team | reply unusable, fallback attack set used |
| gelu #1 | attempt 2 red team | reply unusable, fallback attack set used |
| gelu #2 | single-shot gate | visible_32x64: max abs error 0.0239; visible_64x128: max abs error 0.0239; hidden_17x83: max abs error 0.0239; hidden_1x300: max abs error 0.0239 |
| gelu #3 | API | HTTP 429: retry 1/4 in 1.2s |
| gelu #3 | attempt 1 gate | visible_32x64: error: AttributeError: module 'numpy' has no attribute 'erf'; visible_64x128: error: AttributeError: module 'numpy' has no attribute 'erf'; hidden_17x83: error: Attr |

## 5. Known failure cases (what the gate catches)

These are covered by offline tests (`tests/test_optune.py`) using a mock that speaks the same HTTP interface, so the real code paths run:

| Case | Caught by | Result |
|---|---|---|
| Rewrite calls a function that does not exist (`np.special.erf`, `np.erf`) | Gate | **seen live** in `gelu` #1 and #3: attempt failed, feedback sent, next attempt passed |
| Single-shot rewrite is numerically wrong (max abs error 0.0239) | Gate | **seen live** in `gelu` #2: the single-shot baseline was rejected and its speed was not counted |
| Rewrite without max-subtraction overflows on `huge` input | Red Team | attempt fails, feedback sent, next attempt repaired |
| Rewrite special-cases the visible shapes | Hidden shapes | fails on 37x211 etc. |
| No attempt passes in 3 tries | Gate | `failed_gate`. Nothing to approve, no number reported |
| HTTP 429 / 503 | Client retries with backoff | recovers, retries counted |
| API down / retries exhausted | Client | `agnes_unavailable`. **No result fabricated** |
| Bad key (401/403) | Client | fails fast, not retried |
| `import os`, `eval`, empty code | Static screen | `invalid_input`. No API call made |
| Reasoning model returns empty text at `max_tokens` | Client | one retry with a larger budget, logged (found while testing on a dev backend, fixed) |
| Model writes non-ASCII characters in code | Sandbox | UTF-8 everywhere (found while testing on a dev backend, fixed) |

## 6. Limitations

- CPU-scale, 2-D float32, single-file NumPy operators. Results may not carry over to GPU kernels or other dtypes.
- 5 operators. Laptop timing noise is real. Repeats + medians + control runs reduce it but do not remove it.
- `memory_ratio` above 1.1x is reported to the reviewer but does not block approval.
- The sandbox is process isolation + time limit + static screen, not a security boundary.
- Cost is an estimate from the `agnes-3.0-flash` list price ($0.05 / $0.15 per 1M input / output tokens).
- The explainer picture (`agnes-image-2.5-flash`) is illustration only and never evidence.

## 7. Machine

AMD Ryzen 7 7445HS (6 cores / 12 threads), 15.3 GB RAM, Windows 11 Home (10.0.26300), Python 3.14.4, NumPy 2.5.5, SciPy 1.18.1. Timing is single-threaded (`OMP_NUM_THREADS=1`), laptop on battery/AC as-is.

## 8. Reproduce

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # set AGNES_API_KEY, OPTUNE_PROVIDER=agnes
OPTUNE_MOCK=1 python -m pytest -q tests               # offline tests
python benchmarks/run_benchmark.py --repeats 3        # live Agnes -> benchmarks/results.csv, runs/*.json
```
