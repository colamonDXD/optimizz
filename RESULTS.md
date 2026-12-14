# Live suite result

- **Suite:** `315faef103`, run on 2026-12-07 with live Agnes (`agnes-3.0-flash`).
- **Machine:** a Windows 11 laptop, CPU only, with BLAS pinned to one thread.
- **Baseline:** each operator's correct pure-Python original, timed in the same sandbox process.

| Measure | Result |
|---|---|
| Operators with a rewrite that passed every check | **13 / 13** |
| fast₁ (correct and faster) | **100%** |
| fast₂ (correct, at least 2×) | **100%** |
| Correct, at least 10× | **100%** |
| Median speedup | **63×** |
| Fair control runs (0.9–1.1) | **13 / 13** |
| Agnes passed on its first attempt | 12 / 13 |
| Agnes rewrites rejected by the gate | 9 of 39 |
| Total Agnes cost at list price | **$0.0038**, 44,977 tokens |

| Operator | Original | Winner | Speedup | Control | Attempts passed | What the gate rejected |
|---|---:|---:|---:|---:|---:|---|
| Softmax | 37.6 ms | 0.88 ms | 42.9× | 0.962 | 3/3 | none |
| Log-softmax | 30.9 ms | 1.41 ms | 22.0× | 0.995 | 1/3 | wrong values on every shape; one reply with only a code fragment |
| Layer norm | 59.3 ms | 0.61 ms | 97.5× | 0.991 | 2/3 | wrong values on every shape |
| RMS norm | 46.3 ms | 0.10 ms | 455× | 0.988 | 3/3 | none |
| GELU | 30.0 ms | 1.91 ms | 15.8× | 0.981 | 3/3 | none |
| Cross-entropy | 41.6 ms | 1.40 ms | 29.7× | 1.038 | 3/3 | none |
| Attention | 65.7 ms | 0.09 ms | 707× | 0.975 | 2/3 | wrong output shape (an extra batch axis) |
| N-body gravity | 79.3 ms | 1.23 ms | 64.6× | 0.950 | 2/3 | wrong values on every shape |
| Electrostatic energy | 51.0 ms | 2.78 ms | 18.4× | 1.018 | 3/3 | none |
| Pairwise distances | 323 ms | 5.12 ms | 63.1× | 0.990 | 1/3 | **NaN row and inf row** (attempt 1, then repaired); inf row and large offset (attempt 3) |
| Heat diffusion | 217 ms | 1.22 ms | 177× | 0.969 | 3/3 | none |
| FIR filter | 248 ms | 1.39 ms | 179× | 0.983 | 2/3 | wrong values on every shape |
| Running integral | 76.3 ms | 2.06 ms | 37.0× | 1.005 | 2/3 | a SciPy import outside the allow-list (since allowed, see below) |

## What this run changed in OpTune

- **Code extraction.** One Agnes reply put a helper fragment in a second code block, and OpTune graded the fragment. The extractor now prefers the block that defines `op`.
- **Allow-list.** Agnes reached for `scipy.integrate.cumulative_trapezoid` when asked for a library kernel. That is legitimate, so `scipy.integrate`, `scipy.signal` and `scipy.fft` are now allowed, and the sandbox runs them; there is a test for this.

## Reading these numbers honestly

- These speedups are against deliberately slow pure-Python originals. They show that the rewrite is correct and how much faster it is, not that it is competitive with hand-tuned C.
- Timing varies by machine. The control column shows the timing was fair on this run; a busy machine will move the numbers.
