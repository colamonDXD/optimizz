"""Agnes AI client (OpenAI-compatible). Bounded retries with backoff for 429/5xx/timeouts, a clear failure
state, a simple rate limiter, token + cost accounting. The API key is read server-side only."""
import base64
import json
import random
import re
import time

import requests

from . import config

PRICE_IN_PER_M = 0.05   # USD per 1M input tokens (agnes-3.0-flash list price, check live pricing page)
PRICE_OUT_PER_M = 0.15  # USD per 1M output tokens
RETRYABLE = {429, 500, 502, 503, 504, 520}
# Used only when the Red Team reply is empty or unparseable (kinds match gate.ATTACK_KINDS).
FALLBACK_ATTACKS = ["huge", "negative_large", "nan_row", "constant", "single_row", "wide"]
EXTRA_KINDS = {"zeros", "tiny", "inf_row", "single_col", "tall"}


class AgnesError(Exception):
    """kind: auth | rate_limited | unavailable | bad_response"""

    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind
        self.message = message


class RequestsTransport:
    def post(self, url, headers, payload, timeout):
        r = requests.post(url, headers=headers, json=payload, timeout=timeout)
        try:
            body = r.json()
        except ValueError:
            body = {"raw": r.text[:300]}
        return r.status_code, dict(r.headers), body


class AgnesClient:
    def __init__(self, transport=None, api_key=None, base_url=None, model=None, max_retries=4,
                 backoff_base=1.0, rpm=None, sleep=time.sleep, provider=None):
        # provider: "agnes" (default) or a temporary dev backend from config.DEV_PROVIDERS (same OpenAI-style chat path)
        self.provider, p_url, p_model, p_key = config.llm_settings(provider)
        self.transport = transport or RequestsTransport()
        self.api_key = p_key if api_key is None else api_key
        self.base_url = (base_url or p_url).rstrip("/")
        self.model = model or p_model
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.min_interval = 60.0 / (rpm or config.RPM)
        self._last = 0.0
        self._sleep = sleep
        self.stats = {"calls": 0, "retries": 0, "failures": 0, "in_tokens": 0, "out_tokens": 0}
        self.events = []  # human-readable log of retries and failures, shown in the UI

    @property
    def cost_usd(self):
        return self.stats["in_tokens"] / 1e6 * PRICE_IN_PER_M + self.stats["out_tokens"] / 1e6 * PRICE_OUT_PER_M

    def _wait_turn(self):
        gap = time.monotonic() - self._last
        if gap < self.min_interval:
            self._sleep(self.min_interval - gap)
        self._last = time.monotonic()

    def _post(self, path, payload, timeout=90):
        if not self.api_key:
            raise AgnesError("auth", "No AGNES_API_KEY configured on the server")
        url = self.base_url + path
        headers = {"Authorization": "Bearer " + self.api_key, "Content-Type": "application/json"}
        last = None
        for attempt in range(self.max_retries + 1):
            self._wait_turn()
            self.stats["calls"] += 1
            try:
                status, hdrs, body = self.transport.post(url, headers, payload, timeout)
            except requests.RequestException as e:
                status, hdrs, body = 599, {}, {"error": type(e).__name__}
            if status == 200:
                return body
            if status in (401, 403):
                self.stats["failures"] += 1
                raise AgnesError("auth", f"HTTP {status}: key rejected or model not permitted")
            if status not in RETRYABLE and status != 599:
                self.stats["failures"] += 1
                raise AgnesError("bad_response", f"HTTP {status}: {str(body)[:160]}")
            last = status
            if attempt == self.max_retries:
                break
            ra = hdrs.get("Retry-After") or hdrs.get("retry-after")
            delay = float(ra) if ra and str(ra).replace(".", "", 1).isdigit() else self.backoff_base * (2 ** attempt)
            delay = min(delay, 30) + random.uniform(0, self.backoff_base * 0.25)
            self.stats["retries"] += 1
            self.events.append(f"HTTP {status}: retry {attempt + 1}/{self.max_retries} in {delay:.1f}s")
            self._sleep(delay)
        self.stats["failures"] += 1
        kind = "rate_limited" if last == 429 else "unavailable"
        msg = f"Agnes API {kind} after {self.max_retries} retries (last HTTP {last})"
        self.events.append(msg)
        raise AgnesError(kind, msg)

    def chat(self, system, user, temperature=0.2, max_tokens=2500):
        payload = {"model": self.model, "temperature": temperature, "max_tokens": max_tokens,
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        for budget_try in range(2):
            body = self._post("/chat/completions", payload)
            try:
                choice = body["choices"][0]
                text = choice["message"].get("content") or ""
            except (KeyError, IndexError, TypeError, AttributeError):
                raise AgnesError("bad_response", "Unexpected response shape from the chat API")
            u = body.get("usage") or {}
            self.stats["in_tokens"] += int(u.get("prompt_tokens", 0))
            self.stats["out_tokens"] += int(u.get("completion_tokens", 0))
            # Reasoning models can spend the whole max_tokens budget before writing any answer.
            if text.strip() or choice.get("finish_reason") != "length" or budget_try == 1:
                break
            self.events.append(f"empty reply cut off at max_tokens={payload['max_tokens']}; "
                               f"retrying once with {payload['max_tokens'] * 3}")
            payload = {**payload, "max_tokens": payload["max_tokens"] * 3}
        return text

    # ---- product functions that call Agnes -------------------------------------------------
    def propose(self, original_code, visible_shapes, feedback=""):
        system = ("You are a numerical performance engineer. Rewrite the given NumPy function f(x) to be faster "
                  "while returning numerically identical results for ANY 2-D float32 input shape. "
                  "Do not special-case shapes. Do not import os, sys, subprocess, socket or requests. "
                  "Reply with one ```python code block defining f(x), then one sentence of rationale.")
        user = f"TASK:propose\nORIGINAL:\n{original_code}\nSHAPES SEEN: {visible_shapes}\n"
        if feedback:
            user += f"FEEDBACK:\n{feedback}\n"
        return extract_code(self.chat(system, user))

    def red_team(self, candidate_code, original_code):
        system = ("You are a red-team tester. Given an operator and a candidate rewrite, choose inputs most likely to "
                  "break the candidate. Reply with ONLY a JSON list of up to 6 objects: "
                  '{"kind": one of ["zeros","constant","huge","tiny","negative_large","nan_row","inf_row",'
                  '"single_row","single_col","wide","tall"], "why": short string}.')
        user = f"TASK:red_team\nORIGINAL:\n{original_code}\nCANDIDATE:\n{candidate_code}\n"
        try:
            attacks = extract_json_list(self.chat(system, user, temperature=0.4, max_tokens=1500))
        except AgnesError:
            raise
        except Exception:
            attacks = []
        attacks = [a for a in attacks if a.get("kind") in FALLBACK_ATTACKS or a.get("kind") in EXTRA_KINDS]
        if not attacks:
            # Never let the gate pass with zero attack inputs because the model's reply was unusable.
            self.events.append("Red Team returned no usable attacks; ran the fixed fallback attack set instead")
            attacks = [{"kind": k, "why": "fallback: red team reply unusable", "source": "fallback"}
                       for k in FALLBACK_ATTACKS]
        return attacks

    def explainer_image(self, prompt):
        """Optional modality. Returns bytes of a PNG, or None. Generated art is never evidence. Agnes only."""
        if self.provider != "agnes":
            raise AgnesError("unavailable", f"Explainer picture is Agnes-only; skipped on {config.dev_warning(self.provider)}")
        body = self._post("/images/generations", {"model": config.AGNES_IMAGE_MODEL, "prompt": prompt, "n": 1})
        item = (body.get("data") or [{}])[0]
        if item.get("b64_json"):
            return base64.b64decode(item["b64_json"])
        if item.get("url"):
            r = requests.get(item["url"], timeout=60)
            if r.ok:
                return r.content
        return None


def extract_code(text):
    m = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.S)
    return (m.group(1) if m else text).strip() + "\n"


def extract_json_list(text):
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        return []
    data = json.loads(m.group(0))
    return [d for d in data if isinstance(d, dict)][:6]
