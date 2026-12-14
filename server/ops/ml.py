"""Machine-learning operators: the building blocks of every transformer."""
from .base import Operator, Candidate, dedent as d, std_normal

HIDDEN_2D = [(7, 13), (33, 5), (3, 129), (50, 50), (11, 64), (129, 3), (17, 97), (64, 7)]


def _x(rng, x):
    return (x,)


def _ce(rng, x):
    return (x, rng.integers(0, x.shape[1], size=x.shape[0]))


def _qkv(rng, q):
    return (q, rng.standard_normal(q.shape), rng.standard_normal(q.shape))


SOFTMAX = Operator(
    id="softmax", name="Softmax", domain="ML",
    summary="Turns a row of scores into probabilities that sum to 1.",
    used_in="The last step of every classifier and inside every attention layer.",
    signature="op(x)",
    reference=d("""
        import numpy as np, math
        def op(x):
            x = np.asarray(x, dtype=np.float64)
            out = np.empty(x.shape)
            for i in range(x.shape[0]):
                m = -math.inf
                for v in x[i]:
                    m = max(m, float(v)) if v == v else math.nan
                    if m != m:
                        break
                total = 0.0
                exps = []
                for v in x[i]:
                    e = math.exp(float(v) - m) if m == m else math.nan
                    exps.append(e)
                    total += e
                for j, e in enumerate(exps):
                    out[i, j] = e / total
            return out
    """),
    make=_x, visible=[(4, 8), (16, 32)], hidden_pool=HIDDEN_2D, timing=(256, 256),
    candidates=[
        Candidate("Direct exp and divide", "vectorize", d("""
            import numpy as np
            def op(x):
                e = np.exp(np.asarray(x, dtype=np.float64))
                return e / e.sum(axis=1, keepdims=True)
        """), "Skips the max-subtraction, so exp() overflows on large scores."),
        Candidate("Stable vectorised softmax", "vectorize", d("""
            import numpy as np
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                e = np.exp(x - x.max(axis=1, keepdims=True))
                return e / e.sum(axis=1, keepdims=True)
        """)),
        Candidate("Stable softmax, one reused buffer", "fuse", d("""
            import numpy as np
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                e = x - x.max(axis=1, keepdims=True)
                np.exp(e, out=e)
                e /= e.sum(axis=1, keepdims=True)
                return e
        """)),
    ],
)

LOG_SOFTMAX = Operator(
    id="log_softmax", name="Log-softmax", domain="ML",
    summary="Log of softmax, computed without ever forming tiny probabilities.",
    used_in="Language-model training losses and beam search.",
    signature="op(x)",
    reference=d("""
        import numpy as np, math
        def op(x):
            x = np.asarray(x, dtype=np.float64)
            out = np.empty(x.shape)
            for i in range(x.shape[0]):
                row = [float(v) for v in x[i]]
                m = max(row) if all(v == v for v in row) else math.nan
                s = 0.0
                for v in row:
                    s += math.exp(v - m) if m == m else math.nan
                lse = m + math.log(s) if s == s else math.nan
                for j, v in enumerate(row):
                    out[i, j] = v - lse
            return out
    """),
    make=_x, visible=[(4, 8), (16, 32)], hidden_pool=HIDDEN_2D, timing=(256, 256),
    candidates=[
        Candidate("Log of the softmax", "vectorize", d("""
            import numpy as np
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                e = np.exp(x - x.max(axis=1, keepdims=True))
                return np.log(e / e.sum(axis=1, keepdims=True))
        """), "Small probabilities round to 0, and log(0) is -inf."),
        Candidate("Shifted log-sum-exp", "algebra", d("""
            import numpy as np
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                z = x - x.max(axis=1, keepdims=True)
                return z - np.log(np.exp(z).sum(axis=1, keepdims=True))
        """)),
        Candidate("Shifted log-sum-exp, reused buffer", "fuse", d("""
            import numpy as np
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                z = x - x.max(axis=1, keepdims=True)
                lse = np.log(np.exp(z).sum(axis=1, keepdims=True))
                z -= lse
                return z
        """)),
    ],
)

LAYER_NORM = Operator(
    id="layer_norm", name="Layer norm", domain="ML",
    summary="Rescales each row to mean 0 and variance 1.",
    used_in="Twice in every transformer block.",
    signature="op(x)",
    reference=d("""
        import numpy as np, math
        def op(x):
            x = np.asarray(x, dtype=np.float64)
            n, dim = x.shape
            out = np.empty(x.shape)
            for i in range(n):
                s = 0.0
                for j in range(dim):
                    s += x[i, j]
                mean = s / dim
                v = 0.0
                for j in range(dim):
                    diff = x[i, j] - mean
                    v += diff * diff
                inv = 1.0 / math.sqrt(v / dim + 1e-5) if v == v else math.nan
                for j in range(dim):
                    out[i, j] = (x[i, j] - mean) * inv
            return out
    """),
    make=_x, visible=[(4, 8), (16, 32)], hidden_pool=HIDDEN_2D, timing=(256, 256),
    candidates=[
        Candidate("One-pass variance E[x^2] - E[x]^2", "fuse", d("""
            import numpy as np
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                m = x.mean(axis=1, keepdims=True)
                v = (x * x).mean(axis=1, keepdims=True) - m * m
                return (x - m) / np.sqrt(v + 1e-5)
        """), "Fast, but subtracting two huge numbers destroys precision when the mean is large."),
        Candidate("Two-pass vectorised norm", "vectorize", d("""
            import numpy as np
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                c = x - x.mean(axis=1, keepdims=True)
                return c / np.sqrt((c * c).mean(axis=1, keepdims=True) + 1e-5)
        """)),
        Candidate("Two-pass norm with einsum reduction", "fuse", d("""
            import numpy as np
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                c = x - x.mean(axis=1, keepdims=True)
                v = np.einsum("ij,ij->i", c, c) / x.shape[1]
                c *= (1.0 / np.sqrt(v + 1e-5))[:, None]
                return c
        """)),
    ],
)

RMS_NORM = Operator(
    id="rms_norm", name="RMS norm", domain="ML",
    summary="Divides each row by its root-mean-square size.",
    used_in="Llama, Mistral and most new language models instead of layer norm.",
    signature="op(x)",
    reference=d("""
        import numpy as np, math
        def op(x):
            x = np.asarray(x, dtype=np.float64)
            n, dim = x.shape
            out = np.empty(x.shape)
            for i in range(n):
                s = 0.0
                for j in range(dim):
                    s += x[i, j] * x[i, j]
                r = math.sqrt(s / dim + 1e-6) if s == s else math.nan
                for j in range(dim):
                    out[i, j] = x[i, j] / r
            return out
    """),
    make=_x, visible=[(4, 8), (16, 32)], hidden_pool=HIDDEN_2D, timing=(256, 256),
    candidates=[
        Candidate("Vectorised, no epsilon", "vectorize", d("""
            import numpy as np
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                return x / np.sqrt((x * x).mean(axis=1, keepdims=True))
        """), "Drops the epsilon, so an all-zero row divides 0 by 0."),
        Candidate("Vectorised with epsilon", "vectorize", d("""
            import numpy as np
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                return x / np.sqrt(np.square(x).mean(axis=1, keepdims=True) + 1e-6)
        """)),
        Candidate("einsum sum of squares, multiply by reciprocal", "fuse", d("""
            import numpy as np
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                inv = 1.0 / np.sqrt(np.einsum("ij,ij->i", x, x) / x.shape[1] + 1e-6)
                return x * inv[:, None]
        """)),
    ],
)

GELU = Operator(
    id="gelu", name="GELU", domain="ML",
    summary="The smooth activation function used between transformer layers.",
    used_in="BERT, GPT-2 and most vision transformers.",
    signature="op(x)",
    reference=d("""
        import numpy as np, math
        def op(x):
            x = np.asarray(x, dtype=np.float64)
            out = np.empty(x.shape)
            for i in range(x.shape[0]):
                for j in range(x.shape[1]):
                    v = float(x[i, j])
                    out[i, j] = 0.5 * v * (1.0 + math.erf(v / math.sqrt(2.0)))
            return out
    """),
    make=_x, visible=[(4, 8), (16, 32)], hidden_pool=HIDDEN_2D, timing=(256, 256),
    candidates=[
        Candidate("tanh approximation", "algebra", d("""
            import numpy as np
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                return 0.5 * x * (1.0 + np.tanh(0.7978845608028654 * (x + 0.044715 * x ** 3)))
        """), "The popular approximation is off by up to 5e-4, which is not the exact GELU."),
        Candidate("Vectorised erf from SciPy", "library", d("""
            import numpy as np
            from scipy.special import erf
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                return 0.5 * x * (1.0 + erf(x * 0.7071067811865476))
        """)),
        Candidate("x times the normal CDF (ndtr)", "library", d("""
            import numpy as np
            from scipy.special import ndtr
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                return x * ndtr(x)
        """)),
    ],
)

CROSS_ENTROPY = Operator(
    id="cross_entropy", name="Cross-entropy loss", domain="ML",
    summary="Average loss of predicted scores against the true class of each row.",
    used_in="Training almost every classifier and language model.",
    signature="op(logits, labels)",
    reference=d("""
        import numpy as np, math
        def op(logits, labels):
            x = np.asarray(logits, dtype=np.float64)
            total = 0.0
            for i in range(x.shape[0]):
                row = [float(v) for v in x[i]]
                m = max(row) if all(v == v for v in row) else math.nan
                s = 0.0
                for v in row:
                    s += math.exp(v - m) if m == m else math.nan
                lse = m + math.log(s) if s == s else math.nan
                total += lse - row[int(labels[i])]
            return np.float64(total / x.shape[0])
    """),
    make=_ce, visible=[(4, 8), (16, 32)], hidden_pool=HIDDEN_2D, timing=(512, 256),
    candidates=[
        Candidate("Softmax then log of the true class", "vectorize", d("""
            import numpy as np
            def op(logits, labels):
                x = np.asarray(logits, dtype=np.float64)
                p = np.exp(x) / np.exp(x).sum(axis=1, keepdims=True)
                return np.float64(-np.mean(np.log(p[np.arange(x.shape[0]), labels])))
        """), "exp() of large logits overflows to inf, and inf/inf is NaN."),
        Candidate("Log-sum-exp minus the true logit", "algebra", d("""
            import numpy as np
            def op(logits, labels):
                x = np.asarray(logits, dtype=np.float64)
                m = x.max(axis=1)
                lse = m + np.log(np.exp(x - m[:, None]).sum(axis=1))
                return np.float64(np.mean(lse - x[np.arange(x.shape[0]), labels]))
        """)),
        Candidate("Log-sum-exp, exp in place", "fuse", d("""
            import numpy as np
            def op(logits, labels):
                x = np.asarray(logits, dtype=np.float64)
                m = x.max(axis=1)
                z = x - m[:, None]
                np.exp(z, out=z)
                lse = m + np.log(z.sum(axis=1))
                return np.float64((lse - x[np.arange(x.shape[0]), labels]).mean())
        """)),
    ],
)

ATTENTION = Operator(
    id="attention", name="Scaled dot-product attention", domain="ML",
    summary="Each query takes a weighted average of the values, weighted by how well it matches each key.",
    used_in="The core of every transformer, from GPT to AlphaFold.",
    signature="op(q, k, v)",
    reference=d("""
        import numpy as np, math
        def op(q, k, v):
            q = np.asarray(q, dtype=np.float64)
            T, D = q.shape
            scale = 1.0 / math.sqrt(D)
            out = np.zeros((T, v.shape[1]))
            for i in range(T):
                scores = []
                for j in range(T):
                    s = 0.0
                    for t in range(D):
                        s += q[i, t] * k[j, t]
                    scores.append(s * scale)
                m = max(scores) if all(s == s for s in scores) else math.nan
                w = [math.exp(s - m) if m == m else math.nan for s in scores]
                z = sum(w)
                for j in range(T):
                    out[i] += (w[j] / z) * v[j]
            return out
    """),
    make=_qkv, visible=[(4, 8), (16, 16)], hidden_pool=[(7, 13), (33, 5), (3, 29), (24, 24), (11, 16), (40, 3)],
    timing=(64, 32), tall=(192, 4), wide=(2, 512),
    candidates=[
        Candidate("Matrix multiply, plain exp", "library", d("""
            import numpy as np
            def op(q, k, v):
                q = np.asarray(q, dtype=np.float64)
                w = np.exp(q @ k.T / np.sqrt(q.shape[1]))
                return (w / w.sum(axis=1, keepdims=True)) @ v
        """), "No max-subtraction: large scores overflow exp()."),
        Candidate("Matrix multiply, stable softmax", "library", d("""
            import numpy as np
            def op(q, k, v):
                q = np.asarray(q, dtype=np.float64)
                s = q @ k.T / np.sqrt(q.shape[1])
                w = np.exp(s - s.max(axis=1, keepdims=True))
                return (w / w.sum(axis=1, keepdims=True)) @ v
        """)),
        Candidate("Stable softmax in one buffer, normalise after", "fuse", d("""
            import numpy as np
            def op(q, k, v):
                q = np.asarray(q, dtype=np.float64)
                s = q @ k.T
                s *= 1.0 / np.sqrt(q.shape[1])
                s -= s.max(axis=1, keepdims=True)
                np.exp(s, out=s)
                return (s @ v) / s.sum(axis=1, keepdims=True)
        """)),
    ],
)

ML_OPS = [SOFTMAX, LOG_SOFTMAX, LAYER_NORM, RMS_NORM, GELU, CROSS_ENTROPY, ATTENTION]
