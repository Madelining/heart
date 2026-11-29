"""Search for a profitable excursion between two points of owned territory.

Each path is expressed in judge turns. The outward search has two steering
waypoints. A distance field routes the return around defects and the proposed
trail. A bit-parallel exterior flood scores the resulting irregular polygon.
"""
from collections import deque
import os
from time import perf_counter


DIRECTIONS = 'URDL'
OFFSETS = ((0, -1), (1, 0), (0, 1), (-1, 0))
# Prefer middle-sized excursions first, so even a short budget compares shapes.
LENGTHS = ((6, 8), (9, 11), (4, 5), (12, 13), (3, 3), (7, 12),
           (11, 6), (14, 17), (2, 6), (5, 9), (16, 9), (8, 16),
           (9, 4), (18, 19), (3, 12), (12, 3), (2, 2), (6, 19))
# Optional parallel arms broaden the contour family while keeping every move a
# referee turn (including both substeps of a boost).
THIRD_LENGTHS = (4, 8, 12)
FOURTH_LENGTHS = (4, 8)


class Planner:
    def __init__(self, board, seat):
        self.side = seat
        self.symmetry = os.environ.get("TEAM121_SYMMETRY", "1") != "0"
        self.multi_arm = os.environ.get("TEAM121_MULTI_ARM", "1") != "0"
        self.control = os.environ.get("TEAM121_CONTROL", "off")
        if self.control not in ("off", "retain", "raid"):
            self.control = "off"
        try:
            self.baseline_share = float(os.environ.get("TEAM121_BASELINE_SHARE", "0.62"))
        except ValueError:
            self.baseline_share = 0.62
        self.baseline_share = min(1.0, max(0.5, self.baseline_share))
        try:
            self.max_departures = max(1, min(24, int(os.environ.get("TEAM121_MAX_DEPARTURES", "10"))))
        except ValueError:
            self.max_departures = 10
        try:
            self.extension_fronts = max(1, min(10, int(os.environ.get("TEAM121_EXTENSION_FRONTS", "4"))))
        except ValueError:
            self.extension_fronts = 4
        self.adaptive = os.environ.get("TEAM121_ADAPTIVE", "0") == "1"
        tiles = board.tiles
        defects = tiles.count('#')
        self.stars = tiles.count('*')
        square_blocks = sum(
            tiles[y * board.size + x] == '#'
            and tiles[y * board.size + x + 1] == '#'
            and tiles[(y + 1) * board.size + x] == '#'
            and tiles[(y + 1) * board.size + x + 1] == '#'
            for y in range(board.size - 1)
            for x in range(board.size - 1)
        )
        self.blockiness = square_blocks / max(1, defects)
        self.adaptive_trigger = (
            self.adaptive
            and self.blockiness >= 0.15
            and (defects >= 120 or self.stars >= 32)
        )
        # Dense square-block maps favor the original two-arm search; keep the
        # multi-arm planner on line/open maps where it has shown better upside.
        if self.adaptive_trigger:
            self.multi_arm = False
            self.baseline_share = 1.0
        self.n = n = board.size
        self.cells = n * n
        self.bits = bits = tuple(1 << k for k in range(self.cells))
        self.full = (1 << self.cells) - 1
        self.left = sum(bits[k] for k in range(0, self.cells, n))
        self.right = self.left << (n - 1)
        row = (1 << n) - 1
        self.frame = self.left | self.right | row | (row << (self.cells - n))
        self.stars = sum(bits[k] for k, tile in enumerate(board.tiles) if tile == '*')
        self.capturable = sum(bits[k] for k, tile in enumerate(board.tiles)
                              if tile != '#' and board.base[k] < 0)
        self.base = tuple(sum(bits[k] for k, s in enumerate(board.base) if s == side)
                          for side in range(2))
        self.enemy_base = tuple(board.calib[1 - seat])
        self.home_base = tuple(board.calib[seat])
        self.forward_sign = -1 if seat == 0 else 1
        self.right_sign = 1 if seat == 0 else -1
        self.steps = []
        self.near = []
        for k in range(self.cells):
            x, y = k % n, k // n
            speed = board.move_steps(x, y)
            actions = []
            neighbors = []
            for dx, dy in OFFSETS:
                nx, ny = x + dx, y + dy
                if not (0 <= nx < n and 0 <= ny < n) or board.tiles[ny*n + nx] == '#':
                    actions.append(None)
                    continue
                first = ny*n + nx
                neighbors.append(first)
                tx, ty = x + speed*dx, y + speed*dy
                if not (0 <= tx < n and 0 <= ty < n) or board.tiles[ty*n + tx] == '#':
                    actions.append(None)
                    continue
                last = ty*n + tx
                actions.append((first, last, bits[first] | bits[last]))
            self.steps.append(tuple(actions))
            self.near.append(tuple(neighbors))

    def _flood_claim(self, own, path):
        free = self.full ^ (own | path)
        outside = self.frame & free
        left_ok, right_ok, n = self.full ^ self.left, self.full ^ self.right, self.n
        while True:
            expanded = outside | (free & ((outside << n) | (outside >> n) |
                         ((outside << 1) & left_ok) | ((outside >> 1) & right_ok)))
            if expanded == outside:
                return self.capturable & ~(outside | own)
            outside = expanded

    def _score(self, owner, side):
        # Shift with row masking; a missing neighbor beyond the board is exposed.
        work = owner & ~self.base[side]
        edges = ((work & ~(owner << self.n)).bit_count() + (work & ~(owner >> self.n)).bit_count()
                 + (work & ~((owner << 1) & ~self.left)).bit_count()
                 + (work & ~((owner >> 1) & ~self.right)).bit_count())
        return owner.bit_count() + 2 * (owner & self.stars).bit_count() - edges // 3

    def _dilate(self, bits, radius):
        """Four-neighbor geometric proximity, clipped at board edges."""
        for _ in range(radius):
            bits |= (((bits << 1) & ~self.left) | ((bits >> 1) & ~self.right)
                     | (bits << self.n) | (bits >> self.n)) & self.full
        return bits

    def _control_value(self, claim, enemy, enemy_front, danger, progress):
        """Rank strategic ownership separately from immediate referee score.

        Neutral ground that is both near existing enemy territory and within
        enemy reach is easier to contest. Taking enemy ground denies it points.
        Do not mistake this heuristic for a guaranteed future capture.
        """
        vulnerable = claim & ~enemy & enemy_front & danger
        stolen = claim & enemy
        def weighted(bits):
            return bits.bit_count() + 2 * (bits & self.stars).bit_count()
        if self.control == "retain":
            return 0.30 * weighted(stolen) - 0.55 * weighted(vulnerable) * (1 - 0.6 * progress)
        if self.control == "raid":
            return (0.25 + 0.65 * progress) * weighted(stolen) - 0.15 * weighted(vulnerable) * (1 - progress)
        return 0.0

    def _home_field(self, owner):
        side = self.side
        distance = [127] * self.cells
        queue = deque()
        for k, side_at in enumerate(owner):
            if side_at == side:
                distance[k] = 0
                if any(owner[j] != side for j in self.near[k]):
                    queue.append(k)
        while queue:
            k = queue.popleft()
            nd = distance[k] + 1
            for j in self.near[k]:
                if distance[j] == 127:
                    distance[j] = nd
                    queue.append(j)
        return distance

    def _departures(self, game, here, heading, reach, deadline):
        owner, side, n = game.owner, self.side, self.n
        # The state must include heading: two arrivals at the same owned
        # cell can have different legal exits because an immediate reversal
        # is forbidden by the referee.
        root = (here, heading)
        queue = deque([(here, heading, 0)])
        parents = {root: None}
        candidates = []
        while queue:
            k, facing, transit = queue.popleft()
            state = (k, facing)
            if len(parents) % 32 == 0 and perf_counter() >= deadline:
                break
            directions = ((facing, (facing + 1) % 4, (facing - 1) % 4)
                          if self.symmetry else range(4))
            for direction in directions:
                step = self.steps[k][direction]
                if direction == (facing ^ 2) or step is None:
                    continue
                first, end, mask = step
                if owner[first] == side and owner[end] == side:
                    next_state = (end, direction)
                    if next_state not in parents and transit < 26:
                        parents[next_state] = (state, direction)
                        queue.append((end, direction, transit + 1))
                    continue
                if owner[first] != side and owner[end] == side:
                    # A one-cell boost crossing is a real, already closed strip.
                    pass
                ex, ey = end % n, end // n
                dx, dy = OFFSETS[direction]
                potential = 0
                for forward, lateral in ((2,0), (5,0), (4,4), (4,-4), (8,3), (8,-3)):
                    x = ex + forward*dx - lateral*dy
                    y = ey + forward*dy + lateral*dx
                    if 0 <= x < n and 0 <= y < n:
                        idx = y*n + x
                        if self.bits[idx] & self.capturable and owner[idx] != side:
                            potential += 2 + 3 * (owner[idx] == 1-side) + (game.map.tiles[idx] == '*')
                forward_distance = abs(ex - self.enemy_base[0]) + abs(ey - self.enemy_base[1])
                merit = (potential - .58*transit + .16*min(reach[end], 30)
                         - .11*forward_distance - 1.3*max(0, 7 - reach[end]))
                candidates.append((merit, k, direction, facing, transit))
        if self.symmetry:
            cx, cy = self.home_base
            def departure_order(candidate):
                merit, k, direction, facing, transit = candidate
                x, y = k % n, k // n
                forward = (y - cy) * self.forward_sign
                lateral = (x - cx) * self.right_sign
                return (-merit, -forward, -lateral,
                        (direction - heading) % 4,
                        (facing - heading) % 4, transit)
            candidates.sort(key=departure_order)
        else:
            candidates.sort(reverse=True)
        # Preserve distinct departure fronts and orientations within the work cap.
        selected = []
        for merit, k, direction, facing, transit in candidates:
            x, y = k % n, k // n
            if any(direction == d and abs(x - j%n) + abs(y - j//n) < 7
                   for j, d, _, _ in selected):
                continue
            selected.append((k, direction, facing, transit))
            if len(selected) == self.max_departures:
                break
        starts = []
        for k, direction, facing, transit in selected:
            route = []
            state = (k, facing)
            while parents[state] is not None:
                previous, move = parents[state]
                route.append(move)
                state = previous
            starts.append((k, direction, tuple(reversed(route))))
        return starts

    def _outward(self, game, start, direction, length, own, reach, initial):
        k, actions, ribbon, eta, closed = initial
        if closed:
            return initial
        for _ in range(length):
            step = self.steps[k][direction]
            if step is None:
                break
            first, end, mask = step
            if mask & ribbon:
                break
            exposed = mask & ~own
            # The departure may cross owned cells before laying the first piece.
            if ribbon and self.bits[first] & own or ((ribbon | exposed) and self.bits[end] & own):
                actions += (direction,)
                if not (self.bits[first] & own):
                    ribbon |= self.bits[first]
                    eta = min(eta, reach[first])
                return end, actions, ribbon, eta, True
            ribbon |= exposed
            if exposed:
                if exposed & self.bits[first]:
                    eta = min(eta, reach[first])
                if exposed & self.bits[end]:
                    eta = min(eta, reach[end])
            k = end
            actions += (direction,)
        return k, actions, ribbon, eta, False

    def _return(self, initial, own, distance, reach, preferred, turn_limit, deadline=None):
        k, actions, ribbon, eta, closed = initial
        if closed:
            return actions, ribbon, eta
        if not actions or not ribbon:
            return None
        facing = actions[-1]
        while len(actions) < turn_limit:
            if deadline is not None and perf_counter() >= deadline:
                return None
            best = None
            directions = ((facing, (facing + 1) % 4, (facing - 1) % 4)
                          if self.symmetry else range(4))
            for d in directions:
                step = self.steps[k][d]
                if step is None or d == (facing ^ 2):
                    continue
                first, end, mask = step
                if mask & ribbon:
                    continue
                closes = bool(mask & own)
                tie_direction = (d - facing) % 4 if self.symmetry else d
                key = (0 if closes else distance[end]+1, d != preferred,
                       d != facing, -min(20, reach[end]), tie_direction)
                if best is None or key < best[0]:
                    best = (key, d, first, end, mask, closes)
            if best is None:
                return self._return_bfs(
                    initial, own, reach, preferred, turn_limit,
                    min(deadline, perf_counter() + 0.002) if deadline is not None else None)
            _, facing, first, end, mask, closes = best
            actions += (facing,)
            if closes:
                if not (self.bits[first] & own):
                    ribbon |= self.bits[first]
                    eta = min(eta, reach[first])
                return actions, ribbon, eta
            ribbon |= mask
            eta = min(eta, reach[first], reach[end])
            k = end
        return self._return_bfs(
            initial, own, reach, preferred, turn_limit,
            min(deadline, perf_counter() + 0.002) if deadline is not None else None)

    def _return_bfs(self, initial, own, reach, preferred, turn_limit, deadline=None):
        """Bounded orientation-aware fallback when the greedy return gets trapped."""
        start, actions, ribbon, eta, closed = initial
        if closed:
            return actions, ribbon, eta
        if not actions or not ribbon:
            return None
        root = (start, actions[-1])
        queue = deque([root])
        parents = {root: None}
        depths = {root: 0}
        drawn = {root: 0}
        earliest = {root: eta}
        max_depth = turn_limit - len(actions)
        pops = 0

        while queue:
            state = queue.popleft()
            p, facing = state
            depth = depths[state]
            if depth >= max_depth:
                continue
            if pops % 32 == 0 and deadline is not None and perf_counter() >= deadline:
                return None
            pops += 1
            directions = ((facing, (facing + 1) % 4, (facing - 1) % 4)
                          if self.symmetry else range(4))
            directions = sorted(directions, key=lambda d: (
                d != preferred, d != facing,
                (d - facing) % 4 if self.symmetry else d))
            for d in directions:
                step = self.steps[p][d]
                if step is None or d == (facing ^ 2):
                    continue
                first, end, mask = step
                if mask & (ribbon | drawn[state]):
                    continue
                if mask & own:
                    route = [d]
                    node = state
                    while node != root:
                        previous, command = parents[node]
                        route.append(command)
                        node = previous
                    final_ribbon = ribbon | drawn[state]
                    final_eta = earliest[state]
                    if not (self.bits[first] & own):
                        final_ribbon |= self.bits[first]
                        final_eta = min(final_eta, reach[first])
                    return actions + tuple(reversed(route)), final_ribbon, final_eta

                next_state = (end, d)
                if next_state in parents:
                    continue
                parents[next_state] = (state, d)
                drawn[next_state] = drawn[state] | (mask & ~own)
                earliest[next_state] = min(earliest[state], reach[first], reach[end])
                depths[next_state] = depth + 1
                queue.append(next_state)
        return None

    def plan(self, game, reach, deadline, risk=1.0):
        """Select one excursion. The caller rechecks its next move each turn."""
        side = self.side
        beam = game.beams[side]
        here = beam.y*self.n + beam.x
        if (not beam.alive or game.owner[here] != side or side in game.trail
                or perf_counter() >= deadline):
            return []
        own = enemy = 0
        for k, value in enumerate(game.owner):
            if value == side:
                own |= self.bits[k]
            elif value == 1-side:
                enemy |= self.bits[k]
        gap = self._score(own, side) - self._score(enemy, 1-side)
        remaining = game.max_turns - game.turn
        heading = DIRECTIONS.index(beam.dir)
        distance = self._home_field(game.owner)
        starts = self._departures(game, here, heading, reach, deadline)
        first_arms = {}
        evaluated = {}
        control_cache = {}
        progress = game.turn / max(1, game.max_turns)
        enemy_front = self._dilate(enemy, 4) if self.control != "off" else 0

        def danger_at(duration):
            # Quantize the horizon for a small bounded cache per decision.
            horizon = min(45, ((duration + 7) // 8) * 8 + 8)
            if horizon not in control_cache:
                control_cache[horizon] = sum(
                    self.bits[k] for k, t in enumerate(reach) if t <= horizon)
            return control_cache[horizon]
        best_value, best_moves = -float('inf'), ()

        def first_arm(start, direction, length):
            key = (start, direction, length)
            route = first_arms.get(key)
            if route is None:
                route = self._outward(
                    game, start, direction, length, own, reach,
                    (start, (), 0, 10000, False))
                first_arms[key] = route
            return route

        def consider(initial, preferred, transit, tip, search_deadline):
            nonlocal best_value, best_moves
            if perf_counter() >= search_deadline:
                return
            excursion = self._return(
                initial, own, distance, reach, preferred,
                min(57, remaining - len(transit)), search_deadline)
            if excursion is None:
                return
            moves, path, earliest = excursion
            duration = len(transit) + len(moves)
            if duration > remaining:
                return
            cache = evaluated.get(path)
            if cache is None:
                claim = self._flood_claim(own, path)
                swing = (self._score(own | claim, side)
                         - self._score(enemy & ~claim, 1-side) - gap)
                cache = evaluated[path] = (swing, (claim & enemy).bit_count(), claim)
            swing, steal, claim = cache
            if swing <= 0:
                return
            margin = earliest - (len(moves) + .68*len(transit))
            deficit = max(0, 1 - margin)
            survival = 1 / (1 + (deficit / max(1.5, 7*risk))**1.65)
            if gap > 100 and remaining < 100:
                survival *= survival
            pressure = 1.18 - .007 * min(
                48, abs(tip % self.n - self.enemy_base[0])
                + abs(tip // self.n - self.enemy_base[1]))
            strategic = (self._control_value(claim, enemy, enemy_front, danger_at(duration), progress)
                         if self.control != "off" else 0.0)
            value = survival * pressure * max(0.0, swing + .35*steal + strategic) / (2 + duration)**.91
            if value > best_value:
                best_value, best_moves = value, transit + moves

        # Preserve the proven two-arm search first. Extra arms use the remaining
        # budget and the four highest-ranked launch fronts, so deeper enumeration
        # cannot starve the baseline candidates.
        search_started = perf_counter()
        extension_start = search_started + (deadline - search_started) * self.baseline_share
        for a, b in LENGTHS:
            if perf_counter() >= extension_start:
                break
            for start, direction, transit in starts:
                if perf_counter() >= extension_start:
                    break
                first = first_arm(start, direction, a)
                if not first[1] or not first[2]:
                    continue
                tip = first[0]
                for cross in ((direction+1)%4, (direction-1)%4):
                    if perf_counter() >= extension_start:
                        break
                    elbow = self._outward(game, start, cross, b, own, reach, first)
                    if not elbow[4] and elbow[0] == first[0]:
                        continue
                    consider(elbow, direction ^ 2, transit, tip, extension_start)

        # A two-arm profile can spend the full search budget on the proven
        # baseline planner. Other profiles use only the configured remainder.
        if not self.multi_arm:
            return [DIRECTIONS[d] for d in best_moves]

        # Extend promising open contours with a parallel third arm and an
        # optional fourth arm. All return searches share the original deadline.
        for a, b in LENGTHS:
            if perf_counter() >= deadline:
                break
            for start, direction, transit in starts[:self.extension_fronts]:
                if perf_counter() >= deadline:
                    break
                first = first_arm(start, direction, a)
                if not first[1] or not first[2]:
                    continue
                tip = first[0]
                for cross in ((direction+1)%4, (direction-1)%4):
                    if perf_counter() >= deadline:
                        break
                    elbow = self._outward(game, start, cross, b, own, reach, first)
                    if elbow[4] or elbow[0] == first[0]:
                        continue
                    for third_length in THIRD_LENGTHS:
                        if perf_counter() >= deadline:
                            break
                        third = self._outward(
                            game, start, direction ^ 2, third_length, own, reach, elbow)
                        if len(third[1]) <= len(elbow[1]):
                            continue
                        consider(third, cross ^ 2, transit, tip, deadline)
                        if third[4]:
                            continue
                        for fourth_length in FOURTH_LENGTHS:
                            if perf_counter() >= deadline:
                                break
                            fourth = self._outward(
                                game, start, cross ^ 2, fourth_length, own, reach, third)
                            if len(fourth[1]) <= len(third[1]):
                                continue
                            consider(fourth, direction, transit, tip, deadline)
        return [DIRECTIONS[d] for d in best_moves]
