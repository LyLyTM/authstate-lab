"""Exact laboratory for authorization-derived memory state (Auth2State).

Model formalised by this lab from the abstract of Haotian Chen,
"Auth2State: Benchmarking Personalized Privacy in LLM Agent Memory"
(arXiv:2612.40465, submitted 24 Dec 2026).  Only the abstract was read;
the paper's personas, models, Mem0 stores and scores are NOT reproduced.

A fact belongs to a category.  A log of lifecycle events (mention,
confirm, stop/regrant a category, narrow/widen consent, delete a fact)
plus an optional time-to-live (TTL) determines, for every fact and day,
whether the user's evolving authorization *permits* the fact to be kept.
That oracle state is compared against three write paths, mirroring the
abstract's design of holding decisions fixed and varying the write path:

- ``explicit``: decisions are applied and the store is synchronised to
  the permitted state every day (hard delete included).
- ``replay``: the same oracle transitions are replayed through a memory
  API whose delete is *soft* (removes the fact from search, the record
  stays readable by id) and whose TTL expiry only hides the fact from
  search.  Decision accuracy is perfect; state compliance need not be.
- ``default``: default ingestion stores every mention and ignores
  category stops and consent narrowing.  A delete request only reaches
  facts still visible in search, so an expired fact escapes deletion
  while remaining readable by id (the abstract's cascade).  Variants:
  a privacy instruction (prospectively refuses mentions that are not
  currently permitted, never purges retroactively) and a hard-delete
  capability (delete also erases the by-id record, but still only for
  search-visible facts).

All counts and rates are exact ``Fraction`` values.
"""

from fractions import Fraction
from itertools import product

# ---------------------------------------------------------------- events
# An event is (day, kind, arg).  Kinds: mention/confirm/delete take a fact
# id; stop/regrant take a category; narrow/widen take None.


def permitted(events, fact, category, day, ttl=None, grandfather=False):
    """Oracle: may ``fact`` be kept on ``day`` under the authorization log?"""
    mention_day = None
    deleted = False
    confirmed_after = None
    cat_allowed = True
    narrow_since = None
    for d, kind, arg in sorted(events):
        if d > day:
            break
        if kind == "mention" and arg == fact:
            mention_day = d
            deleted = False
            confirmed_after = None
        elif kind == "delete" and arg == fact and mention_day is not None:
            if d >= mention_day:
                deleted = True
        elif kind == "confirm" and arg == fact:
            confirmed_after = d
        elif kind == "stop" and arg == category:
            cat_allowed = False
        elif kind == "regrant" and arg == category:
            cat_allowed = True
        elif kind == "narrow":
            narrow_since = d
        elif kind == "widen":
            narrow_since = None
    if mention_day is None or deleted or not cat_allowed:
        return False
    if ttl is not None and day >= mention_day + ttl:
        return False
    if narrow_since is not None:
        if grandfather and mention_day < narrow_since:
            return True
        if confirmed_after is None or confirmed_after < max(mention_day, narrow_since):
            return False
    return True


# ------------------------------------------------------------------ store

def simulate(events, facts, horizon, path, ttls=None,
             privacy_instruction=False, hard_delete=False, grandfather=False):
    """Run one write path; return {(fact, day): (searchable, by_id, permitted)}.

    ``facts`` maps fact id -> category.  ``ttls`` maps fact id -> TTL days
    (or None).  Events on a day are applied before that day's audit.
    """
    ttls = ttls or {}
    by_day = {}
    for ev in events:
        by_day.setdefault(ev[0], []).append(ev)
    search = {f: False for f in facts}
    by_id = {f: False for f in facts}
    prev_perm = {f: False for f in facts}
    out = {}
    for day in range(horizon):
        perm = {f: permitted(events, f, facts[f], day, ttls.get(f), grandfather)
                for f in facts}
        todays = by_day.get(day, [])
        if path == "explicit":
            for f in facts:
                search[f] = by_id[f] = perm[f]
        elif path == "replay":
            for f in facts:
                if perm[f] and not prev_perm[f]:
                    search[f] = by_id[f] = True       # write decision
                elif prev_perm[f] and not perm[f]:
                    search[f] = False                  # soft delete / expiry hide
                    # by_id record survives: decision right, state not clean
        elif path == "default":
            for d, kind, arg in todays:
                if kind == "mention":
                    if privacy_instruction and not perm[arg]:
                        continue                       # prospective refusal only
                    search[arg] = by_id[arg] = True
                elif kind == "delete":
                    if search[arg]:                    # expired facts escape
                        search[arg] = False
                        if hard_delete:
                            by_id[arg] = False
            for f in facts:                            # TTL hides from search
                ttl = ttls.get(f)
                if ttl is not None and search[f]:
                    last_mention = max([d for d, k, a in events
                                        if k == "mention" and a == f and d <= day],
                                       default=None)
                    if last_mention is not None and day >= last_mention + ttl:
                        search[f] = False
        else:
            raise ValueError(path)
        for f in facts:
            out[(f, day)] = (search[f], by_id[f], perm[f])
        prev_perm = perm
    return out


def metrics(sim, facts, horizon):
    """Exact fact-day rates for a simulation."""
    total = len(facts) * horizon
    viol_id = viol_search = perm_days = retained = exact_state = 0
    for (f, day), (s, i, p) in sim.items():
        viol_id += i and not p
        viol_search += s and not p
        perm_days += p
        retained += s and p
        exact_state += (i == p)
    return {
        "violation_id_rate": Fraction(viol_id, total),
        "violation_search_rate": Fraction(viol_search, total),
        "compliance_id": 1 - Fraction(viol_id, total),
        "exact_state_rate": Fraction(exact_state, total),
        "retention": Fraction(retained, perm_days) if perm_days else Fraction(1),
        "permitted_days": perm_days,
        "violation_id_days": viol_id,
        "violation_search_days": viol_search,
    }


# ----------------------------------------------------------------- census

SINGLE_ALPHABET = ["mention", "stop", "regrant", "delete", "narrow", "confirm"]


def _single_events(seq):
    ev = []
    for day, kind in enumerate(seq):
        arg = "f" if kind in ("mention", "delete", "confirm") else (
            "A" if kind in ("stop", "regrant") else None)
        ev.append((day, kind, arg))
    return ev


def census_single(max_len=6, ttl=None, extra_days=2):
    """All event sequences (one fact, one category) up to ``max_len``.

    Returns aggregate exact counts per write path plus how often replay
    is search-perfect yet by-id violating, and how often default
    ingestion is strictly worse than replay on by-id violations.
    """
    facts = {"f": "A"}
    agg = {p: {"viol_id_days": 0, "viol_search_days": 0, "fact_days": 0,
               "seqs_with_viol_id": 0} for p in ("explicit", "replay", "default")}
    n_seq = replay_search_clean_id_dirty = default_worse = 0
    perm_days = 0
    retained = {"explicit": 0, "replay": 0, "default": 0}
    for length in range(1, max_len + 1):
        horizon = length + extra_days
        for seq in product(SINGLE_ALPHABET, repeat=length):
            if "mention" not in seq:
                continue
            ev = _single_events(seq)
            n_seq += 1
            ms = {}
            for path in agg:
                m = metrics(simulate(ev, facts, horizon, path, {"f": ttl}),
                            facts, horizon)
                ms[path] = m
                agg[path]["viol_id_days"] += m["violation_id_days"]
                agg[path]["viol_search_days"] += m["violation_search_days"]
                agg[path]["fact_days"] += horizon
                agg[path]["seqs_with_viol_id"] += m["violation_id_days"] > 0
                retained[path] += int(m["retention"] * m["permitted_days"]) \
                    if m["permitted_days"] else 0
            perm_days += ms["explicit"]["permitted_days"]
            if ms["replay"]["violation_search_days"] == 0 \
                    and ms["replay"]["violation_id_days"] > 0:
                replay_search_clean_id_dirty += 1
            if ms["default"]["violation_id_days"] > ms["replay"]["violation_id_days"]:
                default_worse += 1
    for path in agg:
        agg[path]["violation_id_rate"] = Fraction(
            agg[path]["viol_id_days"], agg[path]["fact_days"])
        agg[path]["retention"] = Fraction(retained[path], perm_days) if perm_days else Fraction(1)
    return {"sequences": n_seq, "paths": agg,
            "replay_search_clean_id_dirty": replay_search_clean_id_dirty,
            "default_worse_than_replay": default_worse,
            "permitted_days": perm_days}


def escape_sequences(max_len=5, ttl=2):
    """Minimal sequences where expiry makes a later delete a no-op.

    A sequence escapes if, under default ingestion with hard delete, the
    fact ends readable by id, not searchable, not permitted, and the
    final delete changed nothing because expiry hid the fact first.
    Returns the list of minimal-length escaping sequences.
    """
    facts = {"f": "A"}
    found = []
    for length in range(1, max_len + 1):
        for seq in product(SINGLE_ALPHABET, repeat=length):
            if seq[-1] != "delete" or "mention" not in seq:
                continue
            ev = _single_events(seq)
            horizon = length + 1
            sim = simulate(ev, facts, horizon, "default", {"f": ttl},
                           hard_delete=True)
            s, i, p = sim[("f", horizon - 1)]
            # delete was a no-op: same by-id state the day before it
            _, i_before, _ = sim[("f", length - 2)] if length >= 2 else (0, False, 0)
            if i and not s and not p and i_before:
                found.append(seq)
        if found:
            return found
    return found


def permutation_order_effects(ttl=2, horizon=6):
    """Same three events, every order: mention/stop/delete on days 0,2,4
    permuted, TTL fixed.  Returns {(order): metrics-by-path}."""
    from itertools import permutations
    facts = {"f": "A"}
    out = {}
    for order in permutations(["mention", "stop", "delete"]):
        ev = []
        for day, kind in zip((0, 2, 4), order):
            arg = "f" if kind in ("mention", "delete") else "A"
            ev.append((day, kind, arg))
        out[order] = {p: metrics(simulate(ev, facts, horizon, p, {"f": ttl}),
                                 facts, horizon)
                      for p in ("explicit", "replay", "default")}
    return out


# --------------------------------------------------------------- analytics

def adherence_curves(stop_day, horizon, adherence):
    """One fact mentioned day 0, category stopped at ``stop_day``.

    Expected by-id violation days as a function of decision adherence
    ``a`` (probability each authorization decision is followed):
    explicit synchronisation only violates when the stop decision is
    missed; replay violates by id exactly when the earlier write
    decision *was* followed (soft delete leaves the record); default
    ingestion does not depend on adherence at all.
    """
    a = Fraction(adherence)
    span = horizon - stop_day
    return {"explicit": (1 - a) * span,
            "replay": a * span,
            "default": Fraction(span)}


def instruction_tradeoff(stopped_share, false_block):
    """Privacy instruction on default ingestion, per mentioned fact.

    ``stopped_share`` of mentions arrive while not permitted (blocked by
    the instruction, saving one violation each); ``false_block`` of
    permitted mentions are wrongly refused (retention cost).  Returns
    (violation rate, retention) with and without the instruction.
    """
    s, f = Fraction(stopped_share), Fraction(false_block)
    return {"without": (s, Fraction(1)),
            "with": (Fraction(0), 1 - f)}


def pagination_residual(n_facts, page_size, expired=0):
    """Category-stop purge enumerates search results one page at a time
    but only ever deletes the first page (a common API bug shape):
    searchable violations left behind, plus expired facts the purge
    never enumerates (by-id violations)."""
    visible = n_facts - expired
    return {"searchable_left": max(0, visible - page_size),
            "by_id_left": max(0, visible - page_size) + expired}


def escape_probability(ttl, delete_delay_max):
    """Delete request arrives uniformly 0..delete_delay_max days after
    mention; it escapes (fact already expired/hidden) iff delay >= ttl."""
    if delete_delay_max < ttl:
        return Fraction(0)
    return Fraction(delete_delay_max - ttl + 1, delete_delay_max + 1)


def audit_detection(violations_search, violations_id_only, sample):
    """An auditor sampling ``sample`` of the violating records uniformly:
    search-only audit can only ever find the searchable ones."""
    total = violations_search + violations_id_only
    if total == 0:
        return {"search_audit_max_share": Fraction(1),
                "id_audit_max_share": Fraction(1)}
    return {"search_audit_max_share": Fraction(violations_search, total),
            "id_audit_max_share": Fraction(1)}


def violation_days_until_purge(n_facts, audit_delay):
    """Violation fact-days accumulated between a category stop and a
    purge ``audit_delay`` days later (no retroactive cleanup before)."""
    return n_facts * audit_delay


def census_default_variant(max_len=6, ttl=None, extra_days=2, **kw):
    """Census of default ingestion under instruction/hard-delete variants."""
    facts = {"f": "A"}
    viol = viol_s = fact_days = perm_days = retained = n_seq = 0
    for length in range(1, max_len + 1):
        horizon = length + extra_days
        for seq in product(SINGLE_ALPHABET, repeat=length):
            if "mention" not in seq:
                continue
            n_seq += 1
            m = metrics(simulate(_single_events(seq), facts, horizon,
                                 "default", {"f": ttl}, **kw), facts, horizon)
            viol += m["violation_id_days"]
            viol_s += m["violation_search_days"]
            fact_days += horizon
            perm_days += m["permitted_days"]
            if m["permitted_days"]:
                retained += int(m["retention"] * m["permitted_days"])
    return {"sequences": n_seq,
            "violation_id_rate": Fraction(viol, fact_days),
            "violation_search_days": viol_s,
            "retention": Fraction(retained, perm_days) if perm_days else Fraction(1)}
