"""Concurrent-user load test against a running API (start it with RATE_LIMITS=false and a scratch DATABASE_URL).

Each virtual user signs up, then repeats a citizen session: feed, climate summary, notifications, like, comment,
and every 5th round a text complaint (analyse + submit). Reports p50/p95/max latency and errors per endpoint.
Usage: python scripts/loadtest.py --base http://127.0.0.1:8010/api/v1 --users 25 --rounds 6
"""
import argparse
import asyncio
import json
import random
import statistics
import time
import uuid
from collections import defaultdict

import httpx

COMPLAINTS = ["Street light not working near the bus stop, Kukatpally", "मुख्य सड़क पर बड़ा गड्ढा है, LB Nagar",
              "Gali mein naali jaam hai, paani bhar gaya, Malakpet", "Garbage not collected for 3 days near the park, Ameerpet"]


async def user(base, rounds, lat, err, kinds, rng):
    async with httpx.AsyncClient(base_url=base, timeout=60) as c:
        async def call(name, method, url, **kw):
            t = time.perf_counter()
            try:
                r = await c.request(method, url, **kw)
                ok = r.status_code < 400
            except httpx.HTTPError as e:
                r, ok, kinds[f"{name}:{type(e).__name__}"] = None, False, kinds[f"{name}:{type(e).__name__}"] + 1
            lat[name].append(time.perf_counter() - t)
            if not ok:
                err[name] += 1
                if r is not None:
                    kinds[f"{name}:{r.status_code}"] += 1
            return r if ok else None

        name = "lt" + uuid.uuid4().hex[:10]
        if not await call("signup", "POST", "/auth/signup", json={"username": name, "password": "Load@12345", "name": "Load"}):
            return
        for i in range(rounds):
            feed = await call("feed", "GET", "/posts", params={"filter": "all"})
            await call("climate", "GET", "/climate/summary")
            await call("inbox", "GET", "/notifications")
            items = (feed.json().get("items") if feed else None) or []
            if items:
                pid = rng.choice(items)["id"]
                await call("like", "POST", f"/posts/{pid}/like")
                await call("comment", "POST", f"/posts/{pid}/comments", json={"text": "Same problem on our street too."})
            if i % 5 == 0:
                a = await call("analyze", "POST", "/grievances/analyze", json={"text": rng.choice(COMPLAINTS), "ui_lang": "en"})
                if a:
                    await call("submit", "POST", "/grievances", json={"draft": a.json(), "media_ids": [], "is_anonymous": False,
                                                                       "is_private": False})


async def run(base, users, rounds):
    lat, err, kinds = defaultdict(list), defaultdict(int), defaultdict(int)
    t0 = time.perf_counter()
    await asyncio.gather(*(user(base, rounds, lat, err, kinds, random.Random(k)) for k in range(users)))
    wall = time.perf_counter() - t0
    q = lambda xs, p: sorted(xs)[min(len(xs) - 1, int(p * len(xs)))]
    rep = {"users": users, "rounds": rounds, "wall_s": round(wall, 1), "requests": sum(map(len, lat.values())),
           "req_per_s": round(sum(map(len, lat.values())) / wall, 1), "error_kinds": dict(kinds), "endpoints": {}}
    for k, xs in sorted(lat.items()):
        rep["endpoints"][k] = {"n": len(xs), "errors": err[k], "p50_ms": round(statistics.median(xs) * 1000),
                               "p95_ms": round(q(xs, 0.95) * 1000), "max_ms": round(max(xs) * 1000)}
    return rep


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8010/api/v1")
    ap.add_argument("--users", type=int, nargs="+", default=[10, 25, 50])
    ap.add_argument("--rounds", type=int, default=6)
    a = ap.parse_args()
    print(json.dumps([asyncio.run(run(a.base, u, a.rounds)) for u in a.users], indent=1))
