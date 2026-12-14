import pytest

from server.screen import screen

GOOD = """import numpy as np
from scipy.special import erf
def op(x):
    e = np.exp(x - x.max(axis=1, keepdims=True))
    return e / e.sum(axis=1, keepdims=True)
"""


def test_clean_numpy_code_passes():
    assert screen(GOOD) == []


@pytest.mark.parametrize("code", [
    "import os\ndef op(x):\n    return x\n",
    "import subprocess\ndef op(x):\n    return x\n",
    "def op(x):\n    open('f', 'w').write('1')\n    return x\n",
    "def op(x):\n    return x.__class__\n",
    "def op(x):\n    return eval('x')\n",
    "def op(x):\n    global y\n    y = x\n    return x\n",
    "import numpy as np\ndef op(x):\n    np.save('a.npy', x)\n    return x\n",
    "_cache = {}\ndef op(x, c=[]):\n    return x\n",
    "def op(x):\n    try:\n        return x\n    except:\n        return x\n",
    "class K:\n    pass\ndef op(x):\n    return x\n",
    "import numpy as np\ndef op(x):\n    np.seterr = None\n    return x\n",
])
def test_unsafe_or_cheating_code_is_rejected(code):
    assert screen(code), code


def test_missing_entry_point_is_rejected():
    assert screen("import numpy as np\ndef f(x):\n    return x\n")


def test_syntax_error_is_reported_not_raised():
    assert screen("def op(x)\n    return x\n")


def test_scipy_library_kernels_are_allowed():
    code = ("import numpy as np\nfrom scipy.integrate import cumulative_trapezoid\n"
            "def op(y):\n    return cumulative_trapezoid(y, dx=0.01, axis=1, initial=0.0)\n")
    assert screen(code) == []


def test_extract_code_prefers_the_block_defining_op():
    from server.agnes import extract_code
    reply = ("Approach.\n```python\nimport numpy as np\ndef op(x):\n    return x * 2\n```\n"
             "Edge case handling:\n```python\nif x.ndim == 1:\n    x2 = x.reshape(1, -1)\n    out2 = out.reshape(1, -1)\n"
             "    flat = True\nelse:\n    x2 = x\n    out2 = out\n    flat = False\n```\n")
    assert "def op" in extract_code(reply)
