"""Control Flow Graph (CFG) builder, dominators, reachability, and loop detection."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Set, Tuple

from .models import TACInstruction


@dataclass
class BasicBlock:
    id: str
    index: int
    start_idx: int
    end_idx: int  # exclusive
    instructions: List[TACInstruction] = field(default_factory=list)
    preds: List[str] = field(default_factory=list)
    succs: List[str] = field(default_factory=list)
    reachable: bool = True
    dominators: List[str] = field(default_factory=list)
    in_loop: bool = False
    depth: int = 0
    column: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "index": self.index,
            "label": self.instructions[0].label if self.instructions and self.instructions[0].kind == "label" else None,
            "instructions": [inst.format() for inst in self.instructions],
            "instruction_count": len(self.instructions),
            "preds": self.preds,
            "succs": self.succs,
            "reachable": self.reachable,
            "dominators": self.dominators,
            "in_loop": self.in_loop,
            "depth": self.depth,
            "column": self.column,
        }


@dataclass
class CFGEdge:
    source: str
    target: str
    kind: str  # "fallthrough" | "jump" | "branch_true" | "branch_false"
    is_back_edge: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "target": self.target,
            "kind": self.kind,
            "is_back_edge": self.is_back_edge,
        }


@dataclass
class NaturalLoop:
    header: str
    tail: str
    blocks: List[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "header": self.header,
            "tail": self.tail,
            "blocks": self.blocks,
        }


@dataclass
class CFG:
    blocks: List[BasicBlock]
    edges: List[CFGEdge]
    loops: List[NaturalLoop]
    block_map: Dict[str, BasicBlock]
    label_to_block: Dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "blocks": [b.to_dict() for b in self.blocks],
            "edges": [e.to_dict() for e in self.edges],
            "loops": [lp.to_dict() for lp in self.loops],
            "entry": self.blocks[0].id if self.blocks else None,
            "stats": {
                "total_blocks": len(self.blocks),
                "reachable_blocks": sum(1 for b in self.blocks if b.reachable),
                "unreachable_blocks": sum(1 for b in self.blocks if not b.reachable),
                "edges": len(self.edges),
                "loops": len(self.loops),
            },
        }


def build_cfg(instructions: List[TACInstruction]) -> CFG:
    if not instructions:
        return CFG(blocks=[], edges=[], loops=[], block_map={}, label_to_block={})

    # Step 1: Identify leaders
    leaders: Set[int] = {0}
    label_idx: Dict[str, int] = {}
    for idx, inst in enumerate(instructions):
        if inst.kind == "label" and inst.label:
            label_idx[inst.label] = idx
            leaders.add(idx)

    for idx, inst in enumerate(instructions):
        if inst.kind in ("goto", "if_goto", "if_false_goto"):
            if inst.label and inst.label in label_idx:
                leaders.add(label_idx[inst.label])
            if idx + 1 < len(instructions):
                leaders.add(idx + 1)
        elif inst.kind == "return":
            if idx + 1 < len(instructions):
                leaders.add(idx + 1)

    sorted_leaders = sorted(leaders)
    blocks: List[BasicBlock] = []
    block_map: Dict[str, BasicBlock] = {}
    label_to_block: Dict[str, str] = {}

    for b_idx, start in enumerate(sorted_leaders):
        end = sorted_leaders[b_idx + 1] if b_idx + 1 < len(sorted_leaders) else len(instructions)
        bid = f"B{b_idx}"
        slice_insts = instructions[start:end]
        block = BasicBlock(
            id=bid,
            index=b_idx,
            start_idx=start,
            end_idx=end,
            instructions=slice_insts,
        )
        blocks.append(block)
        block_map[bid] = block
        for inst in slice_insts:
            if inst.kind == "label" and inst.label:
                label_to_block[inst.label] = bid

    # Step 2: Build edges
    edges: List[CFGEdge] = []
    edge_keys: Set[Tuple[str, str, str]] = set()

    def add_edge(src: str, dst: str, kind: str) -> None:
        if (src, dst, kind) in edge_keys:
            return
        edge_keys.add((src, dst, kind))
        edges.append(CFGEdge(source=src, target=dst, kind=kind))
        if dst not in block_map[src].succs:
            block_map[src].succs.append(dst)
        if src not in block_map[dst].preds:
            block_map[dst].preds.append(src)

    for b_idx, block in enumerate(blocks):
        if not block.instructions:
            continue
        last = block.instructions[-1]
        next_bid = blocks[b_idx + 1].id if b_idx + 1 < len(blocks) else None

        if last.kind == "goto":
            if last.label and last.label in label_to_block:
                add_edge(block.id, label_to_block[last.label], "jump")
        elif last.kind in ("if_goto", "if_false_goto"):
            target_bid = label_to_block.get(last.label or "")
            if last.kind == "if_goto":
                if target_bid:
                    add_edge(block.id, target_bid, "branch_true")
                if next_bid:
                    add_edge(block.id, next_bid, "branch_false")
            else:
                if target_bid:
                    add_edge(block.id, target_bid, "branch_false")
                if next_bid:
                    add_edge(block.id, next_bid, "branch_true")
        elif last.kind == "return":
            pass
        else:
            if next_bid:
                add_edge(block.id, next_bid, "fallthrough")

    # Step 3: Reachability from entry B0
    for b in blocks:
        b.reachable = False
    entry = blocks[0].id
    q = deque([entry])
    block_map[entry].reachable = True
    while q:
        cur = q.popleft()
        for nxt in block_map[cur].succs:
            if not block_map[nxt].reachable:
                block_map[nxt].reachable = True
                q.append(nxt)

    # Step 4: Dominators (iterative dataflow over reachable blocks)
    reachable_ids = [b.id for b in blocks if b.reachable]
    all_reach = set(reachable_ids)
    dom: Dict[str, Set[str]] = {}
    for bid in reachable_ids:
        dom[bid] = {entry} if bid == entry else set(all_reach)

    changed = True
    while changed:
        changed = False
        for bid in reachable_ids:
            if bid == entry:
                continue
            rpreds = [p for p in block_map[bid].preds if p in all_reach]
            if not rpreds:
                new_dom = {bid}
            else:
                inter = set.intersection(*(dom[p] for p in rpreds))
                new_dom = {bid} | inter
            if new_dom != dom[bid]:
                dom[bid] = new_dom
                changed = True

    for b in blocks:
        if b.reachable:
            b.dominators = sorted(dom[b.id], key=lambda x: int(x[1:]))
        else:
            b.dominators = []

    # Step 5: Natural loop detection via back-edges
    loops: List[NaturalLoop] = []
    for edge in edges:
        if edge.source in dom and edge.target in dom[edge.source]:
            edge.is_back_edge = True
            loop_nodes: Set[str] = {edge.target, edge.source}
            stack = [edge.source]
            while stack:
                node = stack.pop()
                for pred in block_map[node].preds:
                    if pred not in loop_nodes and block_map[pred].reachable:
                        loop_nodes.add(pred)
                        stack.append(pred)
            ordered = sorted(loop_nodes, key=lambda x: int(x[1:]))
            for bid in ordered:
                block_map[bid].in_loop = True
            loops.append(NaturalLoop(header=edge.target, tail=edge.source, blocks=ordered))

    # Step 6: Layout depths (BFS avoiding back edges)
    _assign_layout(blocks, edges, block_map, entry)
    return CFG(blocks=blocks, edges=edges, loops=loops, block_map=block_map, label_to_block=label_to_block)


def _assign_layout(
    blocks: List[BasicBlock],
    edges: List[CFGEdge],
    block_map: Dict[str, BasicBlock],
    entry: str,
) -> None:
    fwd_succs: Dict[str, List[str]] = {b.id: [] for b in blocks}
    for e in edges:
        if not e.is_back_edge:
            fwd_succs[e.source].append(e.target)

    depth: Dict[str, int] = {entry: 0}
    q = deque([entry])
    visited_order: Set[str] = {entry}
    while q:
        cur = q.popleft()
        for nxt in fwd_succs[cur]:
            if nxt not in visited_order:
                visited_order.add(nxt)
                depth[nxt] = depth[cur] + 1
                q.append(nxt)

    # Ensure unreachable blocks get stacked cleanly at bottom
    max_d = max(depth.values(), default=0)
    for b in blocks:
        if b.id not in depth:
            max_d += 1
            depth[b.id] = max_d
        b.depth = depth[b.id]

    rows: Dict[int, List[BasicBlock]] = {}
    for b in blocks:
        rows.setdefault(b.depth, []).append(b)
    for d_blocks in rows.values():
        d_blocks.sort(key=lambda blk: blk.index)
        for col, blk in enumerate(d_blocks):
            blk.column = col
