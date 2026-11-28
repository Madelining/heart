"""Directed turn graph. Edges retain the intermediate cell of a boost."""
from collections import deque
from time import perf_counter


DIRECTIONS = "URDL"
INF = 255


class TurnGraph:
    def __init__(self, board):
        n = self.n = board.size
        self.cells = n * n
        tiles = board.tiles
        self.delta = (-n, 1, n, -1)
        self.edges = []
        self.mask = (1 << self.cells) - 1
        self.dest = [0] * 4
        self.boost = 0
        for k, tile in enumerate(tiles):
            x, y = k % n, k // n
            boosted = board.move_steps(x, y) == 2
            if boosted:
                self.boost |= 1 << k
            row = []
            for d, (dx, dy) in enumerate(((0, -1), (1, 0), (0, 1), (-1, 0))):
                nx, ny = x + dx, y + dy
                first = ny * n + nx
                if not (0 <= nx < n and 0 <= ny < n) or tiles[first] == "#":
                    row.append(())
                    continue
                self.dest[d] |= 1 << first
                if boosted:
                    nx, ny = nx + dx, ny + dy
                    second = ny * n + nx
                    row.append((first, second) if 0 <= nx < n and 0 <= ny < n and tiles[second] != "#" else ())
                else:
                    row.append((first,))
            self.edges.append(row)
        self.cache = {}

    def _shift(self, bits, d):
        delta = self.delta[d]
        return ((bits << delta) if delta > 0 else (bits >> -delta)) & self.dest[d]

    def arrival(self, start, direction):
        """Earliest turn touching each cell, including a boost's first substep.

        States are (cell, heading). Ignoring trails gives the opponent the benefit
        of any future closure. Parallel bitsets advance all states of one depth.
        """
        key = start * 4 + direction
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        front = [0] * 4
        front[direction] = 1 << start
        seen = front.copy()
        touched = front[direction]
        # Assemble a byte-valued distance field with eight bitplanes so the
        # Python loop scales with graph diameter, rather than reachable cells.
        layers = [0] * 8
        depth = 0
        while any(front) and depth < 100:
            depth += 1
            new = [0] * 4
            contact = 0
            for d in range(4):
                source = front[d] | front[(d + 1) % 4] | front[(d - 1) % 4]
                slow = self._shift(source & ~self.boost, d)
                mid = self._shift(source & self.boost, d)
                fast = self._shift(mid, d)
                contact |= slow | mid | fast
                new[d] = (slow | fast) & ~seen[d]
                seen[d] |= new[d]
            fresh = contact & ~touched
            touched |= fresh
            for bit in range(depth.bit_length()):
                if depth & (1 << bit):
                    layers[bit] |= fresh
            front = new
        size = (self.cells + 7) // 8
        missed = self.mask & ~touched
        planes = [(bits | missed).to_bytes(size, "little") for bits in layers]
        # Each input byte covers eight adjacent cells. Transpose in C using
        # precomputed byte expansions, then combine complete planes as integers.
        packed = 0
        for bit, plane in enumerate(planes):
            expanded = b"".join(EXPAND[value] for value in plane)
            packed |= int.from_bytes(expanded, "little") << bit
        distances = packed.to_bytes(size * 8, "little")[:self.cells]
        if len(self.cache) >= 512:
            self.cache.clear()
        self.cache[key] = distances
        return distances

    def safe_moves(self, game, side, p, heading):
        result = []
        for d, path in enumerate(self.edges[p]):
            if d == (heading ^ 2) or not path:
                continue
            closed = False
            for k in path:
                if game.trail[k] == side and not closed:
                    break
                if game.owner[k] == side:
                    closed = True
            else:
                result.append(d)
        return result

    def route(self, game, side, start, heading, targets, first, limit, deadline):
        """Shortest safe turn sequence to touch a target. Revalidate each turn."""
        if not targets or not first or limit < 1:
            return []
        visited = bytearray(4 * self.cells)
        root = 4 * start + heading
        visited[root] = 1
        parents = {}
        q = deque([(root, 0)])
        owner, trail = game.owner, game.trail
        while q:
            node, depth = q.popleft()
            if depth >= limit:
                break
            if len(parents) % 32 == 0 and perf_counter() >= deadline:
                return []
            p, facing = divmod(node, 4)
            for d in first if depth == 0 else (facing, (facing + 1) % 4, (facing - 1) % 4):
                path = self.edges[p][d]
                if not path:
                    continue
                closed = False
                for k in path:
                    if trail[k] == side and not closed:
                        break
                    closed |= owner[k] == side
                else:
                    end = 4 * path[-1] + d
                    if any(k in targets for k in path):
                        moves = [d]
                        while node != root:
                            moves.append(node % 4)
                            node = parents[node]
                        return moves[::-1]
                    if not visited[end]:
                        visited[end] = 1
                        parents[end] = node
                        q.append((end, depth + 1))
        return []


EXPAND = tuple(bytes((v >> i) & 1 for i in range(8)) for v in range(256))
