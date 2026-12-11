import math
import unittest

from vcindex import stats


class GammaTests(unittest.TestCase):
    def test_gammainc_known_values(self):
        # P(1, x) = 1 - e^-x
        for x in (0.1, 1.0, 3.0, 10.0):
            self.assertAlmostEqual(stats.gammainc(1, x), 1 - math.exp(-x), places=10)
        # P(0.5, x) = erf(sqrt(x))
        for x in (0.2, 1.5, 4.0):
            self.assertAlmostEqual(stats.gammainc(0.5, x), math.erf(math.sqrt(x)), places=10)

    def test_gamma_ppf_inverts_cdf(self):
        for shape, rate in ((2.5, 1.0), (40, 35), (0.7, 0.2), (300, 280)):
            for q in (0.05, 0.5, 0.95):
                x = stats.gamma_ppf(q, shape, rate)
                self.assertAlmostEqual(stats.gamma_cdf(x, shape, rate), q, places=7)

    def test_poisson(self):
        mu = 3.2
        pmf = [math.exp(-mu) * mu ** k / math.factorial(k) for k in range(30)]
        for k in (0, 2, 5, 9):
            self.assertAlmostEqual(stats.poisson_cdf(k, mu), sum(pmf[: k + 1]), places=10)
        self.assertEqual(stats.poisson_ppf(0.5, mu), 3)
        self.assertEqual(stats.poisson_ppf(0.0001, 100), 65)  # cdf(64)=7.8e-5, cdf(65)=1.2e-4


class ShrinkageTests(unittest.TestCase):
    def test_posterior_shrinks_small_portfolios(self):
        small = stats.posterior(o=2, e=0.5, alpha=5)    # raw ratio 4.0
        big = stats.posterior(o=80, e=20, alpha=5)      # raw ratio 4.0
        self.assertLess(small["mean"], big["mean"])
        self.assertAlmostEqual(big["mean"], 85 / 25)
        self.assertGreater(big["p_worse"], 0.999)
        self.assertLess(small["lo"], 1.0)

    def test_fit_alpha_recovers_homogeneous_rates(self):
        # every firm exactly at expectation: no between-firm spread -> large alpha
        exp = [5.0] * 200
        obs = [5.0] * 200
        self.assertGreater(stats.fit_alpha(obs, exp), 100)

    def test_fit_alpha_detects_spread(self):
        exp = [10.0] * 200
        obs = [2.0, 18.0] * 100  # ratios 0.2 and 1.8
        self.assertLess(stats.fit_alpha(obs, exp), 5)

    def test_funnel_widens_for_small_firms(self):
        rows = stats.funnel([1.0, 100.0])
        self.assertGreater(rows[0]["q0.999"], rows[1]["q0.999"])
        self.assertLess(rows[0]["q0.025"], rows[1]["q0.025"])


if __name__ == "__main__":
    unittest.main()
