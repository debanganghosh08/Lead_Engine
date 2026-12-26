"""Which kind of step to try next. An arm is an action plus where its material came from, for example "visit @ bfpa.co.uk"
or "open profile @ automate-uk.com". Upper-confidence choice: best yield so far, plus a bonus for arms tried little."""
import json
import math
from collections import deque

SLEEP_AFTER, SLEEP_BELOW = 150, 3        # requests in a row, new companies in them


class Arm:
    __slots__ = ("name", "n", "reward", "found", "recent", "state", "why")

    def __init__(self, name, n=0.0, reward=0.0, found=0, recent=(), state="awake", why=""):
        self.name, self.n, self.reward, self.found, self.recent, self.state, self.why = name, n, reward, found, deque(recent, maxlen=SLEEP_AFTER), state, why

    def pay(self, cost, reward, new):
        """`new` = companies nobody had seen before. Duplicates pay nothing."""
        self.n += cost
        self.reward += reward
        self.found += new
        for i in range(max(1, int(cost))):
            self.recent.append(new if i == 0 else 0)
        if self.state == "awake" and len(self.recent) >= SLEEP_AFTER and sum(self.recent) < SLEEP_BELOW:
            self.state, self.why = "asleep", f"{sum(self.recent)} new companies in its last {SLEEP_AFTER} requests"

    def credit(self, reward, new):
        """Pay that arrives later: the hub this arm opened turned out to list companies."""
        self.reward += reward
        self.found += new
        if self.recent:
            self.recent[-1] += new
        if self.state == "asleep" and sum(self.recent) >= SLEEP_BELOW:
            self.state, self.why = "awake", ""

    def close(self, why):
        if self.state != "closed":
            self.state, self.why = "closed", why

    def value(self, total, c=0.35):
        if self.n < 3:
            return 1e6 - self.n
        return min(3.0, self.reward / self.n) + c * math.sqrt(math.log(total + 1) / self.n)

    def row(self):
        return self.name, self.n, self.reward, self.found, json.dumps(list(self.recent)), self.state, self.why
