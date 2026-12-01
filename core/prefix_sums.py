from typing import Sequence


class PrefixSum:
    """Prefix sums over a fixed array.

    Build: O(n).  range_sum(lo, hi) = sum of values[lo:hi] in O(1), so the cost of
    every candidate job window can be read in constant time instead of O(duration).
    """

    def __init__(self, values: Sequence[float]):
        self._prefix = [0.0] * (len(values) + 1)
        for i, v in enumerate(values):
            self._prefix[i + 1] = self._prefix[i] + v
        self.n = len(values)

    def range_sum(self, lo: int, hi: int) -> float:
        """Sum of values[lo:hi] (hi exclusive)."""
        if lo < 0 or hi > self.n or lo > hi:
            raise IndexError(f"bad range [{lo}, {hi}) for length {self.n}")
        return self._prefix[hi] - self._prefix[lo]
