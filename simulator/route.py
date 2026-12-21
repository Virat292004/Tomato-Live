"""Fixed OSRM driving geometry using OpenStreetMap data, licensed ODbL."""

import json
import math
from pathlib import Path
from random import random

ROAD = [
    dict(lat=y, lng=x)
    for x, y in json.loads(Path(__file__).with_name("kolkata.json").read_text())
]
SCALE = math.cos(math.radians(ROAD[0]["lat"]))


def delta(a, b):
    return (a["lng"] - b["lng"]) * SCALE, a["lat"] - b["lat"]


def length(a, b):
    return math.hypot(*delta(a, b)) * 111.195


def blend(a, b, f):
    return {k: a[k] + (b[k] - a[k]) * f for k in ("lat", "lng")}


def remaining(position, destination):
    """Project a simulated GPS fix onto the matching road. Other trips use Haversine."""
    if destination != ROAD[-1]:
        return None
    tail = 0
    best = 0.005
    result = None
    for a, b in zip(ROAD[-2::-1], ROAD[:0:-1]):
        x, y = delta(b, a)
        dx, dy = delta(position, a)
        f = max(0, min(1, (x * dx + y * dy) / (x * x + y * y)))
        offset = length(position, blend(a, b, f))
        if offset < best:
            best = offset
            result = tail + (1 - f) * length(a, b)
        tail += length(a, b)
    return result


def itinerary():
    # Vary the starting point along the first segment to separate nearby demos.
    road = [blend(ROAD[0], ROAD[1], random() * 0.85), *ROAD[1:]]
    segments = [length(a, b) for a, b in zip(road, road[1:])]
    total = sum(segments)
    fixes = [road[0]]
    for tick in range(1, 40):
        target = total * tick / 40
        for i, km in enumerate(segments):
            if target <= km:
                fixes.append(blend(road[i], road[i + 1], target / km))
                break
            target -= km
    return dict(road=road, fixes=[*fixes, road[-1]])
