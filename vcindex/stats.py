"""Small, dependency-free statistics for count data.

Model: a firm's portfolio deaths O ~ Poisson(theta * E), where E is the number
of deaths expected from peers' base rates and theta its mortality ratio.
theta ~ Gamma(alpha, alpha) a priori (mean 1), fitted across firms, so the
posterior is Gamma(O + alpha, E + alpha): small portfolios are pulled toward 1.
"""

from __future__ import annotations

import math
from typing import Sequence

_EPS = 1e-14
_MAX_ITER = 10_000


def gammainc(a: float, x: float) -> float:
    """Regularized lower incomplete gamma P(a, x)."""
    if x <= 0:
        return 0.0
    if a <= 0:
        raise ValueError("a must be > 0")
    lead = math.exp(-x + a * math.log(x) - math.lgamma(a))
    if x < a + 1:  # series
        term = total = 1.0 / a
        n = a
        for _ in range(_MAX_ITER):
            n += 1
            term *= x / n
            total += term
            if abs(term) < abs(total) * _EPS:
                break
        return min(1.0, total * lead)
    # continued fraction for Q, Lentz's method
    b = x + 1 - a
    c = 1 / 1e-300
    d = 1 / b
    h = d
    for i in range(1, _MAX_ITER):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        d = 1e-300 if abs(d) < 1e-300 else d
        c = b + an / c
        c = 1e-300 if abs(c) < 1e-300 else c
        d = 1 / d
        delta = d * c
        h *= delta
        if abs(delta - 1) < _EPS:
            break
    return max(0.0, 1.0 - lead * h)


def gamma_cdf(x: float, shape: float, rate: float) -> float:
    return gammainc(shape, x * rate)


def gamma_ppf(q: float, shape: float, rate: float) -> float:
    """Quantile of Gamma(shape, rate) by bisection."""
    lo, hi = 0.0, max(1.0, shape / rate)
    while gamma_cdf(hi, shape, rate) < q:
        hi *= 2
    for _ in range(200):
        mid = (lo + hi) / 2
        if gamma_cdf(mid, shape, rate) < q:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-10 * max(1.0, hi):
            break
    return (lo + hi) / 2


def poisson_cdf(k: int, mu: float) -> float:
    """P(X <= k) for X ~ Poisson(mu)."""
    if k < 0:
        return 0.0
    if mu <= 0:
        return 1.0
    return 1.0 - gammainc(k + 1, mu)


def poisson_ppf(q: float, mu: float) -> int:
    """Smallest k with P(X <= k) >= q."""
    if mu <= 0:
        return 0
    k = max(0, int(mu + 0.5 + math.sqrt(mu) * (-6)))
    k = max(0, k)
    while poisson_cdf(k, mu) < q:
        k += 1
    while k > 0 and poisson_cdf(k - 1, mu) >= q:
        k -= 1
    return k


def nb_loglik(alpha: float, obs: Sequence[float], exp: Sequence[float]) -> float:
    """Marginal log-likelihood of counts under Poisson-Gamma(alpha, alpha)."""
    ll = 0.0
    la = math.lgamma(alpha)
    for o, e in zip(obs, exp):
        if e <= 0:
            continue
        ll += (math.lgamma(o + alpha) - la - math.lgamma(o + 1)
               + alpha * math.log(alpha / (alpha + e)) + o * math.log(e / (alpha + e)))
    return ll


def fit_alpha(obs: Sequence[float], exp: Sequence[float],
              lo: float = 0.05, hi: float = 5000.0) -> float:
    """Empirical-Bayes prior strength: maximize the marginal likelihood over a
    log grid, then refine by golden-section search."""
    grid = [lo * (hi / lo) ** (i / 80) for i in range(81)]
    scores = [nb_loglik(a, obs, exp) for a in grid]
    i = max(range(len(grid)), key=scores.__getitem__)
    a, b = math.log(grid[max(0, i - 1)]), math.log(grid[min(len(grid) - 1, i + 1)])
    g = (math.sqrt(5) - 1) / 2
    c, d = b - g * (b - a), a + g * (b - a)
    f = lambda t: -nb_loglik(math.exp(t), obs, exp)
    fc, fd = f(c), f(d)
    for _ in range(60):
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - g * (b - a)
            fc = f(c)
        else:
            a, c, fc = c, d, fd
            d = a + g * (b - a)
            fd = f(d)
    return math.exp((a + b) / 2)


def posterior(o: float, e: float, alpha: float) -> dict[str, float]:
    """Posterior summary of a mortality ratio."""
    shape, rate = o + alpha, e + alpha
    return {
        "mean": shape / rate,
        "lo": gamma_ppf(0.05, shape, rate),
        "hi": gamma_ppf(0.95, shape, rate),
        "p_worse": 1.0 - gamma_cdf(1.0, shape, rate),
    }


def poisson_limit(p: float, mu: float) -> float:
    """Smoothed Poisson quantile (Spiegelhalter 2005): interpolates between the
    discrete quantile and the count below it, so funnel limits are continuous."""
    k = poisson_ppf(p, mu)
    cdf_k, cdf_below = poisson_cdf(k, mu), poisson_cdf(k - 1, mu)
    a = (cdf_k - p) / (cdf_k - cdf_below) if cdf_k > cdf_below else 0.0
    return max(0.0, k - a)


def funnel(e_values: Sequence[float], probs: Sequence[float] = (0.025, 0.975, 0.001, 0.999)
           ) -> list[dict[str, float]]:
    """Control limits on O/E for a firm exactly as bad as its peers, by size E."""
    out = []
    for e in e_values:
        row = {"e": e}
        for p in probs:
            row[f"q{p}"] = poisson_limit(p, e) / e
        out.append(row)
    return out
