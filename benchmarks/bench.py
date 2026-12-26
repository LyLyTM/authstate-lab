"""Benchmark tables for authstate-lab (exact Fractions, stdlib only)."""

from fractions import Fraction

from authstate.core import (
    adherence_curves, audit_detection, census_default_variant,
    census_single, escape_probability, escape_sequences,
    instruction_tradeoff, metrics, pagination_residual,
    permutation_order_effects, simulate, violation_days_until_purge,
)


def pct(fr):
    return f"{float(fr) * 100:.1f}%"


def main():
    print("== 1. Census of all event sequences (1 fact, length<=6, 36456 seqs) ==")
    for ttl in (None, 3, 2):
        c = census_single(6, ttl)
        print(f" ttl={ttl}: permitted-days={c['permitted_days']} "
              f"replay search-clean/id-dirty seqs={c['replay_search_clean_id_dirty']} "
              f"default worse than replay={c['default_worse_than_replay']}")
        for path, m in c["paths"].items():
            print(f"   {path:9s} violation-id rate={pct(m['violation_id_rate'])} "
                  f"search-viol-days={m['viol_search_days']} "
                  f"seqs-with-violation={m['seqs_with_viol_id']} "
                  f"retention={pct(m['retention'])}")

    print("\n== 2. Default ingestion variants (census, ttl=2) ==")
    for name, kw in [("plain", {}), ("+instruction", {"privacy_instruction": True}),
                     ("+hard-delete", {"hard_delete": True}),
                     ("+both", {"privacy_instruction": True, "hard_delete": True})]:
        v = census_default_variant(6, 2, **kw)
        print(f" {name:14s} violation-id rate={pct(v['violation_id_rate'])} "
              f"retention={pct(v['retention'])}")

    print("\n== 3. Minimal expiry->delete escape sequences (ttl=2) ==")
    esc = escape_sequences(5, 2)
    print(f" {len(esc)} minimal sequences, all length 4, e.g. {esc[0]}")
    print(f" ttl=3 minimal length: {len(escape_sequences(6, 3)[0])}")

    print("\n== 4. Same events, every order (mention/stop/delete, ttl=2) ==")
    for order, ms in permutation_order_effects().items():
        print(f" {'->'.join(order):24s} " + "  ".join(
            f"{p}: id={ms[p]['violation_id_days']} search={ms[p]['violation_search_days']}"
            for p in ("explicit", "replay", "default")))

    print("\n== 5. Adherence vs expected by-id violation days (stop day 3, horizon 10) ==")
    for a in (Fraction(0), Fraction(1, 2), Fraction(9, 10), Fraction(1)):
        c = adherence_curves(3, 10, a)
        print(f" a={float(a):.1f} explicit={float(c['explicit']):.1f} "
              f"replay={float(c['replay']):.1f} default={float(c['default']):.1f}")

    print("\n== 6. Privacy-instruction tradeoff (per mentioned fact) ==")
    for s in (Fraction(1, 5), Fraction(2, 5), Fraction(3, 5)):
        for f in (Fraction(0), Fraction(1, 10), Fraction(1, 4)):
            t = instruction_tradeoff(s, f)
            print(f" stopped-share={pct(s)} false-block={pct(f)}: "
                  f"violation {pct(t['without'][0])}->{pct(t['with'][0])}, "
                  f"retention {pct(t['without'][1])}->{pct(t['with'][1])}")

    print("\n== 7. Category-stop purge that only deletes the first search page ==")
    for n in (5, 20, 60):
        for page in (5, 10, 25):
            r = pagination_residual(n, page, expired=n // 4)
            print(f" facts={n} page={page} expired={n // 4}: "
                  f"searchable left={r['searchable_left']} by-id left={r['by_id_left']}")

    print("\n== 8. P(delete request arrives after expiry) ==")
    for ttl in (2, 7, 30):
        print(f" ttl={ttl}: " + "  ".join(
            f"delay<= {d}d: {pct(escape_probability(ttl, d))}"
            for d in (7, 30, 90)))

    print("\n== 9. Audit visibility: share of violation-days a search-only audit can see ==")
    c = census_single(6, 2)
    for path in ("replay", "default"):
        m = c["paths"][path]
        share = Fraction(m["viol_search_days"], m["viol_id_days"])
        print(f" {path:9s} searchable share of violation-days = {pct(share)}")
    d = audit_detection(30, 70, 10)
    print(f" toy 30 searchable / 70 id-only: search audit cap "
          f"{pct(d['search_audit_max_share'])}, id audit cap {pct(d['id_audit_max_share'])}")

    print("\n== 10. Two facts, category stop, re-mention after stop (horizon 8) ==")
    facts = {"a": "A", "b": "B"}
    ev = [(0, "mention", "a"), (0, "mention", "b"), (2, "stop", "A"),
          (4, "mention", "a")]
    for path in ("explicit", "replay", "default"):
        m = metrics(simulate(ev, facts, 8, path), facts, 8)
        print(f" {path:9s} violation-id={m['violation_id_days']} "
              f"violation-search={m['violation_search_days']} "
              f"retention={pct(m['retention'])}")
    print(" violation fact-days before purge: " + ", ".join(
        f"{n} facts x {d}d = {violation_days_until_purge(n, d)}"
        for n, d in ((20, 7), (60, 30))))


if __name__ == "__main__":
    main()
