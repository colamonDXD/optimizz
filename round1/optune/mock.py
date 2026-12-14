"""Offline stand-ins for Agnes, used by tests and for rehearsing the API-failure demo.
MockTransport speaks the same HTTP-shaped interface as the real transport, so the real retry code runs."""
import base64
import json

GOOD = {
    "softmax": "import numpy as np\ndef f(x):\n    m = x.max(axis=-1, keepdims=True)\n    e = np.exp(x - m)\n    return e / e.sum(axis=-1, keepdims=True)\n",
    "log_softmax": "import numpy as np\ndef f(x):\n    z = x - x.max(axis=-1, keepdims=True)\n    return z - np.log(np.exp(z).sum(axis=-1, keepdims=True))\n",
    "layer_norm": "import numpy as np\ndef f(x):\n    mu = x.mean(axis=-1, keepdims=True)\n    var = ((x - mu) ** 2).mean(axis=-1, keepdims=True)\n    return (x - mu) / np.sqrt(var + 1e-5)\n",
    "rms_norm": "import numpy as np\ndef f(x):\n    return x / np.sqrt((x ** 2).mean(axis=-1, keepdims=True) + 1e-6)\n",
    "gelu": "import numpy as np\nfrom scipy.special import erf\ndef f(x):\n    return 0.5 * x * (1.0 + erf(x / np.sqrt(2.0)))\n",
}
# Wrong on purpose: overflows on huge inputs (caught by Red Team)
BUGGY_SOFTMAX = "import numpy as np\ndef f(x):\n    e = np.exp(x)\n    return e / e.sum(axis=-1, keepdims=True)\n"
# Overfits to the shapes Agnes was shown (caught by hidden shapes)
CHEAT_SOFTMAX = ("import numpy as np\ndef f(x):\n    if x.shape[1] in (128, 256):\n"
                 "        e = np.exp(x - x.max(axis=-1, keepdims=True))\n        return e / e.sum(axis=-1, keepdims=True)\n    return x\n")

PNG_1PX = base64.b64encode(bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360f8cfc0f01f0005000201a52f3ed90000000049454e44ae426082")).decode()


def detect_op(text):
    for name in GOOD:
        if name == "softmax" and "log(" in text:
            continue
    if "np.log(np.exp" in text or "- np.log" in text:
        return "log_softmax"
    if "erf" in text:
        return "gelu"
    if "** 2).mean() + 1e-6" in text or "row ** 2" in text and "mu" not in text:
        return "rms_norm"
    if "mu" in text and "var" in text:
        return "layer_norm"
    return "softmax"


class MockTransport:
    """script: list of HTTP statuses to return first (e.g. [429, 503]) before behaving normally.
    mode: 'good' | 'buggy_then_good' | 'cheat_then_good'"""

    def __init__(self, mode="good", script=None, always=None, bad_calls=None):
        # bad_calls: {propose-call index: "buggy" | "cheat"}; call 1 is the single-shot baseline, call 2 the first real attempt
        self.script, self.always = list(script or []), always
        self.bad_calls = dict(bad_calls or {})
        if mode == "buggy_then_good":
            self.bad_calls.setdefault(2, "buggy")
        if mode == "cheat_then_good":
            self.bad_calls.setdefault(2, "cheat")
        self.propose_calls = 0

    def post(self, url, headers, payload, timeout):
        if self.always:
            return self.always, {}, {"error": "forced"}
        if self.script:
            code = self.script.pop(0)
            if code != 200:
                return code, ({"Retry-After": "0"} if code == 429 else {}), {"error": "scripted"}
        if url.endswith("/images/generations"):
            return 200, {}, {"data": [{"b64_json": PNG_1PX}]}
        user = payload["messages"][1]["content"]
        usage = {"prompt_tokens": 900, "completion_tokens": 300}
        if "TASK:red_team" in user:
            attacks = [{"kind": k, "why": "mock"} for k in ("huge", "nan_row", "single_row", "constant", "wide")]
            return 200, {}, {"choices": [{"message": {"content": json.dumps(attacks)}}], "usage": usage}
        op = detect_op(user.split("ORIGINAL:")[1])
        self.propose_calls += 1
        has_feedback = "FEEDBACK:" in user
        code = GOOD[op]
        if op == "softmax":
            kind = self.bad_calls.get(self.propose_calls)
            if kind == "buggy":
                code = BUGGY_SOFTMAX
            if kind == "cheat":
                code = CHEAT_SOFTMAX
        return 200, {}, {"choices": [{"message": {"content": f"```python\n{code}```\nMock rationale."}}], "usage": usage}
