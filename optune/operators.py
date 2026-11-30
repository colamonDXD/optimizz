"""Operators a user can paste. Each has: original (slow, student-style) code, visible shapes
(shown to Agnes), hidden shapes (never shown), tolerance, and optionally an existing domain tool."""
import numpy as np

SOFTMAX = '''
import numpy as np
def f(x):
    out = np.zeros_like(x)
    for i in range(x.shape[0]):
        row = x[i]
        m = row.max()
        e = np.exp(row - m)
        out[i] = e / e.sum()
    return out
'''
LOG_SOFTMAX = '''
import numpy as np
def f(x):
    out = np.zeros_like(x)
    for i in range(x.shape[0]):
        row = x[i]
        m = row.max()
        out[i] = row - m - np.log(np.exp(row - m).sum())
    return out
'''
LAYER_NORM = '''
import numpy as np
def f(x):
    out = np.zeros_like(x)
    for i in range(x.shape[0]):
        row = x[i]
        mu = row.mean()
        var = ((row - mu) ** 2).mean()
        out[i] = (row - mu) / np.sqrt(var + 1e-5)
    return out
'''
RMS_NORM = '''
import numpy as np
def f(x):
    out = np.zeros_like(x)
    for i in range(x.shape[0]):
        row = x[i]
        out[i] = row / np.sqrt((row ** 2).mean() + 1e-6)
    return out
'''
GELU = '''
import numpy as np
from math import erf, sqrt
def f(x):
    out = np.zeros_like(x)
    flat_in, flat_out = x.reshape(-1), out.reshape(-1)
    for i in range(flat_in.shape[0]):
        v = flat_in[i]
        flat_out[i] = 0.5 * v * (1.0 + erf(v / sqrt(2.0)))
    return out
'''

OPERATORS = {
    "softmax": dict(
        code=SOFTMAX, visible=[(64, 128), (128, 256)], hidden=[(37, 211), (1, 1000), (500, 7)],
        rtol=1e-5, atol=1e-6, domain="from scipy import special\ndef f(x):\n    return special.softmax(x, axis=-1)\n", domain_name="scipy.special.softmax"),
    "log_softmax": dict(
        code=LOG_SOFTMAX, visible=[(64, 128), (128, 256)], hidden=[(33, 97), (1, 800), (300, 5)],
        rtol=1e-5, atol=1e-6, domain="from scipy import special\ndef f(x):\n    return special.log_softmax(x, axis=-1)\n", domain_name="scipy.special.log_softmax"),
    "layer_norm": dict(
        code=LAYER_NORM, visible=[(64, 128), (128, 256)], hidden=[(41, 129), (1, 512), (400, 9)],
        rtol=1e-4, atol=1e-5, domain=None, domain_name=None),
    "rms_norm": dict(
        code=RMS_NORM, visible=[(64, 128), (128, 256)], hidden=[(29, 191), (1, 600), (350, 11)],
        rtol=1e-4, atol=1e-5, domain=None, domain_name=None),
    "gelu": dict(
        code=GELU, visible=[(32, 64), (64, 128)], hidden=[(17, 83), (1, 300), (200, 3)],
        rtol=1e-5, atol=1e-6, domain="import numpy as np\nfrom scipy import special\ndef f(x):\n    return 0.5 * x * (1.0 + special.erf(x / np.sqrt(2.0)))\n", domain_name="scipy.special.erf formula"),
}


def make_input(shape, seed=0):
    rng = np.random.default_rng(seed)
    return rng.standard_normal(shape).astype(np.float32)


def get_spec(name):
    if name not in OPERATORS:
        raise KeyError(name)
    return OPERATORS[name]


def custom_spec(code):
    """Generic spec for user-pasted code: assumes a 2-D float32 input and elementwise-comparable output."""
    return dict(code=code, visible=[(64, 128), (128, 256)], hidden=[(37, 211), (1, 1000), (500, 7)],
                rtol=1e-4, atol=1e-5, domain=None, domain_name=None)
