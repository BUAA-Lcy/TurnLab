"""Reproducible, non-preemptive, single-server trace simulation.

Only the *paused* KV budget is modeled. One separate active workspace is assumed.
All times in the engine are integer microseconds; the exported unit is ms.
"""
import argparse
import heapq
import math
import random
from dataclasses import dataclass, asdict, replace
from statistics import mean

from .common import quantile, read, save

POLICIES = ("drop", "lru", "value", "lru_edf", "value_edf")
PRESETS = ("mixed", "shift", "roomy", "burst")
# Prior duration (ms) and probability of reusable prefix (per mil).
# Frozen across trials. The simulator does not reveal realized outcomes at admission.
PRIOR = {"index": (110, 985), "scan": (1100, 850)}


@dataclass(frozen=True)
class Config:
    seed: int = 7
    count: int = 96
    blocks: int = 288
    page: int = 16
    arrival_ms: int = 120
    preset: str = "mixed"
    us_per_prompt: int = 20
    us_per_output: int = 3000
    start_us: int = 2000

    def __post_init__(self):
        if any(type(v) is not int for k,v in asdict(self).items() if k != "preset"):
            raise ValueError("integer configuration values required")
        if self.preset not in PRESETS:
            raise ValueError("invalid preset")
        if self.count < 1 or self.page < 1 or self.blocks < 0 or self.arrival_ms < 0:
            raise ValueError("count/page must be positive; capacity and arrivals nonnegative")
        if min(self.us_per_output, self.us_per_prompt, self.start_us) <= 0:
            raise ValueError("time parameters must be positive")


@dataclass(frozen=True)
class Task:
    key: int
    arrival: int       # us
    prefix: int        # total positions after first call, including the generated tokens
    first_output: int
    extra: int         # newly appended input tokens, second call
    last_output: int
    kind: str          # visible class of external tool
    gap: int           # us, hidden when making admission choices
    valid: bool        # revealed upon return
    budget: int        # end-to-end deadline relative to arrival (us)


def workload(c, spans=None):
    """Fixed open-loop arrivals; second calls causally follow their first calls.

    shift reassigns the same gaps, giving longest waits to the index group. roomy only alters capacity.
    spans replaces gaps *after* workload generation, preserving the other fields.
    """
    rng = random.Random(c.seed)
    out, t = [], 0
    if spans is not None and c.preset == "shift":
        raise ValueError("shift permutes synthetic gaps and cannot also replay tool spans")
    if spans is not None and not spans:
        raise ValueError("no successful tool observations")
    for i in range(c.count):
        if i:
            dt = int(rng.expovariate(1 / max(c.arrival_ms, 1)) * 1000)
            t += 0 if not c.arrival_ms else dt
        kind = rng.choice(["index", "index", "scan"])
        base = PRIOR[kind][0]
        gap = int(base * rng.uniform(.7, 1.3) * 1000)
        valid = rng.randrange(1000) < PRIOR[kind][1]
        budget = rng.choice([600, 950, 1500]) if kind == "index" else rng.choice([1600, 2100])
        prefix = rng.choice([512, 1024, 1536, 2048, 3072]) + rng.randint(0, 15)
        release = t
        if c.preset == "burst":
            release = (i // 8) * 8 * c.arrival_ms * 1000
        if spans is not None:
            gap = round(spans[i % len(spans)] * 1000)
        out.append(Task(i, release, prefix, rng.randint(6, 14), rng.randint(20, 180),
                        rng.randint(8, 24), kind, gap, valid, budget * 1000))
    if c.preset == "shift" and spans is None:
        gaps = sorted(t.gap for t in out)
        # Same gap multiset, assigned in reverse class order.
        indices = sorted(range(len(out)), key=lambda i: (out[i].kind == "index", out[i].gap))
        for idx, gap in zip(indices, gaps):
            out[idx] = replace(out[idx], gap=gap)
    return out


def spans_from_agent(path, policy):
    rows = read(path)["runs"]
    good = [float(r["tool_span_ms"]) for r in rows if r["policy"] == policy and r["ok"]]
    if not good or not all(math.isfinite(v) and v >= 0 for v in good):
        raise ValueError("need successful nonnegative tool_span_ms values")
    return good


class Pool:
    """Atomic admission of a full candidate. Optionally trim a resident's tail."""
    def __init__(self, capacity, policy, *, trim_tail=False):
        if type(capacity) is not int or capacity < 0 or policy not in ("drop","lru","value"):
            raise ValueError("invalid pool capacity or admission policy")
        self.capacity = capacity
        self.policy = policy
        if type(trim_tail) is not bool:
            raise ValueError("trim_tail must be boolean")
        self.trim_tail = trim_tail
        self.last_trim = None
        self.kinds = {}
        self.items = {}  # request -> (number of pages, value, admission sequence)
        self.serial = self.used = self.peak = self.evicted = 0

    def release(self, key):
        p, _, _ = self.items.pop(key, (0, 0, 0))
        self.kinds.pop(key, None)
        self.used -= p
        return p

    def admit(self, key, pages, kind, *, scores=None):
        self.last_trim = None
        if type(pages) is not int or pages < 0 or key in self.items or kind not in PRIOR:
            raise ValueError("invalid request")
        if self.policy == "drop" or pages == 0 or pages > self.capacity:
            return False, []
        self.serial += 1
        # Linear prefill cost and equal page size make the common savings per
        # page cancel. This score is a heuristic, not a knapsack optimum.
        gap, valid = PRIOR[kind]
        if scores is None:
            score = valid / gap
        else:
            if (self.policy != "value" or set(scores) != set(PRIOR)
                    or not all(math.isfinite(v) and v >= 0 for v in scores.values())):
                raise ValueError("provide nonnegative, finite per-kind value scores")
            # Rank residents and candidate with the SAME snapshot. A rejected
            # plan may refresh derived scores but never removes any pages.
            for other, (n, _, order) in self.items.items():
                self.items[other] = (n, scores[self.kinds[other]], order)
            score = scores[kind]
        victims = []
        needed = self.used + pages - self.capacity
        if needed > 0:
            order = sorted(self.items, key=lambda k: self.items[k][2] if self.policy == "lru"
                           else self.items[k][1:])
            for other in order:
                n, other_score, _ = self.items[other]
                if self.policy != "lru" and other_score > score:
                    return False, []  # plan rejected; have not evicted anyone
                victims.append(other)
                needed -= n
                if needed <= 0:
                    break
        # Commit only after the entire plan succeeds. A negative final deficit
        # means the last victim can keep its first -needed pages, in order.
        if self.trim_tail and victims and needed < 0:
            other = victims.pop()
            n, old_score, age = self.items[other]
            kept = -needed
            self.items[other] = (kept, old_score, age)
            self.used -= n - kept
            self.last_trim = dict(id=other, released=n-kept, remaining=kept)
        for other in victims:
            self.release(other)
        self.evicted += len(victims)
        self.kinds[key] = kind
        self.items[key] = (pages, score, self.serial)
        self.used += pages
        self.peak = max(self.used, self.peak)
        assert 0 <= self.used <= self.capacity
        return True, victims


def simulate(c, tasks, policy, trace=True, *, learner=None, trim_tail=False, trim_at=None):
    """Supply a fresh learner per trial. It receives only released tool events.

    For a single intervention, trim_at=k permits tail trimming on the kth
    first-turn admission attempt only, including rejected attempts in the
    count. All other attempts use whole eviction. Subsequent events still
    follow the normal queue and feedback rules.
    """
    if trim_at is not None and (type(trim_at) is not int or not 1 <= trim_at <= c.count
                                or trim_tail):
        raise ValueError("choose trim_tail or one admission number in 1..count")
    if learner is not None and policy not in ("value", "value_edf"):
        raise ValueError("a learner requires value-based admission")
    tool_start = {}
    if policy not in POLICIES or len(tasks) != c.count:
        raise ValueError("unknown policy or wrong task count")
    by_id = {t.key: t for t in tasks}
    if len(by_id) != c.count:
        raise ValueError("duplicate task key")
    capacity = c.blocks if c.preset != "roomy" else sum(t.prefix // c.page for t in tasks)
    pool = Pool(capacity, policy.removesuffix("_edf"), trim_tail=trim_tail)
    pending, ready = [], []
    attempts = 0
    reasons, rows, calls = {}, [], []
    for t in tasks:
        if type(t.valid) is not bool or any(type(x) is not int for x in
            (t.key,t.arrival,t.prefix,t.first_output,t.extra,t.last_output,t.gap,t.budget)):
            raise ValueError("invalid task type")
        if (t.prefix < t.first_output or min(t.arrival, t.extra, t.gap) < 0 or
            min(t.first_output, t.last_output, t.budget) < 1 or t.kind not in PRIOR):
            raise ValueError("invalid task")
        heapq.heappush(pending, (t.arrival, t.key, 1))

    now, busy, area, max_ready, saved = 0, 0, 0, 0, 0

    def enqueue_due():
        # Existing returns at this exact instant count. A newly created
        # zero-gap return enters only AFTER its own admission.
        while pending and pending[0][0] <= now:
            at, tid, stage = heapq.heappop(pending)
            task = by_id[tid]
            if stage == 2 and learner is not None:
                learner.observe(tid, task.kind, tool_start.pop(tid), at, now)
            priority = task.arrival + task.budget if policy.endswith("_edf") else at
            heapq.heappush(ready, (priority, at, tid, stage))

    while pending or ready:
        if not ready and now < pending[0][0]:
            area += pool.used * (pending[0][0] - now)
            now = pending[0][0]
        enqueue_due()
        max_ready = max(max_ready, len(ready))
        _, release, key, turn = heapq.heappop(ready)
        t = by_id[key]
        start, queue = now, now - release
        hit, victims = 0, []
        if turn == 1:
            prefill, outputs = t.prefix - t.first_output, t.first_output
        else:
            resident = pool.release(key)
            if not t.valid:
                reasons[key] = "invalid"
            else:
                # A KV-only snapshot contains no final logits. With no new input,
                # recompute the last position (round reuse down to a page).
                hit = min(resident, (t.prefix+t.extra-1)//c.page) * c.page
                if hit:
                    reasons[key] = "hit"
                elif resident:
                    reasons[key] = "recompute_last"
            saved += hit
            prefill, outputs = t.prefix - hit + t.extra, t.last_output

        cost = c.start_us + prefill * c.us_per_prompt + outputs * c.us_per_output
        area += pool.used * cost
        busy += cost
        now += cost
        if turn == 1:
            scores = None
            if learner is not None:
                # A tool can finish WHILE the current call is running.
                enqueue_due()
                scores = learner.scores()
                tool_start[key] = now
            attempts += 1
            if trim_at is not None:
                pool.trim_tail = attempts == trim_at
            ok, victims = pool.admit(key, t.prefix // c.page, t.kind, scores=scores)
            for victim in victims:
                reasons[victim] = "evicted"
            reasons[key] = "retained" if ok else "skipped"
            heapq.heappush(pending, (now + t.gap, key, 2))
        else:
            rows.append(dict(id=key, kind=t.kind, finish_ms=now/1000, e2e_ms=(now-t.arrival)/1000,
                             resume_ms=(now-release)/1000, wait_ms=queue/1000, saved_tokens=hit,
                             cache=reasons[key], ontime=now <= t.arrival + t.budget))
        if trace:
            calls.append(dict(id=key, turn=turn, ready_ms=release/1000, start_ms=start/1000,
                              end_ms=now/1000, cached_tokens=hit, prefill=prefill, output=outputs,
                              pool_after=pool.used, outcome=reasons[key], victims=victims))
            if turn == 1 and pool.last_trim is not None:
                calls[-1]["trim"] = pool.last_trim
    assert len(rows) == c.count and pool.used == 0 and not pool.items and not pool.kinds and not tool_start
    span = now - min(t.arrival for t in tasks)
    ontime = sum(r["ontime"] for r in rows)
    stat = dict(n=c.count, hit_rate=sum(r["saved_tokens"] > 0 for r in rows)/c.count,
                saved_tokens=saved, saved_service_ms=saved*c.us_per_prompt/1000,
                p50_ms=quantile([r["e2e_ms"] for r in rows], .5),
                p95_ms=quantile([r["e2e_ms"] for r in rows], .95),
                resume_p95_ms=quantile([r["resume_ms"] for r in rows], .95),
                mean_queue_ms=mean(r["wait_ms"] for r in rows),
                ontime=ontime, ontime_rate=ontime/c.count, goodput=ontime*1_000_000/span,
                peak_blocks=pool.peak, avg_blocks=area/span, capacity=capacity,
                evicted=pool.evicted, max_ready=max_ready, utilization=busy/span, span_ms=span/1000)
    return {"summary": stat, "tasks":sorted(rows, key=lambda r:r["id"]) if trace else [],
            "calls":calls}


def compare(c, policies=POLICIES, spans=None, trace=True):
    tasks = workload(c, spans)
    return {"kind":"sim", "config":asdict(c), "gap_source":"replay" if spans else "synthetic",
            "workload":[asdict(t) for t in tasks] if trace else [],
            "results":{p:simulate(c, tasks, p, trace) for p in policies}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--preset", choices=PRESETS, default="mixed")
    for k in ("seed","page","count","blocks","arrival_ms","us_per_prompt","us_per_output","start_us"):
        p.add_argument("--"+k.replace("_","-"), type=int, default=getattr(Config(), k))
    p.add_argument("--policy", choices=("all", *POLICIES), default="all")
    p.add_argument("--agent", help="agent.json: cyclic replay of successful tool spans")
    p.add_argument("--source-policy", choices=("serial","parallel"), default="parallel")
    p.add_argument("--out",default="runs/sim.json")
    a=p.parse_args()
    if a.agent and a.preset == "shift":
        p.error("shift only applies to synthetic gaps")
    c=Config(**{k:getattr(a,k) for k in Config.__dataclass_fields__})
    doc=compare(c, POLICIES if a.policy=="all" else [a.policy],
                spans_from_agent(a.agent,a.source_policy) if a.agent else None)
    if a.agent:
        doc["source_policy"]=a.source_policy
    save(a.out,doc)
    print(f"{'policy':12} {'hit':>8} {'p95 ms':>10} {'on time':>9} {'good/s':>9} {'peak':>7}")
    for k,d in doc["results"].items():
        s=d["summary"]
        print(f"{k:12} {s['hit_rate']:8.1%} {s['p95_ms']:10.1f} {s['ontime_rate']:9.1%} "
              f"{s['goodput']:9.2f} {s['peak_blocks']:7d}")


if __name__ == "__main__":
    main()

