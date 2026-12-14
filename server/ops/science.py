"""Scientific-computing operators: physics, chemistry and signal kernels.

Track 3 is "AI for Science and Physical AI", so the suite covers the inner loops
that simulations actually spend their time in, not only neural-network layers.
"""
from .base import Operator, Candidate, dedent as d

HIDDEN_PTS = [(7, 3), (33, 3), (5, 3), (61, 3), (12, 3), (90, 3)]
HIDDEN_2D = [(7, 13), (33, 5), (3, 129), (50, 50), (11, 64), (129, 3), (17, 97), (64, 7)]


def _pos_mass(rng, pos):
    return (pos, rng.uniform(0.5, 2.0, size=pos.shape[0]))


def _pos_charge(rng, pos):
    return (pos, rng.choice([-1.0, 1.0], size=pos.shape[0]))


def _x(rng, x):
    return (x,)


NBODY = Operator(
    id="nbody_forces", name="N-body gravity", domain="Science",
    summary="Gravitational force on every particle from every other particle (softened).",
    used_in="Astrophysics, galaxy and planetary simulations.",
    signature="op(pos, mass)",
    reference=d("""
        import numpy as np, math
        def op(pos, mass):
            pos = np.asarray(pos, dtype=np.float64)
            n = pos.shape[0]
            eps2 = 1e-4
            f = np.zeros((n, 3))
            for i in range(n):
                for j in range(n):
                    if i == j:
                        continue
                    dx = pos[j, 0] - pos[i, 0]
                    dy = pos[j, 1] - pos[i, 1]
                    dz = pos[j, 2] - pos[i, 2]
                    r2 = dx * dx + dy * dy + dz * dz + eps2
                    s = mass[i] * mass[j] / (r2 * math.sqrt(r2)) if r2 == r2 else math.nan
                    f[i, 0] += s * dx
                    f[i, 1] += s * dy
                    f[i, 2] += s * dz
            return f
    """),
    make=_pos_mass, visible=[(5, 3), (24, 3)], hidden_pool=HIDDEN_PTS, timing=(160, 3),
    free_d=False, fixed_d=3, tall=(400, 3),
    candidates=[
        Candidate("Broadcast, no softening", "vectorize", d("""
            import numpy as np
            def op(pos, mass):
                pos = np.asarray(pos, dtype=np.float64)
                diff = pos[None, :, :] - pos[:, None, :]
                r2 = (diff ** 2).sum(axis=2)
                np.fill_diagonal(r2, 1.0)
                s = mass[:, None] * mass[None, :] / r2 ** 1.5
                np.fill_diagonal(s, 0.0)
                return (s[:, :, None] * diff).sum(axis=1)
        """), "Drops the softening term the original uses, so every force changes and two particles in the same spot blow up."),
        Candidate("Broadcast with softening", "vectorize", d("""
            import numpy as np
            def op(pos, mass):
                pos = np.asarray(pos, dtype=np.float64)
                diff = pos[None, :, :] - pos[:, None, :]
                r2 = (diff ** 2).sum(axis=2) + 1e-4
                s = mass[:, None] * mass[None, :] / (r2 * np.sqrt(r2))
                return np.einsum("ij,ijk->ik", s, diff)
        """)),
        Candidate("Per-axis matrix products", "algebra", d("""
            import numpy as np
            def op(pos, mass):
                pos = np.asarray(pos, dtype=np.float64)
                x, y, z = pos[:, 0], pos[:, 1], pos[:, 2]
                dx = x[None, :] - x[:, None]
                dy = y[None, :] - y[:, None]
                dz = z[None, :] - z[:, None]
                r2 = dx * dx + dy * dy + dz * dz + 1e-4
                s = (mass[:, None] * mass[None, :]) / (r2 * np.sqrt(r2))
                return np.stack([(s * dx).sum(1), (s * dy).sum(1), (s * dz).sum(1)], axis=1)
        """)),
    ],
)

COULOMB = Operator(
    id="coulomb_energy", name="Electrostatic energy", domain="Science",
    summary="Total Coulomb energy of a set of charges (softened at short range).",
    used_in="Molecular dynamics and drug-binding simulations.",
    signature="op(pos, charge)",
    reference=d("""
        import numpy as np, math
        def op(pos, charge):
            pos = np.asarray(pos, dtype=np.float64)
            n = pos.shape[0]
            e = 0.0
            for i in range(n):
                for j in range(i + 1, n):
                    r2 = 0.0
                    for k in range(3):
                        t = pos[i, k] - pos[j, k]
                        r2 += t * t
                    e += charge[i] * charge[j] / math.sqrt(r2 + 0.01) if r2 == r2 else math.nan
            return np.float64(e)
    """),
    make=_pos_charge, visible=[(5, 3), (24, 3)], hidden_pool=HIDDEN_PTS, timing=(200, 3),
    free_d=False, fixed_d=3, tall=(400, 3),
    candidates=[
        Candidate("Upper triangle in float32", "vectorize", d("""
            import numpy as np
            def op(pos, charge):
                p = np.asarray(pos, dtype=np.float32)
                i, j = np.triu_indices(p.shape[0], 1)
                r2 = ((p[i] - p[j]) ** 2).sum(axis=1)
                return np.float64((charge[i] * charge[j] / np.sqrt(r2 + 0.01)).sum())
        """), "Casting to float32 is faster but loses the digits that tell nearby particles apart."),
        Candidate("Upper-triangle pairs in float64", "vectorize", d("""
            import numpy as np
            def op(pos, charge):
                p = np.asarray(pos, dtype=np.float64)
                i, j = np.triu_indices(p.shape[0], 1)
                r2 = ((p[i] - p[j]) ** 2).sum(axis=1)
                return np.float64((charge[i] * charge[j] / np.sqrt(r2 + 0.01)).sum())
        """)),
        Candidate("Full matrix, keep the upper triangle", "algebra", d("""
            import numpy as np
            def op(pos, charge):
                p = np.asarray(pos, dtype=np.float64)
                diff = p[:, None, :] - p[None, :, :]
                r2 = np.einsum("ijk,ijk->ij", diff, diff)
                e = np.outer(charge, charge) / np.sqrt(r2 + 0.01)
                return np.float64(np.triu(e, 1).sum())
        """)),
    ],
)

PAIRWISE = Operator(
    id="pairwise_distance", name="Pairwise distances", domain="Science",
    summary="Distance between every pair of points.",
    used_in="Molecule contact maps, clustering and nearest-neighbour search.",
    signature="op(x)",
    reference=d("""
        import numpy as np, math
        def op(x):
            x = np.asarray(x, dtype=np.float64)
            n, dim = x.shape
            out = np.empty((n, n))
            for i in range(n):
                for j in range(n):
                    s = 0.0
                    for k in range(dim):
                        t = x[i, k] - x[j, k]
                        s += t * t
                    out[i, j] = math.sqrt(s) if s == s else math.nan
            return out
    """),
    make=_x, visible=[(5, 3), (20, 8)], hidden_pool=[(7, 13), (33, 5), (3, 40), (30, 30), (11, 16), (50, 3)],
    timing=(200, 16), tall=(300, 4), wide=(2, 1024),
    candidates=[
        Candidate("Dot-product trick |a|^2 + |b|^2 - 2ab", "algebra", d("""
            import numpy as np
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                sq = (x * x).sum(axis=1)
                return np.sqrt(np.maximum(sq[:, None] + sq[None, :] - 2.0 * x @ x.T, 0.0))
        """), "The textbook BLAS speed trick. It cancels catastrophically when the points sit far from the origin."),
        Candidate("Broadcast differences", "vectorize", d("""
            import numpy as np
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                diff = x[:, None, :] - x[None, :, :]
                return np.sqrt((diff * diff).sum(axis=2))
        """)),
        Candidate("SciPy cdist", "library", d("""
            import numpy as np
            from scipy.spatial.distance import cdist
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                return cdist(x, x)
        """)),
    ],
)

HEAT = Operator(
    id="heat_diffusion", name="Heat diffusion", domain="Science",
    summary="Six explicit time steps of the 2-D heat equation on a grid with fixed edges.",
    used_in="Thermal simulation of chips, climate and material models.",
    signature="op(u)",
    reference=d("""
        import numpy as np
        def op(u):
            u = np.array(u, dtype=np.float64)
            n, m = u.shape
            for _ in range(6):
                new = u.copy()
                for i in range(1, n - 1):
                    for j in range(1, m - 1):
                        new[i, j] = u[i, j] + 0.2 * (u[i + 1, j] + u[i - 1, j] + u[i, j + 1] + u[i, j - 1] - 4.0 * u[i, j])
                u = new
            return u
    """),
    make=_x, visible=[(6, 6), (24, 32)], hidden_pool=HIDDEN_2D, timing=(160, 160),
    candidates=[
        Candidate("Update rows in place", "fuse", d("""
            import numpy as np
            def op(u):
                u = np.array(u, dtype=np.float64)
                for _ in range(6):
                    for i in range(1, u.shape[0] - 1):
                        u[i, 1:-1] += 0.2 * (u[i + 1, 1:-1] + u[i - 1, 1:-1] + u[i, 2:] + u[i, :-2] - 4.0 * u[i, 1:-1])
                return u
        """), "Saves a copy, but each row reads the row above after it was already updated this step."),
        Candidate("Vectorised stencil, fresh grid each step", "vectorize", d("""
            import numpy as np
            def op(u):
                u = np.array(u, dtype=np.float64)
                for _ in range(6):
                    new = u.copy()
                    new[1:-1, 1:-1] = u[1:-1, 1:-1] + 0.2 * (u[2:, 1:-1] + u[:-2, 1:-1] + u[1:-1, 2:] + u[1:-1, :-2] - 4.0 * u[1:-1, 1:-1])
                    u = new
                return u
        """)),
        Candidate("Two swapped buffers", "fuse", d("""
            import numpy as np
            def op(u):
                a = np.array(u, dtype=np.float64)
                b = a.copy()
                for _ in range(6):
                    b[1:-1, 1:-1] = a[1:-1, 1:-1] + 0.2 * (a[2:, 1:-1] + a[:-2, 1:-1] + a[1:-1, 2:] + a[1:-1, :-2] - 4.0 * a[1:-1, 1:-1])
                    a, b = b, a
                return a
        """)),
    ],
)

FIR = Operator(
    id="fir_filter", name="FIR signal filter", domain="Science",
    summary="Smooths every signal row with a fixed 9-tap filter (zero padded).",
    used_in="Sensor, audio, EEG and seismic signal processing.",
    signature="op(x)",
    reference=d("""
        import numpy as np
        H = [0.02, -0.05, 0.1, 0.3, 0.4, 0.25, -0.08, 0.04, 0.02]
        def op(x):
            x = np.asarray(x, dtype=np.float64)
            n, m = x.shape
            out = np.zeros((n, m))
            for i in range(n):
                for j in range(m):
                    s = 0.0
                    for k in range(9):
                        idx = j + k - 4
                        if 0 <= idx < m:
                            s += H[k] * x[i, idx]
                    out[i, j] = s
            return out
    """),
    make=_x, visible=[(4, 16), (16, 64)], hidden_pool=HIDDEN_2D, timing=(128, 512),
    candidates=[
        Candidate("np.convolve per row, mode='same'", "library", d("""
            import numpy as np
            H = np.array([0.02, -0.05, 0.1, 0.3, 0.4, 0.25, -0.08, 0.04, 0.02])
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                return np.stack([np.convolve(r, H, mode="same") for r in x])
        """), "Convolution flips the filter; this filter is not symmetric, so the output is mirrored."),
        Candidate("Zero-pad and np.correlate per row", "library", d("""
            import numpy as np
            H = np.array([0.02, -0.05, 0.1, 0.3, 0.4, 0.25, -0.08, 0.04, 0.02])
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                p = np.pad(x, ((0, 0), (4, 4)))
                return np.stack([np.correlate(r, H, mode="valid") for r in p])
        """)),
        Candidate("Shifted adds across the whole array", "vectorize", d("""
            import numpy as np
            H = (0.02, -0.05, 0.1, 0.3, 0.4, 0.25, -0.08, 0.04, 0.02)
            def op(x):
                x = np.asarray(x, dtype=np.float64)
                m = x.shape[1]
                p = np.pad(x, ((0, 0), (4, 4)))
                out = np.zeros(x.shape)
                for k in range(9):
                    out += H[k] * p[:, k:k + m]
                return out
        """)),
    ],
)

TRAPZ = Operator(
    id="trapezoid_integral", name="Running integral", domain="Science",
    summary="Cumulative trapezoid-rule integral of every signal row (step 0.01).",
    used_in="Turning acceleration into velocity, current into charge, rates into totals.",
    signature="op(y)",
    reference=d("""
        import numpy as np
        def op(y):
            y = np.asarray(y, dtype=np.float64)
            n, m = y.shape
            out = np.zeros((n, m))
            for i in range(n):
                acc = 0.0
                for j in range(1, m):
                    acc += 0.005 * (y[i, j - 1] + y[i, j])
                    out[i, j] = acc
            return out
    """),
    make=_x, visible=[(4, 8), (16, 64)], hidden_pool=HIDDEN_2D, timing=(256, 512),
    candidates=[
        Candidate("Cumulative sum times the step", "vectorize", d("""
            import numpy as np
            def op(y):
                y = np.asarray(y, dtype=np.float64)
                out = np.cumsum(y, axis=1) * 0.01
                out[:, 0] = 0.0
                return out
        """), "That is the rectangle rule, not the trapezoid rule: wrong by half a step at every point."),
        Candidate("Cumulative sum of trapezoids", "vectorize", d("""
            import numpy as np
            def op(y):
                y = np.asarray(y, dtype=np.float64)
                out = np.zeros(y.shape)
                out[:, 1:] = np.cumsum(0.005 * (y[:, :-1] + y[:, 1:]), axis=1)
                return out
        """)),
        Candidate("Trapezoids summed straight into the output", "fuse", d("""
            import numpy as np
            def op(y):
                y = np.asarray(y, dtype=np.float64)
                out = np.empty(y.shape)
                out[:, 0] = 0.0
                t = y[:, :-1] + y[:, 1:]
                t *= 0.005
                np.cumsum(t, axis=1, out=out[:, 1:])
                return out
        """)),
    ],
)

SCIENCE_OPS = [NBODY, COULOMB, PAIRWISE, HEAT, FIR, TRAPZ]
