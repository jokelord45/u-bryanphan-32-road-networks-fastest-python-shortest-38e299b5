"""Fastest multi-source shortest paths for up to 32 road maps.

Reads the single input file from $MAKEFUN_INPUT_DIR (default /input) and
writes one "<reachable> <distance-sum>" line per map to the matching .out
file in $MAKEFUN_OUTPUT_DIR (default /output).

Speed choices, all standard library only:
- Bulk parsing: one bytes.split() + map(int, ...) over the whole file.
- Roads packed into single ints (target << 20 | length; length <= 10^6
  < 2^20) in per-node adjacency lists, built from strided slices.
- Heap entries packed into single ints (distance << 13 | node; node
  < 5000 < 8192), pushed/popped through the C accelerator _heapq,
  avoiding the pure-Python heapq module's compile time.
- When every road in a map is short (max length <= 16), a Dial bucket
  queue (circular, max-length + 1 buckets) replaces the heap.
- Reachable count and distance sum are accumulated as nodes settle,
  with an early exit once every node has settled.
"""

from os import environ, listdir, makedirs

try:
    from _heapq import heappop, heappush
except ImportError:  # pragma: no cover - CPython always ships _heapq
    from heapq import heappop, heappush


def main():
    in_dir = environ.get("MAKEFUN_INPUT_DIR") or "/input"
    out_dir = environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    names = [n for n in listdir(in_dir) if n.endswith(".in")]
    name = sorted(names)[0] if names else sorted(listdir(in_dir))[0]

    with open(in_dir + "/" + name, "rb") as fh:
        nums = list(map(int, fh.read().split()))

    out = []
    i = 1
    for _ in range(nums[0]):
        n, m, s = nums[i], nums[i + 1], nums[i + 2]
        i += 3
        hubs = nums[i:i + s]
        i += s
        end = i + 3 * m
        weights = nums[i + 2:end:3]
        adj = [[] for _ in range(n)]
        # Bind each list's append once: the build loop is the hottest
        # Python-level loop on dense maps, and this skips an attribute
        # lookup per road.
        appends = [edges.append for edges in adj]
        for u, v, w in zip(nums[i:end:3], nums[i + 1:end:3], weights):
            appends[u]((v << 20) | w)
        i = end

        dist = [10 ** 18] * n
        count = 0
        total = 0
        max_w = max(weights) if m else 0
        if max_w <= 16:
            # Dial's algorithm: queued distances span at most max_w,
            # so max_w + 1 circular buckets suffice.
            width = max_w + 1
            buckets = [[] for _ in range(width)]
            for h in hubs:
                dist[h] = 0
                buckets[0].append(h)
            pending = s
            d = 0
            bi = 0
            while pending:
                bucket = buckets[bi]
                while bucket:
                    u = bucket.pop()
                    pending -= 1
                    if dist[u] != d:
                        continue
                    count += 1
                    total += d
                    if count == n:
                        # Every node settled: stale bucket entries left
                        # behind cannot change the answer, so stop
                        # instead of draining them distance by distance.
                        pending = 0
                        break
                    for e in adj[u]:
                        v = e >> 20
                        w = e & 1048575
                        nd = d + w
                        if nd < dist[v]:
                            dist[v] = nd
                            nb = bi + w
                            if nb >= width:
                                nb -= width
                            buckets[nb].append(v)
                            pending += 1
                d += 1
                bi += 1
                if bi == width:
                    bi = 0
        else:
            heap = sorted(hubs)  # distance 0 packed: entry == node id
            for h in hubs:
                dist[h] = 0
            pop = heappop
            push = heappush
            while heap:
                p = pop(heap)
                d = p >> 13
                u = p & 8191
                if d != dist[u]:
                    continue
                count += 1
                total += d
                if count == n:
                    break
                for e in adj[u]:
                    v = e >> 20
                    nd = d + (e & 1048575)
                    if nd < dist[v]:
                        dist[v] = nd
                        push(heap, (nd << 13) | v)
        out.append(f"{count} {total}")

    makedirs(out_dir, exist_ok=True)
    out_name = name[:-3] + ".out" if name.endswith(".in") else name + ".out"
    with open(out_dir + "/" + out_name, "w") as fh:
        fh.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
