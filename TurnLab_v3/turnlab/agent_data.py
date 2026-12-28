"""Synthetic, read-only observations. No labels are sent to a planner."""

from dataclasses import dataclass


STAGES = ("queue", "prefill", "tool")
OVERVIEW = (*STAGES, "release")
# Wall-clock sleeps emulate RPC delay, unrelated to the diagnostic metric values.
DELAY_MS = {"queue": 12, "prefill": 20, "tool": 28, "release": 8, "probe": 10}
PROBES = {
    "queue": "pending_requests",
    "prefill": "uncached_prompt_tokens",
    "tool": "rpc_service_ms",
}


@dataclass(frozen=True)
class Window:
    version: int
    # These are paired stage means on a fixed, additive path, not percentiles.
    durations_ms: tuple[int, int, int]
    indicators: tuple[int, int, int]
    release: str


BASE = Window(0, (10, 40, 30), (2, 512, 24), "r13")
QUEUE = Window(1, (85, 47, 32), (19, 530, 25), "r14")
PREFILL = Window(1, (14, 141, 38), (3, 2176, 27), "r13")
TOOL = Window(1, (14, 41, 125), (2, 512, 116), "r13")

SNAPSHOT_ID = {"queue": "A31", "prefill": "K84", "tool": "M12", "revision": "R57"}
CASES = {
    "queue": (QUEUE,),
    "prefill": (PREFILL,),
    "tool": (TOOL,),
    "revision": (QUEUE, Window(2, PREFILL.durations_ms, PREFILL.indicators, "r14")),
}
# Kept separate from the planner to expose changes in end-to-end accuracy.
EXPECTED = {"queue": "queue", "prefill": "prefill", "tool": "tool", "revision": "prefill"}


def record(case: str, window: Window, name: str) -> dict:
    """Get an immutable window's observation, tagged with its version and source."""
    row = {"id": f"{SNAPSHOT_ID[case]}/v{window.version}/{name}", "version": window.version}
    if name == "release":
        return row | {"metric": "release", "before": BASE.release, "now": window.release}
    if name in STAGES:
        i = STAGES.index(name)
        return row | {"metric": f"{name}_ms", "before": BASE.durations_ms[i],
                      "now": window.durations_ms[i]}
    if name.startswith("probe/"):
        stage = name.split("/", 1)[1]
        i = STAGES.index(stage)
        return row | {"metric": PROBES[stage], "before": BASE.indicators[i],
                      "now": window.indicators[i]}
    raise KeyError(name)
