"""Discrete-event FIFO flow. Each run owns its calendars, servers and jobs."""

from bisect import bisect_left, bisect_right
from collections import deque
from fractions import Fraction
from heapq import heappop, heappush
from itertools import pairwise

from .machine import exact, schedule_changes


def _check(condition, reason):
    # Model invariants must still run under python -O.
    if not condition:
        raise RuntimeError(reason)


class Calendar:
    """Integrated service potential of one continuously occupied server.

    Its inverse gives the *first* instant at which a job has earned one unit.
    Downtime forms a plateau. The left edge counts as a valid completion.
    """

    def __init__(self, machine, horizon):
        self.base = exact(machine.process_time)
        self.down = {t for t in machine.downtime_minutes if t < horizon}
        changes = schedule_changes(self.base, machine.process_time_schedule)
        boundaries = {t for t in changes if t < horizon} | {0, horizon}
        boundaries.update(self.down)
        boundaries.update(t + 1 for t in self.down)
        self.times = sorted(boundaries)
        self.constant = not self.down and not machine.process_time_schedule

        self.durations = []
        self.credit = [0]
        duration = self.base
        for start, end in pairwise(self.times):
            duration = changes.get(start, duration)
            self.durations.append(duration)
            gain = 0 if start in self.down else Fraction(end - start, duration)
            self.credit.append(self.credit[-1] + gain)

    def earned(self, time):
        i = bisect_right(self.times, time) - 1
        if time == self.times[i] or self.times[i] in self.down:
            return self.credit[i]
        return self.credit[i] + Fraction(time - self.times[i], self.durations[i])

    def finish_time(self, start):
        if self.constant:
            return start + self.base
        target = self.earned(start) + 1
        if target > self.credit[-1]:
            return None
        i = bisect_left(self.credit, target) - 1
        return self.times[i] + (target - self.credit[i]) * self.durations[i]

    def full_service(self, start, end):
        if self.constant:
            return end - start == self.base
        return self.earned(end) - self.earned(start) == 1


class Station:
    def __init__(self, machine, minutes, index):
        self.index = index
        self.name = machine.name
        self.calendar = Calendar(machine, minutes)
        self.waiting = deque()
        self.peak = 0
        self.free = list(range(1, machine.parallel_units + 1))  # Already a min-heap
        self.busy = {}

    def enqueue(self, job, now):
        steps = job["steps"]
        _check(len(steps) == self.index, "duplicate or missing station visit")
        _check(now == (steps[-1]["finish"] if steps else job["release"]), "bad transfer")
        steps.append(
            {"station": self.name, "ready": now, "server": None, "start": None, "finish": None}
        )
        self.waiting.append(job)

    def dispatch(self, now, horizon, events):
        if now < horizon and int(now) not in self.calendar.down:
            while self.waiting and self.free:
                server = heappop(self.free)
                job = self.waiting.popleft()
                step = job["steps"][-1]
                _check(step["ready"] <= now, "negative queue wait")
                _check(step["start"] is None and server not in self.busy, "double booking")
                step.update(start=now, server=server)
                self.busy[server] = job
                finish = self.calendar.finish_time(now)
                if finish is not None and finish <= horizon:
                    heappush(events, (finish, self.index, server))
        self.peak = max(self.peak, len(self.waiting))

    def complete(self, server, now):
        job = self.busy.pop(server)
        step = job["steps"][-1]
        _check(step["server"] == server and step["finish"] is None, "invalid server")
        _check(self.calendar.full_service(step["start"], now), "unearned completion")
        step["finish"] = now
        heappush(self.free, server)
        return job


def simulate(line, minutes, batches, rates=None, history=True):
    """Run a prevalidated map of release time to ordered (order_id, quantity) batches."""
    stations = [Station(m, minutes, i) for i, m in enumerate(line.machines)]
    boundaries = set(batches)
    for station in stations:
        boundaries.update(station.calendar.times)
    if history:
        boundaries.update(range(minutes))

    events = []
    jobs = []
    released = completed = 0
    arrivals, queues, in_service, completions = [], [], [], []

    def advance(now):
        nonlocal released, completed
        # The heap orders simultaneous transfers by upstream station, then server.
        while events and events[0][0] == now:
            _, index, server = heappop(events)
            job = stations[index].complete(server, now)
            if index + 1 < len(stations):
                stations[index + 1].enqueue(job, now)
            else:
                job["finish"] = now
                completed += 1

        for order, quantity in batches.get(now, ()):
            for unit in range(1, quantity + 1):
                job = {
                    "id": f"{order}-{unit}",
                    "order_id": order,
                    "release": now,
                    "finish": None,
                    "steps": [],
                }
                stations[0].enqueue(job, now)
                if rates is None:
                    jobs.append(job)
            released += quantity

        for station in stations:
            station.dispatch(now, minutes, events)
        wip = sum(len(s.waiting) + len(s.busy) for s in stations)
        _check(released == wip + completed, "unit conservation failed")

    def snapshot(minute):
        previous = arrivals[-1]["cumulative_arrivals"] if arrivals else 0
        count = released - previous
        arrivals.append(
            {
                "minute": minute,
                "arrivals": rates[minute] if rates is not None else count,
                "released": count,
                "cumulative_arrivals": released,
            }
        )
        queues.append({"minute": minute, **{s.name: len(s.waiting) for s in stations}})
        in_service.append({"minute": minute, **{s.name: len(s.busy) for s in stations}})
        completions.append({"minute": minute, "completed": completed})

    for time in sorted(boundaries):
        while events and events[0][0] < time:
            advance(events[0][0])
        if history and 0 < time < minutes and time == int(time):
            snapshot(int(time) - 1)
        advance(time)
    if history and minutes:
        snapshot(minutes - 1)
    _check(released == sum(q for group in batches.values() for _, q in group), "lost release")

    metrics = {
        "completed": completed,
        "arrivals": released,
        "final_queue_lengths": {s.name: len(s.waiting) for s in stations},
        "max_queue_lengths": {s.name: s.peak for s in stations},
        "in_service": {s.name: len(s.busy) for s in stations},
        "total_wip": released - completed,
        "downtime_events": {s.name: len(s.calendar.down) for s in stations},
        "queue_history": queues,
        "in_service_history": in_service,
        "completed_history": completions,
        "arrival_history": arrivals,
    }
    if rates is None:
        metrics["jobs"] = jobs
    return metrics
