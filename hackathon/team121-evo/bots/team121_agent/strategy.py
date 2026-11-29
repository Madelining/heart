"""team121 v3. One independent controller per SDK match."""
from collections import deque
import os
from time import perf_counter

if __package__:
    from .planner import Planner
    from .tactics import DIRECTIONS, INF, TurnGraph
else:
    from planner import Planner
    from tactics import DIRECTIONS, INF, TurnGraph


class Strategy:
    def __init__(self, init):
        self.side = init.seat
        self.symmetry = os.environ.get("TEAM121_SYMMETRY", "1") != "0"
        self.board = init.map
        self.graph = TurnGraph(init.map)
        self.planner = Planner(init.map, self.side)
        self.limit = init.max_turns
        self.attack = os.environ.get("TEAM121_ATTACK", "1") != "0"
        # Separate immediate guaranteed cuts from multi-turn pursuit interception.
        self.intercept = self.attack and os.environ.get("TEAM121_INTERCEPT", "1") != "0"
        self.replan_on_change = os.environ.get("TEAM121_REPLAN", "0") == "1"
        self.turn_budget_s = self._env_number("TEAM121_BUDGET_MS", 85.0, 40.0, 140.0) / 1000.0
        self.return_margin = int(self._env_number("TEAM121_RETURN_MARGIN", 1, 0, 8))
        self.intercept_radius = self._env_number("TEAM121_INTERCEPT_RADIUS", 18, 1, 40)
        self.intercept_factor = self._env_number("TEAM121_INTERCEPT_FACTOR", 2.0, 1.0, 5.0)
        self.intercept_stake_factor = self._env_number("TEAM121_INTERCEPT_STAKE", 3.0, 0.5, 5.0)
        self.intercept_route_limit = int(self._env_number("TEAM121_INTERCEPT_ROUTE", 12, 2, 24))
        self.intercept_budget_s = self._env_number("TEAM121_INTERCEPT_BUDGET_MS", 5, 2, 15) / 1000.0
        self.previous_enemy_score = None
        self.replans = 0
        self.plan = []
        self.expected = None
        self.faults = 0
        self.deadlines = 0
        self.mode = "start"
        self.previous_enemy = None
        self.pursuit = 0.4
        # Recovery state: relocate to a different owned frontier when no profitable
        # loop is found; remember recently attempted launch cells to avoid ping-pong.
        self.relocating = False
        self.launch_target = None
        self.tried_frontiers = deque(maxlen=4)
        self.recent_states = deque(maxlen=16)
        self.last_own_area = None
        self.no_progress_turns = 0
        self.max_no_progress_turns = 0
        self.planner_empty = 0
        self.remote_frontier_empty = 0
        self.local_fallbacks = 0
        self.relocations = 0
        self.cycle_hits = 0

    @staticmethod
    def _env_number(name, default, minimum, maximum):
        try:
            value = float(os.environ.get(name, default))
        except (TypeError, ValueError):
            value = float(default)
        return min(maximum, max(minimum, value))

    def act(self, state):
        start = perf_counter()
        deadline = start + self.turn_budget_s
        answer = "U" if self.side == 0 else "D"
        try:
            g = state.game
            me, enemy = g.beams[self.side], g.beams[1 - self.side]
            answer = me.dir
            if not me.alive:
                self.plan.clear()
                self.expected = None
                self.relocating = False
                self.launch_target = None
                self.previous_enemy = None
                self.previous_enemy_score = None
                return answer
            p = g.idx(me.x, me.y)
            heading = DIRECTIONS.index(me.dir)
            own_area = sum(owner == self.side for owner in g.owner)
            if self.last_own_area is None:
                self.last_own_area = own_area
            elif own_area > self.last_own_area:
                self.no_progress_turns = 0
                self.tried_frontiers.clear()
                self.last_own_area = own_area
            else:
                self.no_progress_turns += 1
                self.max_no_progress_turns = max(
                    self.max_no_progress_turns, self.no_progress_turns)
                self.last_own_area = own_area
            state_key = (p, heading)
            if state_key in self.recent_states:
                self.cycle_hits += 1
            self.recent_states.append(state_key)
            allowed = self.graph.safe_moves(g, self.side, p, heading)
            if not allowed:
                self.plan.clear()
                return answer
            if self.symmetry:
                allowed.sort(key=lambda d: (
                    g.owner[self.graph.edges[p][d][-1]] != self.side,
                    d != heading, (d - heading) % 4))
            else:
                allowed.sort(key=lambda d: (
                    g.owner[self.graph.edges[p][d][-1]] != self.side, d != heading))
            answer = DIRECTIONS[allowed[0]]
            ep = g.idx(enemy.x, enemy.y)
            if enemy.alive and abs(enemy.x - me.x) + abs(enemy.y - me.y) <= 5:
                allowed = self._duel(g, allowed, deadline)
                answer = DIRECTIONS[allowed[0]]
            if self.expected != (p, heading):
                self.plan.clear()
                if self.relocating and self.launch_target is not None:
                    self.tried_frontiers.append(self.launch_target)
                self.relocating = False
                self.launch_target = None
            d = self._choose(g, state, p, heading, ep, allowed, deadline)
            if d not in allowed:
                d = allowed[0]
                self.plan.clear()
            self.expected = (self.graph.edges[p][d][-1], d)
            answer = DIRECTIONS[d]
        except Exception:
            # Keep protocol output valid if a callback receives an incomplete snapshot.
            self.faults += 1
            self.plan.clear()
            self.expected = None
        if perf_counter() >= deadline:
            self.deadlines += 1
        return answer

    def _duel(self, g, moves, deadline):
        """Worst-case survival against all three effective enemy commands.

        Probe using the real simultaneous substep ordering, including swaps,
        collision ownership, cuts before closure and same-substep overlap.
        """
        side = self.side
        enemy = g.beams[1 - side]
        direction = DIRECTIONS.index(enemy.dir)
        replies = (direction, (direction + 1) % 4, (direction - 1) % 4)
        ranks = {}
        for d in moves:
            survived = []
            kills = []
            for reply in replies:
                if perf_counter() > deadline - 0.020:
                    return moves
                sim = g.copy()
                cmds = [None, None]
                cmds[side], cmds[1 - side] = DIRECTIONS[d], DIRECTIONS[reply]
                sim.step(cmds)
                survived.append(sim.beams[side].alive)
                kills.append(sim.beams[side].alive and not sim.beams[1 - side].alive)
            ranks[d] = (all(survived), sum(survived), all(kills))
        best = max(ranks.values())
        return [d for d in moves if ranks[d] == best]

    def _choose(self, g, state, p, direction, ep, allowed, deadline):
        side, other = self.side, 1 - self.side
        enemy = g.beams[other]
        remaining = self.limit - state.turn + 1
        home = g.owner[p] == side
        their_trail = {k for k, seat in enumerate(g.trail) if seat == other}
        my_trail = [k for k, seat in enumerate(g.trail) if seat == side]
        if enemy.alive:
            reach = self.graph.arrival(ep, DIRECTIONS.index(enemy.dir))
        else:
            spawn = g.idx(*g.map.calib[other])
            born = self.graph.arrival(spawn, 0 if other == 0 else 2)
            reach = [min(INF, t + enemy.respawn) for t in born]
        threat = min((reach[k] for k in my_trail), default=INF)
        if my_trail and self.previous_enemy is not None and enemy.alive:
            old = min(self.previous_enemy[k] for k in my_trail)
            if old <= 14:
                self.pursuit = 0.92 * self.pursuit + 0.08 * (threat < old)
        self.previous_enemy = reach
        own_cells = None
        advantage = state.score[side] - state.score[other]
        enemy_score = state.score[other]
        # An opponent closure can invalidate a cached approach while still at
        # home. Replan there only, never discard an open trail's escape route.
        if (self.replan_on_change and home and not my_trail and self.plan
                and self.previous_enemy_score is not None
                and enemy_score >= self.previous_enemy_score + 8):
            self.plan.clear()
            self.replans += 1
        self.previous_enemy_score = enemy_score
        risk = 1.05 + (0.5 - self.pursuit) * 0.4
        if remaining < 90:
            risk += 0.3 if advantage < -30 else -0.25 if advantage > 50 else 0.0

        if self.attack and their_trail:
            for d in allowed:
                if self.graph.edges[p][d][0] in their_trail:
                    self.mode = "cut"
                    self.plan.clear()
                    return d
            # A closure on substep one may erase the target of substep two.
            # Interrupt a profitable excursion only after verifying the cut
            # against every effective reply and checking our own survival.
            facing = DIRECTIONS.index(enemy.dir)
            for d in allowed:
                path = self.graph.edges[p][d]
                if len(path) != 2 or path[1] not in their_trail or not enemy.alive:
                    continue
                for reply in (facing, (facing + 1) % 4, (facing - 1) % 4):
                    if perf_counter() >= deadline - .015:
                        break
                    sim = g.copy()
                    commands = [None, None]
                    commands[side], commands[other] = DIRECTIONS[d], DIRECTIONS[reply]
                    events = sim.step(commands)
                    if not sim.beams[side].alive or not any(
                            event["t"] == "cut" and event["s"] == side for event in events):
                        break
                else:
                    self.mode = "cut"
                    self.plan.clear()
                    return d

        if self.plan and self.plan[0] not in allowed:
            self.plan.clear()
            if self.relocating and self.launch_target is not None:
                self.tried_frontiers.append(self.launch_target)
            self.relocating = False
            self.launch_target = None
        # A threatened open trace has to survive until the closing substep.
        if my_trail and (not self.plan or threat <= len(self.plan) + self.return_margin or remaining < len(self.plan)):
            own_cells = {k for k, seat in enumerate(g.owner) if seat == side}
            back = self.graph.route(g, side, p, direction, own_cells, allowed,
                                    min(45, remaining), min(deadline, perf_counter() + .009))
            if back and (not self.plan or remaining < len(self.plan) or
                         (threat + 1 < len(self.plan) and len(back) + 1 < len(self.plan))):
                self.mode = "return"
                self.plan.clear()
                return back[0]

        if self.intercept and home and their_trail and (not self.plan or len(their_trail) >= 5):
            cut = self._intercept(g, p, direction, allowed, their_trail, reach, remaining, deadline)
            if cut is not None:
                self.mode = "intercept"
                self.plan.clear()
                return cut

        if self.plan:
            self.mode = "relocate" if self.relocating else "follow"
            return self.plan.pop(0)
        if self.relocating:
            # The last relocation step has reached its launch cell. Mark it as
            # attempted before searching for a fresh excursion from this front.
            if self.launch_target is not None:
                self.tried_frontiers.append(self.launch_target)
            self.relocating = False
            self.launch_target = None

        if not my_trail and home and remaining >= 2 and perf_counter() < deadline - .012:
            # Reserve a small, explicit recovery window. A planner timeout must
            # not consume the entire turn and suppress frontier relocation.
            moves = self.planner.plan(g, reach, deadline - .010, risk=risk)
            if moves:
                sequence = [DIRECTIONS.index(c) for c in moves]
                if sequence[0] in allowed:
                    self.plan = sequence[1:]
                    self.relocating = False
                    self.launch_target = None
                    self.mode = "expand"
                    return sequence[0]
            self.planner_empty += 1
            relocation = self._remote_frontier(
                g, p, direction, allowed, reach, remaining, deadline - .002)
            if relocation is not None:
                route, target = relocation
                if route and route[0] in allowed:
                    self.plan = route[1:]
                    self.relocating = True
                    self.launch_target = target
                    self.relocations += 1
                    self.mode = "relocate"
                    return route[0]
            self.remote_frontier_empty += 1

        self.mode = "local"
        self.local_fallbacks += 1
        # If every search fails, stay safe but avoid immediately revisiting a
        # recent cell. This is a last-resort movement, never an expansion claim.
        recent_positions = {cell for cell, _ in self.recent_states}
        return max(allowed, key=lambda d: (
            self.no_progress_turns < 4 or self.graph.edges[p][d][-1] not in recent_positions,
            g.owner[self.graph.edges[p][d][-1]] == side,
            min(reach[self.graph.edges[p][d][-1]], 15),
            d == direction))

    def _remote_frontier(self, g, p, direction, allowed, reach, remaining, deadline):
        """Navigate through owned cells to a different, safer expansion front.

        This is a recovery action, not an expansion itself: it never deliberately
        leaves owned territory. The planner gets another attempt from the new
        launch cell on the next turn.
        """
        side, other = self.side, 1 - self.side
        n = self.board.size
        max_access = min(26, remaining - 5)
        if max_access < 1 or perf_counter() >= deadline:
            return None

        root = (p, direction)
        parents = {root: None}
        depths = {root: 0}
        queue = deque([root])
        best_rank, best_state = 0.0, None
        explored = 0

        while queue:
            state = queue.popleft()
            here, facing = state
            depth = depths[state]
            if depth >= 1:
                near_tried = any(
                    abs(here % n - old % n) + abs(here // n - old // n) <= 2
                    for old in self.tried_frontiers
                )
                directions = ((facing, (facing + 1) % 4, (facing - 1) % 4)
                              if self.symmetry else range(4))
                for cmd in directions:
                    path = self.graph.edges[here][cmd]
                    if not path or any(g.trail[k] != -1 for k in path):
                        continue
                    outside = [k for k in path if g.owner[k] != side]
                    if not outside:
                        continue
                    launch = outside[0]
                    safety = min(reach[k] for k in outside)
                    if safety < max(4, depth * 0.35):
                        continue

                    x, y = launch % n, launch // n
                    gain = 0.0
                    for yy in range(max(0, y - 4), min(n, y + 5)):
                        for xx in range(max(0, x - 4), min(n, x + 5)):
                            cell = yy * n + xx
                            tile = g.map.tiles[cell]
                            if tile == "#" or g.owner[cell] == side:
                                continue
                            gain += (1.0 + 1.5 * (g.owner[cell] == other)
                                     + 2.0 * (tile == "*"))
                    rank = gain * min(1.3, safety / 18.0) / (7.0 + depth) ** 0.70
                    if near_tried:
                        rank *= 0.25
                    if rank > best_rank:
                        best_rank, best_state = rank, state

            if depth >= max_access:
                continue
            if explored % 64 == 0 and perf_counter() >= deadline:
                break
            explored += 1
            directions = ((facing, (facing + 1) % 4, (facing - 1) % 4)
                          if self.symmetry else range(4))
            for cmd in directions:
                if depth == 0 and cmd not in allowed:
                    continue
                path = self.graph.edges[here][cmd]
                if not path or any(g.owner[k] != side or g.trail[k] != -1 for k in path):
                    continue
                next_state = (path[-1], cmd)
                if next_state not in parents:
                    parents[next_state] = (state, cmd)
                    depths[next_state] = depth + 1
                    queue.append(next_state)

        if best_state is None:
            return None
        route = []
        node = best_state
        while node != root:
            previous, command = parents[node]
            route.append(command)
            node = previous
        route.reverse()
        if not route or route[0] not in allowed:
            return None
        return route, best_state[0]

    def _intercept(self, g, p, direction, allowed, trace, reach, remaining, deadline):
        side = self.side
        n = self.board.size
        near = min(abs(k % n - p % n) + abs(k // n - p // n) for k in trace)
        if near > self.intercept_radius:
            return None
        back_time = min((reach[k] for k, owner in enumerate(g.owner) if owner == 1 - side), default=0)
        if back_time == 0 or near > self.intercept_factor * back_time:
            return None
        end = min(deadline - .010, perf_counter() + self.intercept_budget_s)
        moves = self.graph.route(g, side, p, direction, trace, allowed,
                                 min(back_time, remaining, self.intercept_route_limit), end)
        if not moves:
            return None
        # Trail size and enemy path spread proxy the value denied by a cut.
        xs = [k % n for k in trace]
        ys = [k // n for k in trace]
        stake = len(trace) + (max(xs) - min(xs)) * (max(ys) - min(ys)) / 2
        if len(moves) > 2 and stake < self.intercept_stake_factor * len(moves):
            return None
        for d in moves:
            path = self.graph.edges[p][d]
            if any(g.owner[k] != side and reach[k] < len(moves) for k in path):
                return None
            p = path[-1]
        return moves[0]

    def end(self, message):
        self.plan.clear()
        self.graph.cache.clear()
