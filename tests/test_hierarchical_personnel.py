import unittest

from scripts.enrich_pilot_hierarchical import personnel_lines


class TestHierarchicalPersonnelExtraction(unittest.TestCase):
    def test_kind_of_blue_personnel_and_track_exceptions(self):
        wikitext = """
== Personnel ==
* [[Miles Davis]] – trumpet
* [[Julian "Cannonball" Adderley]] – alto saxophone except on "Blue in Green" and live version of "So What"
* [[John Coltrane]] – tenor saxophone
* [[Bill Evans]] – piano except on "Freddie Freeloader" and live version of "So What"
* [[Wynton Kelly]] – piano on "Freddie Freeloader" and live version of "So What"
* [[Paul Chambers]] – double bass
* [[Jimmy Cobb]] – drums
* Fred Plaut – recording engineer
"""
        rows, headings = personnel_lines(wikitext)
        by_name = {row["name"]: row for row in rows}
        self.assertIn("Personnel", headings)
        self.assertEqual(set(by_name), {
            "Miles Davis", 'Julian "Cannonball" Adderley', "John Coltrane",
            "Bill Evans", "Wynton Kelly", "Paul Chambers", "Jimmy Cobb"
        })
        self.assertEqual(by_name["Miles Davis"]["instrument"], "trumpet")
        self.assertEqual(by_name["Bill Evans"]["instrument"], "piano")
        self.assertIn("except on", by_name["Bill Evans"]["applicability"])
        self.assertIn("Freddie Freeloader", by_name["Wynton Kelly"]["applicability"])
        self.assertNotIn("Fred Plaut", by_name)

    def test_compact_dash_format_in_time_out_article(self):
        wikitext = """
== Personnel ==
The Dave Brubeck Quartet
* Dave Brubeck—piano
* Paul Desmond—alto saxophone
* Eugene Wright—bass
* Joe Morello—drums
Production
* Teo Macero—producer
* Fred Plaut—engineer
"""
        rows, _ = personnel_lines(wikitext)
        self.assertEqual({row["name"] for row in rows},
                         {"Dave Brubeck", "Paul Desmond", "Eugene Wright", "Joe Morello"})

    def test_personnel_parser_does_not_promote_other_sections(self):
        wikitext = """
== Recording ==
* [[Miles Davis]] – trumpet
== Personnel ==
* [[Jimmy Cobb]] – drums
== References ==
* Example reference
"""
        rows, headings = personnel_lines(wikitext)
        self.assertEqual([row["name"] for row in rows], ["Jimmy Cobb"])
        self.assertEqual(headings, ["Personnel"])


if __name__ == "__main__":
    unittest.main()
