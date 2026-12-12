"""Data-quality rules: display names, investor types, same-named firms and which
crawled portfolio pages count."""

import unittest
from collections import Counter

from vcgraph.classify import classify
from vcgraph.connectors.portfolios import (clean_names, duplicate_sites, good_name, plausible_exits,
                                           portfolio_path)
from vcgraph.normalize import display_name, fix_mojibake
from vcgraph.resolve import _homonyms


class DisplayNameTests(unittest.TestCase):
    def test_legal_suffix_and_filing_role_are_dropped(self):
        self.assertEqual(display_name(["Acrew Capital Management, L.P."], firm=True), "Acrew Capital")
        self.assertEqual(display_name(["J2 Ventures Advisors, LLC"], firm=True), "J2 Ventures")
        self.assertEqual(display_name(["Knopp Biosciences LLC"]), "Knopp Biosciences")

    def test_brand_words_stay_without_a_legal_suffix(self):
        self.assertEqual(display_name(["Excel Venture Management"], firm=True), "Excel Venture Management")
        self.assertEqual(display_name(["Bird & Co"]), "Bird & Co")

    def test_prefers_a_clean_name_from_another_source(self):
        self.assertEqual(display_name(["CAPSULE", "Capsule"]), "Capsule")
        self.assertEqual(display_name(["Salty Film Ltd", "Salty Film"]), "Salty Film")

    def test_mojibake_is_repaired(self):
        self.assertEqual(fix_mojibake("CorporaciÃ³n"), "Corporación")
        self.assertEqual(fix_mojibake("Corporación"), "Corporación")


class ClassifyTests(unittest.TestCase):
    def test_weak_labels_do_not_override_evidence(self):
        # Crunchbase 2013 filed BoxGroup as a company; its own page says venture
        self.assertEqual(classify("BoxGroup", [("portfolios", "vc"), ("crunchbase2013", "corporate_vc")],
                                  Counter()), "vc")
        # a Form D private-equity box against a record of venture rounds
        self.assertEqual(classify("Venrock", [("sec_form_d", "private_equity")],
                                  Counter({"venture": 80, "seed": 5})), "vc")

    def test_buyout_houses_stay_private_equity(self):
        self.assertEqual(classify("KKR", [("fliar", "private_equity")], Counter({"venture": 80})),
                         "private_equity")
        self.assertEqual(classify("Leonard Green & Partners", [("sec_form_d", "private_equity")], Counter()),
                         "private_equity")

    def test_page_listings_do_not_dilute_the_round_mix(self):
        self.assertEqual(classify("Roark Capital Group", [],
                                  Counter({"private_equity": 6, "unknown": 70, "venture": 1})),
                         "private_equity")


class HomonymTests(unittest.TestCase):
    def test_same_name_different_country_and_site_are_two_firms(self):
        firms = {"a": {"country": "USA", "website": "http://www.qvsw.com"},
                 "b": {"country": "SGP", "ids": {"domain": "questventures.com"}},
                 "c": {"country": "USA"}}
        self.assertEqual(sorted(map(sorted, _homonyms(["a", "b", "c"], firms))), [["a", "c"], ["b"]])

    def test_shared_companies_keep_a_relocated_firm_whole(self):
        firms = {"a": {"country": "CHN", "website": "http://www.gobivc.com"},
                 "b": {"country": "MYS", "website": "https://gobi.vc"}}
        portfolio = {"a": {"c1", "c2", "c3"}, "b": {"c2", "c3"}}
        self.assertEqual(len(_homonyms(["a", "b"], firms, portfolio)), 1)


class PortfolioPageTests(unittest.TestCase):
    def test_members_and_news_pages_are_not_portfolios(self):
        self.assertFalse(portfolio_path("https://www.bayareacouncil.org/member-companies/"))
        self.assertFalse(portfolio_path("https://roosh.vc/partnerships/"))
        self.assertTrue(portfolio_path("https://missionog.com/partner-companies/"))
        self.assertTrue(portfolio_path("https://homebrew.co/"))
        self.assertTrue(portfolio_path("wayback:20230719220614:https://www.sinoglobalcapital.com/"))

    def test_a_label_on_every_card_is_not_an_exit(self):
        self.assertFalse(plausible_exits({str(i): "ipo" for i in range(181)}, 212))
        self.assertTrue(plausible_exits({str(i): "acquired" for i in range(29)}, 415))
        self.assertTrue(plausible_exits({"a": "ipo", "b": "ipo"}, 2))

    def test_shared_page_belongs_to_its_owner(self):
        hosts = {"questvc.com": {"questventures.com"}, "questventures.com": {"questventures.com"},
                 "rhoventures.com": {"rho.com"}, "rhocanada.com": {"rho.com"}, "solo.vc": {"solo.vc"}}
        self.assertEqual(duplicate_sites(hosts, set()), {"questvc.com", "rhoventures.com", "rhocanada.com"})
        self.assertEqual(duplicate_sites({"x.com": {"y.com"}, "z.com": {"y.com"}}, {"x.com"}), {"z.com"})

    def test_button_text_is_not_a_company_name(self):
        self.assertEqual(good_name("바로가기", "toss.im"), "Toss")
        self.assertEqual(good_name("Acquired by", "zume.com"), "Zume")
        names = {"a.com": "Visit", "b.com": "Visit", "c.com": "Visit", "d.com": "Delta", "e.com": "Acme VC"}
        self.assertEqual(clean_names(names, "Acme VC"),
                         {"a.com": "A", "b.com": "B", "c.com": "C", "d.com": "Delta", "e.com": "E"})


if __name__ == "__main__":
    unittest.main()
