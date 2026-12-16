"""Fastest multi-source shortest paths for up to 32 road maps.

Contract (from the brief): the run reads the single ``.in`` file in
``$MAKEFUN_INPUT_DIR`` (default ``/input``) and writes one
``"<reachable> <distance-sum>"`` line per map, in input order, to the
matching ``.out`` file in ``$MAKEFUN_OUTPUT_DIR`` (default ``/output``).
Standard input is empty and standard output is not read, so answers go
to the file only.  Each map has 1..5000 nodes, 0..25000 one-way roads
of length 0..1,000,000, and 1..10 distinct dispatch hubs; a hub is
reachable at distance 0, parallel roads and self-loops may occur, and
distances/sums need exact Python integers (they pass 2**32 / 10**13).

Why it is fast, standard library only:

- Bulk parsing: one ``bytes.split()`` plus ``map(int, ...)`` over the
  whole file beats line-by-line reading, and strided slices split the
  flat integer list into road starts / targets / lengths in C.
- Roads are packed into single ints (``target << 20 | length``; the
  length bound 10**6 < 2**20 makes the packing lossless) in per-node
  adjacency lists, so relaxing a road is one shift and one mask.
- Heap entries are packed ints too (``distance << 13 | node``; node
  ids stay below 5000 < 8192), pushed and popped through CPython's C
  accelerator ``_heapq`` so the pure-Python ``heapq`` module never has
  to be compiled on a read-only filesystem.
- When every road in a map is short (max length <= 16), Dial's
  algorithm with a circular bucket queue of ``max_length + 1`` buckets
  replaces the heap: queued distances span at most the longest road,
  so that many buckets always suffice, zero-length roads included.
- The reachable count and distance sum accumulate as nodes settle
  (a stale queue entry whose distance no longer matches is skipped,
  never counted twice), and the search stops as soon as every node
  has settled instead of draining stale entries.
"""

from os import environ, listdir, makedirs

try:
    from _heapq import heappop, heappush
except ImportError:  # pragma: no cover - CPython always ships _heapq
    from heapq import heappop, heappush

INF = 10 ** 18  # above any real distance: 4999 roads * 10**6 < 5*10**9
WMASK = (1 << 20) - 1  # road-length field of a packed road
NMASK = (1 << 13) - 1  # node field of a packed heap entry


def main():
    in_dir = environ.get("MAKEFUN_INPUT_DIR") or "/input"
    out_dir = environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    names = [n for n in listdir(in_dir) if n.endswith(".in")]
    name = sorted(names)[0] if names else sorted(listdir(in_dir))[0]

    with open(in_dir + "/" + name, "rb") as fh:
        nums = list(map(int, fh.read().split()))

    lines = []
    i = 1
    for _ in range(nums[0]):
        n, m, s = nums[i], nums[i + 1], nums[i + 2]
        i += 3
        hubs = nums[i:i + s]
        i += s
        end = i + 3 * m
        weights = nums[i + 2:end:3]
        adj = [[] for _ in range(n)]
        # Bind each adjacency list's append once: building the graph is
        # the hottest Python-level loop on dense maps, and this skips
        # an attribute lookup for every single road.
        appends = [edges.append for edges in adj]
        for u, v, w in zip(nums[i:end:3], nums[i + 1:end:3], weights):
            appends[u]((v << 20) | w)
        i = end

        dist = [INF] * n
        count = 0
        total = 0
        max_w = max(weights) if m else 0
        if max_w <= 16:
            # Dial's algorithm: every queued distance lies within
            # max_w of the distance being settled, so a circular
            # array of max_w + 1 buckets holds them all.  ``pending``
            # counts live plus stale bucket entries; the loop ends
            # when it reaches zero or every node has settled.
            width = max_w + 1
            buckets = [[] for _ in range(width)]
            # Same trick as the adjacency build: bind each bucket's
            # append once, since relaxing a short road enqueues its
            # target and that happens once per improvement.
            bapp = [bucket.append for bucket in buckets]
            for h in hubs:
                dist[h] = 0
                bapp[0](h)
            pending = s
            d = 0
            bi = 0
            while pending:
                bucket = buckets[bi]
                while bucket:
                    u = bucket.pop()
                    pending -= 1
                    if dist[u] != d:
                        continue  # stale entry, superseded by a shorter path
                    count += 1
                    total += d
                    if count == n:
                        # All settled: leftover stale entries cannot
                        # change the answer, so do not drain them.
                        pending = 0
                        break
                    for e in adj[u]:
                        v = e >> 20
                        w = e & WMASK
                        nd = d + w
                        if nd < dist[v]:
                            dist[v] = nd
                            nb = bi + w
                            if nb >= width:
                                nb -= width
                            bapp[nb](v)
                            pending += 1
                d += 1
                bi += 1
                if bi == width:
                    bi = 0
        else:
            # Packed heap entries: at distance 0 an entry is just the
            # node id, so the sorted hub list is already a valid heap.
            heap = sorted(hubs)
            for h in hubs:
                dist[h] = 0
            pop = heappop
            push = heappush
            while heap:
                p = pop(heap)
                d = p >> 13
                u = p & NMASK
                if d != dist[u]:
                    continue  # outdated entry; u settled shorter already
                count += 1
                total += d
                if count == n:
                    break
                for e in adj[u]:
                    v = e >> 20
                    nd = d + (e & WMASK)
                    if nd < dist[v]:
                        dist[v] = nd
                        push(heap, (nd << 13) | v)
        lines.append(f"{count} {total}")

    makedirs(out_dir, exist_ok=True)
    out_name = name[:-3] + ".out" if name.endswith(".in") else name + ".out"
    with open(out_dir + "/" + out_name, "w") as fh:
        fh.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
