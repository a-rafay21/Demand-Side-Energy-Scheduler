class MinHeap:
    """Binary min-heap written from scratch (array based).

    Stores (key, item) pairs. Keys are compared with <; a running counter breaks
    ties so items themselves are never compared and equal keys pop in FIFO order.

    push: O(log n)   pop: O(log n)   peek: O(1)   build from n items: O(n log n)
    """

    def __init__(self):
        self._data = []      # list of (key, seq, item)
        self._seq = 0

    def __len__(self):
        return len(self._data)

    def is_empty(self) -> bool:
        return not self._data

    def push(self, key, item) -> None:
        self._data.append((key, self._seq, item))
        self._seq += 1
        self._sift_up(len(self._data) - 1)

    def peek(self):
        if not self._data:
            raise IndexError("peek from empty heap")
        key, _, item = self._data[0]
        return key, item

    def pop(self):
        if not self._data:
            raise IndexError("pop from empty heap")
        top = self._data[0]
        last = self._data.pop()
        if self._data:
            self._data[0] = last
            self._sift_down(0)
        return top[0], top[2]

    def _less(self, i, j) -> bool:
        a, b = self._data[i], self._data[j]
        return (a[0], a[1]) < (b[0], b[1])

    def _sift_up(self, i):
        while i > 0:
            parent = (i - 1) // 2
            if self._less(i, parent):
                self._data[i], self._data[parent] = self._data[parent], self._data[i]
                i = parent
            else:
                break

    def _sift_down(self, i):
        n = len(self._data)
        while True:
            left, right, smallest = 2 * i + 1, 2 * i + 2, i
            if left < n and self._less(left, smallest):
                smallest = left
            if right < n and self._less(right, smallest):
                smallest = right
            if smallest == i:
                break
            self._data[i], self._data[smallest] = self._data[smallest], self._data[i]
            i = smallest
