"""Subprocess worker for the CPU dialogue benchmark. Model settings arrive on stdin."""

import json
import sys
import tracemalloc
from pathlib import Path
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sodeyomi import dialogue, dialogue_model
from sodeyomi.__main__ import dispatch


def with_interactions(base, interactions):
    def weighted(values):
        yield from base(values)
        for (first, second), weight in interactions.items():
            if (value := values[first] * values[second]):
                yield first + "*" + second, value * weight

    return weighted


def peak_rss_kib():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in (
                    "peak_working_set", "working_set", "peak_paged_pool", "paged_pool",
                    "peak_nonpaged_pool", "nonpaged_pool", "pagefile", "peak_pagefile",
                )
            ]

        counters = Counters()
        counters.size = ctypes.sizeof(counters)
        current_process = ctypes.windll.kernel32.GetCurrentProcess
        current_process.restype = wintypes.HANDLE
        get_memory = ctypes.windll.psapi.GetProcessMemoryInfo
        get_memory.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
        if not get_memory(current_process(), ctypes.byref(counters), counters.size):
            raise ctypes.WinError()
        return round(counters.peak_working_set / 1024, 1)
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / 1024 if sys.platform == "darwin" else peak, 1)


def packet(count, contextual):
    topics = ("表面の磨き方", "接着剤の乾燥", "台座の組み方", "木目の合わせ方", "紙の保管",
              "照明の向き", "工具の片付け", "寸法の取り方", "影の出方", "見本のかたち")
    tails = ("どこで見るの", "さっき見かけた", "って書いてあった", "はどれがいい？", "を調べたことある")
    comments = [
        {"text": f"{topics[i % len(topics)]}{tails[(i // len(topics)) % len(tails)]} {i}", "age": i % 45}
        for i in range(count - 1)
    ]
    comments.insert(count // 2, {"text": "荒く削る刃はどれ？", "addressee": "self", "age": 2,
                                 "similarity": 0.80, "turn_similarity": 0.86})
    return {"state": {"topic": "原型の荒削り", "continuing": True, "contextual": contextual,
                      "utterances": ["荒く削る刃と仕上げる刃がある。今は荒く削って形を出す。"]},
            "comments": comments}


def main():
    model = json.load(sys.stdin)
    if model is not None:
        weights, interactions, thresholds = model
        dialogue_model.WEIGHTS = weights
        dialogue_model.THRESHOLDS = tuple(thresholds)
        if interactions:
            dialogue.weighted = with_interactions(dialogue.weighted, {(a, b): w for a, b, w in interactions})
    results = {}
    for count in (30, 512):
        snapshot = packet(count, model is not None)
        for explain in (False, True):
            for _ in range(5):
                dispatch(snapshot, explain=explain)
            times = []
            for _ in range(80):
                start = perf_counter_ns()
                dispatch(snapshot, explain=explain)
                times.append((perf_counter_ns() - start) / 1e6)
            times.sort()
            results[f"{count}_{'describe' if explain else 'decide'}"] = {"p95_ms": round(times[75], 3)}
    # Report process memory before tracing, which itself consumes additional native memory.
    rss = peak_rss_kib()
    for count in (30, 512):
        snapshot = packet(count, model is not None)
        for explain in (False, True):
            tracemalloc.start()
            try:
                dispatch(snapshot, explain=explain)
                _, peak = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            results[f"{count}_{'describe' if explain else 'decide'}"]["python_peak_kib"] = round(peak / 1024, 1)
    print(json.dumps({"python": sys.version.split()[0], "peak_rss_kib": rss, "routes": results}))


if __name__ == "__main__":
    main()
