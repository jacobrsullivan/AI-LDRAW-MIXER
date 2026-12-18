"""
Build-order search: grow one held piece, pressing parts on from above or below.

The search runs forward. Each choice must attach to what is already built, have a clear path from above or
below, and leave every remaining part reachable. When it gets stuck, the leftover connected groups become
sub-assemblies that slide in as one piece. Complete orders are then checked by the kernel, best first.

All limits are counts, never clock time, so the same model always gives the same order.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Dict, Iterator, List, Optional, Sequence, Tuple, Union

from mixer_architect.instructions.build_model import Box, BuildModel
from mixer_architect.instructions.contracts import InstructionError, Side, Support

NODE_BUDGET = 1500  # search choices per starting part
BRANCH_LIMIT = 3  # alternatives tried at each point
MAX_SUBASSEMBLY_DEPTH = 2
MAX_CERTIFIED_CANDIDATES = 16


@dataclass(frozen=True, slots=True)
class PlacePart:
    part: int
    side: Side


@dataclass(frozen=True, slots=True)
class AttachGroup:
    ops: Tuple["BuildOp", ...]
    side: Side


BuildOp = Union[PlacePart, AttachGroup]
HiddenCounter = Callable[[Sequence[BuildOp]], int]
Certifier = Callable[[Sequence[BuildOp], Support], bool]


def flatten(ops: Sequence[BuildOp]) -> Iterator[int]:
    for op in ops:
        if isinstance(op, PlacePart):
            yield op.part
        else:
            yield from flatten(op.ops)


def direct_count(ops: Sequence[BuildOp]) -> int:
    return sum(1 for op in ops if isinstance(op, PlacePart))


def total_count(ops: Sequence[BuildOp]) -> int:
    return sum(1 for _ in flatten(ops))


def count_groups(ops: Sequence[BuildOp]) -> int:
    return sum(1 + count_groups(op.ops) for op in ops if isinstance(op, AttachGroup))


def walk_assemblies(ops: Sequence[BuildOp]) -> Iterator[Sequence[BuildOp]]:
    """The given assembly, then every sub-assembly inside it."""
    yield ops
    for op in ops:
        if isinstance(op, AttachGroup):
            yield from walk_assemblies(op.ops)


def _opposite(side: Side) -> Side:
    return Side.BELOW if side is Side.ABOVE else Side.ABOVE


def _bits(mask: int) -> Iterator[int]:
    while mask:
        low = mask & -mask
        yield low.bit_length() - 1
        mask ^= low


def _overlap_xy(p: Box, q: Box) -> bool:
    return p[0] < q[3] and p[3] > q[0] and p[1] < q[4] and p[4] > q[1]


def promote_largest(ops: Sequence[BuildOp]) -> Tuple[BuildOp, ...]:
    """
    Make the assembly with the most loose parts the main one (breaking ties toward larger total piece count).

    If a group slides onto the core from above, the core slides onto that group from below, so the two can
    swap roles. Each swap strictly improves `(main_direct_parts, main_minus_largest_sub_total)`, so this always ends.
    """
    current = tuple(ops)
    while True:
        cur_direct = direct_count(current)
        best = -1
        best_score = (0, 0)
        for idx, op in enumerate(current):
            if not isinstance(op, AttachGroup):
                continue
            sub_direct = direct_count(op.ops)
            rest_total = total_count(current[:idx]) + total_count(current[idx + 1 :])
            sub_total = total_count(op.ops)
            if sub_direct > cur_direct or (sub_direct == cur_direct and sub_total > rest_total):
                score = (sub_direct, sub_total - rest_total)
                if best < 0 or score > best_score:
                    best = idx
                    best_score = score
        if best < 0:
            return current
        group = current[best]
        assert isinstance(group, AttachGroup)
        before, after = current[:best], current[best + 1 :]
        side = _opposite(group.side)
        if len(before) == 1:
            first = before[0]
            core: BuildOp = (
                PlacePart(first.part, side) if isinstance(first, PlacePart) else AttachGroup(first.ops, side)
            )
        else:
            core = AttachGroup(before, side)
        current = (*group.ops, core, *after)


class _Search:
    def __init__(self, model: BuildModel) -> None:
        self.ids = sorted(model.parts)
        n = len(self.ids)
        index = {cert_id: k for k, cert_id in enumerate(self.ids)}
        parts = [model.parts[i] for i in self.ids]
        self.zmin = [p.zmin for p in parts]
        self.zmax = [p.zmax for p in parts]
        self.area = [p.footprint for p in parts]
        self.center = [p.center for p in parts]
        self.links = [0] * n
        for k, cert_id in enumerate(self.ids):
            for other in model.neighbors[cert_id]:
                self.links[k] |= 1 << index[other]
        # above[a] has bit b set when part b stops part a from leaving upward; below[a] likewise downward.
        self.above = [0] * n
        self.below = [0] * n
        self.blocked_by = [0] * n
        for a in range(n):
            for b in range(n):
                if a == b:
                    continue
                up = down = False
                for p in parts[a].boxes:
                    for q in parts[b].boxes:
                        if _overlap_xy(p, q):
                            up = up or q[5] > p[2]
                            down = down or q[2] < p[5]
                if up:
                    self.above[a] |= 1 << b
                if down:
                    self.below[a] |= 1 << b
                if up or down:
                    self.blocked_by[b] |= 1 << a

    def _distance(self, a: int, b: int) -> float:
        return round(math.dist(self.center[a], self.center[b]), 3)

    def grow(self, pool: int, seed: int) -> Tuple[bool, List[Tuple[int, Side]]]:
        """Grow one piece from `seed` inside `pool`. Returns (complete, the longest order found)."""
        order: List[Tuple[int, Side]] = []
        deepest: List[Tuple[int, Side]] = []
        nodes = 0

        def traps_a_part(added: int, placed: int) -> bool:
            for u in _bits(self.blocked_by[added] & pool & ~placed):
                if self.above[u] & placed and self.below[u] & placed:
                    return True
            return False

        def choices(placed: int, frontier: int, side: Side) -> List[Tuple[bool, int, float, int, Side]]:
            last = order[-1][0] if order else None
            out = []
            for i in _bits(frontier & ~placed):
                gap = 0.0 if last is None else self._distance(i, last)
                if not self.above[i] & placed:
                    out.append((side is not Side.ABOVE, self.zmin[i], gap, i, Side.ABOVE))
                elif not self.below[i] & placed:
                    out.append((side is not Side.BELOW, -self.zmax[i], gap, i, Side.BELOW))
            out.sort(key=lambda c: c[:4])
            return out

        def extend(placed: int, frontier: int, side: Side) -> bool:
            nonlocal nodes, deepest
            if pool & ~placed == 0:
                return True
            nodes += 1
            if nodes > NODE_BUDGET:
                return False
            tried = 0
            for _, _, _, i, new_side in choices(placed, frontier, side):
                now = placed | (1 << i)
                if traps_a_part(i, now):
                    continue
                order.append((i, new_side))
                if len(order) > len(deepest):
                    deepest = list(order)
                if extend(now, frontier | (self.links[i] & pool), new_side):
                    return True
                order.pop()
                tried += 1
                if tried >= BRANCH_LIMIT or nodes > NODE_BUDGET:
                    break
            return False

        done = extend(0, 1 << seed, Side.ABOVE)
        return done, (list(order) if done else deepest)

    def groups(self, mask: int) -> List[int]:
        out = []
        while mask:
            group, queue = 0, mask & -mask
            while queue:
                group |= queue
                reached = 0
                for i in _bits(queue):
                    reached |= self.links[i]
                queue = reached & mask & ~group
            mask &= ~group
            out.append(group)
        return out

    def clear_side(self, group: int, placed: int) -> Optional[Side]:
        if not any(self.above[i] & placed for i in _bits(group)):
            return Side.ABOVE
        if not any(self.below[i] & placed for i in _bits(group)):
            return Side.BELOW
        return None

    def starting_parts(self, pool: int) -> List[int]:
        members = list(_bits(pool))
        wide = sorted(members, key=lambda i: (-self.area[i], self.zmin[i], i))[:8]
        low = sorted(members, key=lambda i: (self.zmin[i], -self.area[i], i))[:4]
        high = sorted(members, key=lambda i: (-self.zmax[i], -self.area[i], i))[:4]
        return list(dict.fromkeys([*wide, *low, *high]))

    def solve(self, pool: int, depth: int = 0) -> Iterator[Tuple[BuildOp, ...]]:
        """Complete orders for `pool`, one per starting part that works."""
        for seed in self.starting_parts(pool):
            done, order = self.grow(pool, seed)
            ops: List[BuildOp] = [PlacePart(self.ids[i], side) for i, side in order]
            if not done:
                if depth >= MAX_SUBASSEMBLY_DEPTH:
                    continue
                placed = 0
                for i, _ in order:
                    placed |= 1 << i
                rest = self._attach_leftovers(pool, placed, depth)
                if rest is None:
                    continue
                ops.extend(rest)
            yield tuple(ops)

    def _attach_leftovers(self, pool: int, placed: int, depth: int) -> Optional[List[BuildOp]]:
        out: List[BuildOp] = []
        waiting = self.groups(pool & ~placed)
        while waiting:
            for group in sorted(waiting, key=lambda g: (g.bit_count(), g)):
                side = self.clear_side(group, placed)
                if side is None or not any(self.links[i] & placed for i in _bits(group)):
                    continue
                if group.bit_count() == 1:
                    out.append(PlacePart(self.ids[next(_bits(group))], side))
                else:
                    inner = min(
                        self.solve(group, depth + 1),
                        key=lambda ops: (count_groups(ops), self.turns(ops)),
                        default=None,
                    )
                    if inner is None:
                        continue
                    out.append(AttachGroup(inner, side))
                placed |= group
                waiting.remove(group)
                break
            else:
                return None
        return out

    @staticmethod
    def turns(ops: Sequence[BuildOp]) -> int:
        here = sum(1 for a, b in zip(ops, ops[1:]) if a.side is not b.side)
        return here + sum(_Search.turns(op.ops) for op in ops if isinstance(op, AttachGroup))

    def travel(self, ops: Sequence[BuildOp]) -> float:
        index = {cert_id: k for k, cert_id in enumerate(self.ids)}
        seq = [index[i] for i in flatten(ops)]
        return round(sum(self._distance(a, b) for a, b in zip(seq, seq[1:])), 1)


@dataclass(frozen=True, slots=True)
class BuildOrder:
    ops: Tuple[BuildOp, ...]
    main_support: Support
    candidates_checked: int


def find_build_order(model: BuildModel, certify: Certifier, count_hidden: HiddenCounter) -> BuildOrder:
    """
    The best complete order that the kernel accepts: fewest sub-assemblies, then fewest turn-overs, then fewest
    nearly hidden parts, then the shortest distance between consecutive parts. Orders that work with only the first part held are preferred
    over orders that also rest on the table. Raises `InstructionError` when there is none.
    """
    search = _Search(model)
    everything = (1 << len(search.ids)) - 1
    if len(search.groups(everything)) > 1:
        raise InstructionError("NOT_ONE_PIECE", "Some bricks are not connected to the rest of the model.")

    found: Dict[Tuple[BuildOp, ...], Tuple[int, int, int, float]] = {}
    longest = 0
    stuck: List[int] = []
    for ops in search.solve(everything):
        ops = promote_largest(ops)
        if ops not in found:
            hidden = sum(count_hidden(assembly) for assembly in walk_assemblies(ops))
            found[ops] = (count_groups(ops), search.turns(ops), hidden, search.travel(ops))
    if not found:
        for seed in search.starting_parts(everything):
            _, order = search.grow(everything, seed)
            if len(order) > longest:
                longest = len(order)
                placed = {i for i, _ in order}
                stuck = [search.ids[i] for i in range(len(search.ids)) if i not in placed]
        raise InstructionError(
            "NO_BUILD_ORDER",
            f"No building order was found. {len(stuck)} bricks could not be reached by hand from above or below.",
            model.instance_ids(stuck),
        )

    ranked = sorted(found.items(), key=lambda item: (item[1], tuple(flatten(item[0]))))
    checked = 0
    for support in (Support.HELD, Support.HELD_ON_TABLE):
        for ops, _ in ranked[:MAX_CERTIFIED_CANDIDATES]:
            checked += 1
            main, *inner = walk_assemblies(ops)
            if certify(main, support) and all(certify(a, Support.HELD) for a in inner):
                return BuildOrder(ops=ops, main_support=support, candidates_checked=checked)
    raise InstructionError(
        "ORDER_NOT_CERTIFIED",
        "Building orders were found, but the kernel could not confirm that any of them holds together at every step.",
    )
