"""Operator model shared by the ML and Science suites.

An operator is a slow-but-obviously-correct reference implementation plus the
recipe for building its inputs. Every check input is built by this trusted code
from a seed; candidate code never supplies test data.

The *primary* argument (args[0]) is always a 2-D float array of shape (n, d).
Attacks rewrite that primary array; the generator rebuilds the other arguments
so they stay consistent with it.
"""
from dataclasses import dataclass, field
import textwrap

import numpy as np


def dedent(s):
    return textwrap.dedent(s).strip("\n") + "\n"


@dataclass
class Candidate:
    name: str
    strategy: str          # one of STRATEGIES
    code: str
    note: str = ""         # what a reviewer should notice (shown after the gate rules)


@dataclass
class Operator:
    id: str
    name: str
    domain: str                      # "ML" or "Science"
    summary: str                     # one line, plain words
    used_in: str                     # where this shows up in the real world
    signature: str                   # e.g. "op(x)" / "op(pos, mass)"
    reference: str                   # slow, loop-based, correct
    make: object                     # make(rng, primary) -> tuple of args
    visible: list                    # 2 shapes shown to the proposer
    hidden_pool: list                # hidden shapes are drawn from here per run
    timing: tuple                    # shape used for the speed measurement
    free_d: bool = True              # can the attack change the feature width?
    fixed_d: int = 0                 # when free_d is False, the width it must keep
    tall: tuple = (2048, 8)          # shape for the "tall" attack (kept small for O(n^2) refs)
    wide: tuple = (2, 2048)
    huge: float = 1e3                # scale for the "huge" attack
    offset: float = 1e7              # mean for the "large offset" attack
    candidates: list = field(default_factory=list)

    def public(self):
        return {
            "id": self.id, "name": self.name, "domain": self.domain,
            "summary": self.summary, "used_in": self.used_in,
            "signature": self.signature, "reference": self.reference,
            "visible": [list(s) for s in self.visible],
            "timing": list(self.timing),
            "attack_count": len(attack_plan(self)),
        }


STRATEGIES = {
    "vectorize": "Vectorize: replace Python loops with whole-array NumPy",
    "fuse": "Fuse: merge passes and reuse buffers to cut memory traffic",
    "library": "Library kernel: call an optimised SciPy / BLAS routine",
    "algebra": "Reformulate: change the maths to an equivalent cheaper form",
}


def std_normal(rng, shape):
    return rng.standard_normal(shape)


# ---------------------------------------------------------------- attacks
# Each attack builds the primary array. Value attacks keep the operator's base
# shape; shape attacks change it; layout attacks keep values but change memory
# layout, which catches code that silently assumes C-contiguous input.
BASE_ATTACK_SHAPE = (16, 32)

ATTACK_INFO = {
    "zeros": "Every value is 0. Catches divide-by-zero and missing epsilon.",
    "constant": "Every value is the same. Catches variance and normalisation that assume spread.",
    "huge": "Very large values. Catches overflow in exp and squares (the classic unstable softmax).",
    "tiny": "Values near 1e-8. Catches underflow and tolerance tricks.",
    "negative_large": "Very negative values. Catches log(0) and underflow to zero.",
    "large_offset": "Huge mean, small spread. Catches one-pass variance that loses all precision.",
    "nan_row": "One row is NaN. The rewrite must spread NaN exactly where the original does.",
    "inf_row": "One row is +inf. Same NaN/inf pattern must come out.",
    "single_row": "Only one row. Catches broadcasting and squeeze bugs.",
    "single_col": "Only one feature. Catches code that assumes width > 1.",
    "wide": "Two rows, thousands of features.",
    "tall": "Thousands of rows, few features.",
    "strided": "A non-contiguous view (every 2nd column). Catches code that assumes C-contiguous memory.",
    "fortran": "Column-major (Fortran-order) memory. Same values, different layout.",
}


def _base_shape(op):
    n, d = BASE_ATTACK_SHAPE
    return (n, d if op.free_d else op.fixed_d)


def attack_plan(op):
    """The attacks that make sense for this operator, in a fixed order."""
    plan = ["zeros", "constant", "huge", "tiny", "negative_large", "large_offset",
            "nan_row", "inf_row", "single_row"]
    if op.free_d:
        plan += ["single_col", "wide"]
    plan += ["tall", "strided", "fortran"]
    return plan


def build_attack(op, kind, rng):
    """Return the primary array for one attack."""
    shape = _base_shape(op)
    x = rng.standard_normal(shape)
    if kind == "zeros":
        return np.zeros(shape)
    if kind == "constant":
        return np.full(shape, 3.7)
    if kind == "huge":
        return x * op.huge
    if kind == "tiny":
        return x * 1e-8
    if kind == "negative_large":
        return -np.abs(x) * op.huge
    if kind == "large_offset":
        return op.offset + x
    if kind == "nan_row":
        x[0, :] = np.nan
        return x
    if kind == "inf_row":
        x[1, :] = np.inf
        return x
    if kind == "single_row":
        return rng.standard_normal((1, shape[1]))
    if kind == "single_col":
        return rng.standard_normal((shape[0], 1))
    if kind == "wide":
        return rng.standard_normal(op.wide)
    if kind == "tall":
        t = op.tall if op.free_d else (op.tall[0], op.fixed_d)
        return rng.standard_normal(t)
    if kind == "strided":
        w = rng.standard_normal((shape[0], shape[1] * 2))
        return w[:, ::2]          # a view: not C-contiguous
    if kind == "fortran":
        return np.asfortranarray(x)
    raise ValueError(kind)
