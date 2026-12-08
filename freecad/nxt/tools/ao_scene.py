"""What the effect's passes draw of each view provider root.

The passes draw the model again, with their own viewport. Two kinds of
node must stay out of them:

- SoShapeScale kits (an Origin's axes and planes, joint markers) size
  themselves for the viewport of whatever pass draws them. Drawn again
  by the half-size depth pass, they flip their scale every frame: the
  plane picker shows wrong and the view never stops redrawing.
- An SoAnnotation drawn inside a pass queues a delayed path that Coin
  replays from the pass's own scene: lost gizmos, or a crash.

A node kit holding either is left out whole: a kit's children cannot be
rebuilt. Only the groups above a left-out node are copied; everything
else stays shared with the model. After ShowRoom's view_utils.without.
"""

from __future__ import annotations

from typing import Any

Chain = tuple[int, ...]

#: The node types left out, and whether behind hidden switches too: the
#: scaled kits only where shown (an assembly hides thousands of them).
LEFT_OUT = (("SoShapeScale", False), ("SoAnnotation", True))


def chain(indices: list[int], kits: list[bool]) -> Chain:
    """A found node's child indices from the root, cut at its first kit.

    `kits[i]`: whether the node at `indices[i]` is a node kit.
    """
    for i, is_kit in enumerate(kits):
        if is_kit:
            return tuple(indices[:i + 1])
    return tuple(indices)


def left_out(coin: Any, root: Any) -> set[Chain]:
    """The chains, from `root`, of every node the passes must not draw."""
    kit = coin.SoBaseKit.getClassTypeId()
    chains: set[Chain] = set()
    searching = coin.SoBaseKit.isSearchingChildren()
    coin.SoBaseKit.setSearchingChildren(True)
    try:
        for name, everywhere in LEFT_OUT:
            kind = coin.SoType.fromName(coin.SbName(name))
            if kind.isBad():
                continue
            search = coin.SoSearchAction()
            search.setType(kind, True)
            search.setInterest(coin.SoSearchAction.ALL)
            search.setSearchingAll(everywhere)
            search.apply(root)
            # read while the action lives: its paths empty once it goes
            paths = search.getPaths()
            for k in range(paths.getLength()):
                path = paths[k]
                steps = range(1, path.getLength())
                chains.add(chain([path.getIndex(i) for i in steps],
                                 [path.getNode(i).isOfType(kit)
                                  for i in steps]))
    finally:
        coin.SoBaseKit.setSearchingChildren(searching)
    return chains


def without(coin: Any, node: Any, chains: set[Chain]) -> Any:
    """A copy of the groups above `chains`, sharing everything else.

    A left-out child becomes an empty group, so a switch's whichChild
    still points at the same child; a copied switch follows its
    original's.
    """
    if node.isOfType(coin.SoSwitch.getClassTypeId()):
        copy = coin.SoSwitch()
        copy.whichChild.connectFrom(node.whichChild)
    elif node.isOfType(coin.SoSeparator.getClassTypeId()):
        copy = coin.SoSeparator()
    else:
        copy = coin.SoGroup()
    for i in range(node.getNumChildren()):
        child = node.getChild(i)
        below = {c[1:] for c in chains if c and c[0] == i}
        if () in below:
            child = coin.SoGroup()
        elif below:
            child = without(coin, child, below)
        copy.addChild(child)
    return copy


class Drawn:
    """Per model root, what the passes draw of it, until the root changes."""

    def __init__(self, coin: Any, address: Any) -> None:
        self._coin = coin
        self._address = address
        #: Per root address: (its node id, what the passes draw of it).
        self._kept: dict[int, tuple[int, Any]] = {}

    def of(self, roots: list[Any]) -> list[Any]:
        """What the passes draw of `roots`; forgets roots no longer here."""
        present = {self._address(n) for n in roots}
        self._kept = {k: v for k, v in self._kept.items() if k in present}
        return [self._one(n) for n in roots]

    def _one(self, root: Any) -> Any:
        key, node_id = self._address(root), root.getNodeId()
        kept = self._kept.get(key)
        if kept is None or kept[0] != node_id:
            chains = left_out(self._coin, root)
            kept = (node_id,
                    without(self._coin, root, chains) if chains else root)
            self._kept[key] = kept
        return kept[1]

    def clear(self) -> None:
        self._kept.clear()
