"""Agnes AI client: proposes rewrites, repairs them from gate feedback, and
writes the plain-English summary of a finished run.

API (agnes-ai.com/en/docs/agnes-30-flash, checked 2026-12-07):
  POST {base}/chat/completions, Authorization: Bearer <key>, model agnes-3.0-flash,
  OpenAI-compatible response with usage.prompt_tokens / usage.completion_tokens.

The key is read on the server only. It is never sent to the browser and never
enters the sandbox process.
"""
import re
import textwrap
import time

import httpx

from . import config
from .ops import STRATEGIES


class AgnesError(Exception):
    pass


SYSTEM = """You are a senior numerical-computing engineer. You rewrite slow Python/NumPy
reference functions into fast ones that give the same numbers.

Hard rules (an automatic verifier enforces all of them):
- Define a top-level function `op` with exactly the same parameters as the original.
- Only import numpy, math, scipy.special, scipy.spatial.distance, scipy.linalg, scipy.integrate, scipy.signal or scipy.fft.
- No classes, decorators, globals, caching, file access, or attribute assignment.
- Do not modify the input arrays.
- Match the original to 1e-5 relative error on EVERY input, including: all zeros,
  constant rows, very large and very small values, a huge common offset (1e7),
  rows of NaN or +inf (NaN/inf must appear in exactly the same places),
  a single row, a single column, non-contiguous and Fortran-ordered arrays.
- Input shapes vary. Some test shapes are hidden from you; never special-case a shape.
Reply with ONE short sentence on your approach, then the complete code in one ```python block.
Keep the code compact: at most a few short comments."""


def _prompt(reference, signature, summary, strategy, feedback, profile_hint, previous_code):
    lines = [f"Operator: {summary}", f"Signature: {signature}", "",
             "Original (slow but correct):", "```python", reference.rstrip(), "```", ""]
    if profile_hint:
        lines += [f"Profiler: {profile_hint}", ""]
    lines += [f"Strategy to use: {STRATEGIES.get(strategy, strategy)}."]
    if feedback:
        lines += ["", "Your previous attempt FAILED the verifier:", "```python", (previous_code or "").rstrip(), "```",
                  "Failing checks:", feedback, "",
                  "Fix exactly these failures while keeping the speed. Do not break the checks that passed."]
    return "\n".join(lines)


def extract_code(text):
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text or "", flags=re.S)
    if blocks:
        # replies sometimes carry a helper fragment too: prefer the block that defines op
        with_op = [b for b in blocks if re.search(r"^\s*def op\(", b, flags=re.M)]
        return textwrap.dedent(max(with_op or blocks, key=len)).strip("\n") + "\n"
    if "def op" in (text or ""):
        return text.strip() + "\n"
    return ""


def _approach(text):
    head = (text or "").split("```")[0].strip()
    head = re.sub(r"\s+", " ", head)
    return head[:280]


def chat(messages, temperature=0.2, max_tokens=None, on_retry=None):
    """One chat completion with bounded retries. Returns (text, usage, info)."""
    if not config.api_key():
        raise AgnesError("no AGNES_API_KEY configured")
    payload = {"model": config.AGNES_MODEL, "messages": messages,
               "temperature": temperature, "max_tokens": max_tokens or config.MAX_TOKENS}
    headers = {"Authorization": f"Bearer {config.api_key()}", "Content-Type": "application/json"}
    retries, last = 0, None
    t0 = time.perf_counter()
    for attempt in range(4):
        try:
            # trust_env=False: a stray system proxy must not silently break the live path
            with httpx.Client(timeout=90, trust_env=False) as client:
                r = client.post(f"{config.AGNES_BASE_URL}/chat/completions", json=payload, headers=headers)
            if r.status_code in (401, 403):
                raise AgnesError(f"Agnes rejected the API key (HTTP {r.status_code})")
            if r.status_code == 429 or r.status_code >= 500:
                last = f"HTTP {r.status_code}"
                raise httpx.HTTPStatusError(last, request=r.request, response=r)
            r.raise_for_status()
            data = r.json()
            text = data["choices"][0]["message"].get("content") or ""
            usage = data.get("usage") or {}
            info = {"retries": retries, "latency_ms": round((time.perf_counter() - t0) * 1000),
                    "tokens_in": int(usage.get("prompt_tokens") or 0),
                    "tokens_out": int(usage.get("completion_tokens") or 0)}
            return text, usage, info
        except AgnesError:
            raise
        except (httpx.HTTPError, KeyError, ValueError) as e:
            last = str(e) or type(e).__name__
            if attempt == 3:
                break
            retries += 1
            if on_retry:
                on_retry(attempt + 1, last)
            time.sleep(1.5 * (2 ** attempt))
    raise AgnesError(f"Agnes unavailable after {retries} retries ({last})")


def propose(reference, signature, summary, strategy, temperature=0.2, feedback=None,
            profile_hint=None, previous_code=None, on_retry=None):
    msgs = [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": _prompt(reference, signature, summary, strategy,
                                                feedback, profile_hint, previous_code)}]
    text, _, info = chat(msgs, temperature=temperature, on_retry=on_retry)
    code = extract_code(text)
    if not code:
        raise AgnesError("Agnes replied without a code block")
    return {"code": code, "approach": _approach(text), **info}


def summarise(run_facts):
    """Two or three plain sentences for a non-expert, grounded only in measured facts."""
    msgs = [{"role": "system", "content": "You explain verified benchmark results to a busy engineering manager. "
             "Use only the facts given. No hype, no numbers that are not in the facts. 3 sentences maximum."},
            {"role": "user", "content": run_facts}]
    text, _, info = chat(msgs, temperature=0.2, max_tokens=300)
    return {"text": text.strip(), **info}


def cost_usd(tokens_in, tokens_out):
    return round(tokens_in / 1e6 * config.PRICE_IN + tokens_out / 1e6 * config.PRICE_OUT, 6)
