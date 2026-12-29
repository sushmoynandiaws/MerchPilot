"""Station capacity and clock-hour production from the same shift records."""

from collections import Counter
from datetime import datetime, timedelta
from fractions import Fraction

import industrial
from domain import DHAKA


def balance(plan, stops, skills=None):
    stations = plan.get("stations", [])
    efficiency = Fraction(plan["target_efficiency"]) / 100
    ideal = plan["operators"] * efficiency / Fraction(plan["smv"])
    if not stations:
        return ideal, {
            "stations": [],
            "bottlenecks": [],
            "efficiency": None,
            "suggestion": None,
        }

    smvs = [Fraction(station["smv"]) for station in stations]
    operators = [station["operators"] for station in stations]
    cycles = [smv / count for smv, count in zip(smvs, operators, strict=True)]
    limiting = max(cycles)
    capacity = efficiency / limiting
    stopped = Counter()
    for stop in stops:
        stopped[stop.get("station")] += stop["minutes"]

    # An improving single transfer must go to the unique slowest station.
    slow = [i for i, cycle in enumerate(cycles) if cycle == limiting]
    suggestion = None
    if len(slow) == 1:
        recipient = slow[0]
        best = limiting
        for donor, count in enumerate(operators):
            if donor == recipient or count < 2:
                continue
            eligible = [
                worker
                for worker in stations[donor].get("workers", [])
                if industrial.qualified(skills or {}, worker, stations[recipient])
            ]
            if plan.get("bulletin") and not eligible:
                continue
            after = max(
                smv / (count + (i == recipient) - (i == donor))
                for i, (smv, count) in enumerate(zip(smvs, operators, strict=True))
            )
            if after < best:
                best = after
                suggestion = {
                    "from": stations[donor]["name"],
                    "to": stations[recipient]["name"],
                    "pieces_per_hour": round(float(60 * efficiency / after), 2),
                    **({"worker": eligible[0]} if eligible else {}),
                }
    return capacity, {
        "stations": [
            station
            | {
                "cycle": round(float(cycle), 3),
                "pieces_per_hour": round(float(60 * efficiency / cycle), 2),
                "downtime_minutes": stopped[station["name"]],
            }
            for station, cycle in zip(stations, cycles, strict=True)
        ],
        "bottlenecks": [stations[i]["name"] for i in slow],
        "efficiency": round(float(100 * capacity / ideal), 2),
        "suggestion": suggestion,
    }


def minutes_between(start, end):
    return int((end - start).total_seconds() // 60)


def slots(plan, stops, scans, rate, now):
    start, end = map(datetime.fromisoformat, (plan["start"], plan["end"]))
    downtime = [
        (
            datetime.fromisoformat(stop["start"]),
            datetime.fromisoformat(stop["end"]),
            stop,
        )
        for stop in stops
    ]
    break_minutes = plan["break_minutes"]
    break_start = (
        datetime.fromisoformat(plan["break_start"]) if plan.get("break_start") else None
    )
    break_end = break_start + timedelta(minutes=break_minutes) if break_start else None
    duration = plan["minutes"]
    operating = duration - sum(stop["minutes"] for stop in stops)
    actual = Counter()
    unallocated = 0
    for scan in scans:
        if scan.get("completed_at"):
            stamp = datetime.fromisoformat(scan["completed_at"])
        else:
            stamp = (
                datetime.fromisoformat(scan["at"])
                .astimezone(DHAKA)
                .replace(tzinfo=None)
            )
        if start <= stamp < end:
            actual[stamp.replace(minute=0, second=0, microsecond=0)] += scan["quantity"]
        else:
            unallocated += scan["quantity"]

    def overlap(left, right, period_start, period_end):
        return max(0, minutes_between(max(left, period_start), min(right, period_end)))

    rows = []
    planned_total = adjusted_total = Fraction(0)
    left = start
    while left < end:
        clock_hour = left.replace(minute=0, second=0, microsecond=0)
        right = min(end, clock_hour + timedelta(hours=1))
        elapsed = minutes_between(left, right)
        interrupted = [
            (stop, minutes)
            for begin, finish, stop in downtime
            if (minutes := overlap(left, right, begin, finish))
        ]
        stopped = sum(minutes for _, minutes in interrupted)
        if break_start:
            planned = elapsed - overlap(left, right, break_start, break_end)
            adjusted = planned - stopped
        else:
            # shortcut: distribute un-timed breaks proportionally until a break start is entered.
            planned = Fraction(elapsed * (duration - break_minutes), duration)
            adjusted = (
                Fraction((elapsed - stopped) * (operating - break_minutes), operating)
                if operating
                else 0
            )
        target = int((planned_total + planned) * rate) - int(planned_total * rate)
        adjusted_target = int((adjusted_total + adjusted) * rate) - int(
            adjusted_total * rate
        )
        planned_total += planned
        adjusted_total += adjusted
        pieces = actual[clock_hour]
        status = (
            "Closed" if right <= now else "In progress" if left <= now else "Upcoming"
        )
        rows.append(
            {
                "start": left.isoformat(timespec="minutes"),
                "end": right.isoformat(timespec="minutes"),
                "target": target,
                "adjusted_target": adjusted_target,
                "actual": pieces,
                "variance": pieces - adjusted_target if status == "Closed" else None,
                "downtime_minutes": stopped,
                "downtime_reasons": ", ".join(
                    dict.fromkeys(
                        f"{stop['reason']} ({stop['station']})"
                        if stop.get("station")
                        else stop["reason"]
                        for stop, _ in interrupted
                    )
                ),
                "status": status,
            }
        )
        left = right
    return rows, unallocated
