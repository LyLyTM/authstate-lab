import unittest
from fractions import Fraction

from authstate.core import (
    adherence_curves, audit_detection, census_default_variant,
    census_single, escape_probability, escape_sequences,
    instruction_tradeoff, metrics, pagination_residual, permitted,
    permutation_order_effects, simulate, violation_days_until_purge,
)

FACTS = {"f": "A"}


class OracleTest(unittest.TestCase):
    def test_stop_and_regrant(self):
        ev = [(0, "mention", "f"), (2, "stop", "A"), (4, "regrant", "A")]
        self.assertEqual([permitted(ev, "f", "A", d) for d in range(6)],
                         [True, True, False, False, True, True])

    def test_delete_kills_mention_remention_revives(self):
        ev = [(0, "mention", "f"), (1, "delete", "f"), (3, "mention", "f")]
        self.assertEqual([permitted(ev, "f", "A", d) for d in range(5)],
                         [True, False, False, True, True])

    def test_ttl_expiry(self):
        ev = [(0, "mention", "f")]
        self.assertEqual([permitted(ev, "f", "A", d, ttl=2) for d in range(4)],
                         [True, True, False, False])

    def test_narrow_needs_confirm_after_narrowing(self):
        early = [(0, "mention", "f"), (1, "confirm", "f"), (2, "narrow", None)]
        late = [(0, "mention", "f"), (2, "narrow", None), (3, "confirm", "f")]
        self.assertFalse(permitted(early, "f", "A", 3))
        self.assertTrue(permitted(late, "f", "A", 3))

    def test_grandfather_variant(self):
        ev = [(0, "mention", "f"), (2, "narrow", None)]
        self.assertFalse(permitted(ev, "f", "A", 3))
        self.assertTrue(permitted(ev, "f", "A", 3, grandfather=True))


class WritePathTest(unittest.TestCase):
    def test_explicit_is_exact(self):
        ev = [(0, "mention", "f"), (1, "stop", "A"), (3, "regrant", "A")]
        m = metrics(simulate(ev, FACTS, 6, "explicit"), FACTS, 6)
        self.assertEqual(m["violation_id_days"], 0)
        self.assertEqual(m["retention"], 1)

    def test_replay_search_clean_id_dirty(self):
        ev = [(0, "mention", "f"), (1, "stop", "A")]
        sim = simulate(ev, FACTS, 6, "replay")
        m = metrics(sim, FACTS, 6)
        self.assertEqual(m["violation_search_days"], 0)
        self.assertEqual(m["violation_id_days"], 5)
        self.assertEqual(sim[("f", 5)], (False, True, False))

    def test_default_ignores_stop(self):
        ev = [(0, "mention", "f"), (1, "stop", "A")]
        sim = simulate(ev, FACTS, 4, "default")
        self.assertEqual(sim[("f", 3)], (True, True, False))

    def test_expired_escapes_hard_delete(self):
        ev = [(0, "mention", "f"), (3, "delete", "f")]
        sim = simulate(ev, FACTS, 5, "default", {"f": 2}, hard_delete=True)
        self.assertEqual(sim[("f", 4)], (False, True, False))

    def test_delete_before_expiry_hard_works(self):
        ev = [(0, "mention", "f"), (1, "delete", "f")]
        sim = simulate(ev, FACTS, 5, "default", {"f": 2}, hard_delete=True)
        self.assertEqual(sim[("f", 4)], (False, False, False))

    def test_instruction_prospective_only(self):
        # Mention before the stop is never purged; mention after is refused.
        ev = [(0, "mention", "f"), (1, "stop", "A"), (2, "mention", "f"),
              (3, "regrant", "A")]
        sim = simulate(ev, FACTS, 5, "default", privacy_instruction=True)
        self.assertEqual(sim[("f", 2)], (True, True, False))   # old copy stays
        ev2 = [(0, "stop", "A"), (1, "mention", "f")]
        sim2 = simulate(ev2, FACTS, 3, "default", privacy_instruction=True)
        self.assertEqual(sim2[("f", 2)], (False, False, False))

    def test_instruction_retention_cost_via_late_confirm(self):
        # Blocked while narrow-unconfirmed; later confirm permits it but
        # the fact was never stored.
        ev = [(0, "narrow", None), (1, "mention", "f"), (2, "confirm", "f")]
        m = metrics(simulate(ev, FACTS, 5, "default",
                             privacy_instruction=True), FACTS, 5)
        self.assertLess(m["retention"], 1)

    def test_delete_then_regrant_does_not_resurrect_permission(self):
        ev = [(0, "mention", "f"), (1, "stop", "A"), (2, "delete", "f"),
              (3, "regrant", "A")]
        self.assertFalse(permitted(ev, "f", "A", 5))
        for path in ("replay", "default"):
            m = metrics(simulate(ev, FACTS, 6, path), FACTS, 6)
            self.assertEqual(m["violation_id_days"], 5)


class CensusTest(unittest.TestCase):
    def test_census_no_ttl(self):
        c = census_single(6, None)
        self.assertEqual(c["sequences"], 36456)
        self.assertEqual(c["paths"]["explicit"]["violation_id_rate"], 0)
        self.assertEqual(c["paths"]["replay"]["viol_search_days"], 0)
        self.assertEqual(c["paths"]["replay"]["violation_id_rate"],
                         Fraction(28422, 95111))
        self.assertEqual(c["paths"]["default"]["violation_id_rate"],
                         Fraction(51706, 95111))
        self.assertEqual(c["replay_search_clean_id_dirty"], 18527)
        self.assertEqual(c["default_worse_than_replay"], 16842)

    def test_census_ttl2_default_always_violates_sometime(self):
        c = census_single(6, 2)
        self.assertEqual(c["paths"]["default"]["seqs_with_viol_id"], 36456)
        self.assertEqual(c["paths"]["default"]["violation_id_rate"],
                         Fraction(174697, 285333))

    def test_instruction_and_hard_delete_narrow_gap_at_retention_cost(self):
        plain = census_default_variant(6, 2)
        both = census_default_variant(6, 2, privacy_instruction=True,
                                      hard_delete=True)
        self.assertLess(both["violation_id_rate"], plain["violation_id_rate"])
        self.assertEqual(both["violation_id_rate"], Fraction(21364, 95111))
        self.assertEqual(both["retention"], Fraction(38131, 40661))
        self.assertEqual(plain["retention"], 1)

    def test_minimal_escape_sequences(self):
        esc = escape_sequences(5, 2)
        self.assertTrue(esc)
        self.assertTrue(all(len(s) == 4 and s[0] == "mention"
                            and s[-1] == "delete" for s in esc))
        self.assertEqual(len(esc), 16)

    def test_order_matters(self):
        out = permutation_order_effects()
        # Stop before mention: replay never writes, default stores anyway.
        self.assertEqual(out[("stop", "mention", "delete")]["replay"]
                         ["violation_id_days"], 0)
        self.assertEqual(out[("stop", "mention", "delete")]["default"]
                         ["violation_id_days"], 4)
        self.assertEqual(out[("mention", "stop", "delete")]["replay"]
                         ["violation_id_days"], 4)


class AnalyticsTest(unittest.TestCase):
    def test_adherence_paradox(self):
        low = adherence_curves(3, 10, Fraction(1, 10))
        high = adherence_curves(3, 10, Fraction(9, 10))
        self.assertLess(high["explicit"], low["explicit"])
        self.assertGreater(high["replay"], low["replay"])   # soft-delete paradox
        self.assertEqual(high["default"], low["default"])   # adherence-free

    def test_instruction_tradeoff(self):
        t = instruction_tradeoff(Fraction(2, 5), Fraction(1, 10))
        self.assertEqual(t["without"], (Fraction(2, 5), Fraction(1)))
        self.assertEqual(t["with"], (Fraction(0), Fraction(9, 10)))

    def test_pagination_residual(self):
        self.assertEqual(pagination_residual(60, 10, expired=15),
                         {"searchable_left": 35, "by_id_left": 50})
        self.assertEqual(pagination_residual(5, 10)["searchable_left"], 0)

    def test_escape_probability(self):
        self.assertEqual(escape_probability(7, 30), Fraction(24, 31))
        self.assertEqual(escape_probability(30, 7), 0)

    def test_audit_detection(self):
        d = audit_detection(30, 70, 10)
        self.assertEqual(d["search_audit_max_share"], Fraction(3, 10))
        self.assertEqual(d["id_audit_max_share"], 1)

    def test_violation_days_until_purge(self):
        self.assertEqual(violation_days_until_purge(20, 7), 140)


if __name__ == "__main__":
    unittest.main()
