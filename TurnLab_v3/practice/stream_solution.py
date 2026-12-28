"""Reference solution for the callback reorder exercise. All times are in ms."""
import heapq


def natural(v):
    return type(v) is int and v >= 0


class CallbackBuffer:
    def __init__(self, lag_ms=20):
        if not natural(lag_ms):
            raise ValueError("invalid lag")
        self.lag = lag_ms
        self.now = -1
        self.seen = {}  # Includes expired records for duplicate/conflict checks.
        self.pending = []
        self.estimate = {"index": 110.0, "scan": 1100.0}

    def tick(self, now, events=()):
        if not natural(now) or now < self.now:
            raise ValueError("invalid processing time")

        # Phase 1: all validation is local, including conflicting IDs in one batch.
        fresh = {}
        duplicates = late = 0
        for record in events:
            if type(record) is not tuple or len(record) != 4:
                raise ValueError("invalid event shape")
            key, kind, start, release = record
            if (not natural(key) or not natural(start) or not natural(release)
                    or type(kind) is not str or kind not in self.estimate
                    or not start <= release <= min(now, 10**15)):
                raise ValueError("invalid event field")
            previous = self.seen.get(key, fresh.get(key))
            if previous is None:
                fresh[key] = record
            elif previous == record:
                duplicates += 1
            else:
                raise ValueError("conflicting id")

        # Phase 2: the new IDs, including late ones, are now durable in this instance.
        self.now = now
        self.seen.update(fresh)
        watermark = now - self.lag
        for key, kind, start, release in fresh.values():
            if release < watermark:
                late += 1
            else:
                heapq.heappush(self.pending, (release, key, kind, start))

        updates = []
        # Same-time ticks can still supply more events exactly at the watermark.
        while self.pending and self.pending[0][0] < watermark:
            release, key, kind, start = heapq.heappop(self.pending)
            gap = release - start
            self.estimate[kind] = max(1.0, 0.8 * self.estimate[kind] + 0.2 * gap)
            updates.append((release, key, kind, gap, self.estimate[kind]))
        return updates, duplicates, late
