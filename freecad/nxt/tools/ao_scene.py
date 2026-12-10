"""What the effect's passes draw of each view provider root.

The passes draw the model again, with their own viewport. Two kinds of
node must stay out of them:

- SoShapeScale kits (an Origin's axes and planes, joint markers) size
  themselves for the viewport of whatever pass draws them. Drawn again
  by the half-size depth pass, they flip their scale every frame: the
  plane picker shows wrong and the view never stops redrawing.
- An SoAnnotation drawn inside a pass queues a delayed path that Coin
  replays from the pass's own scene: lost gizmos, or a crash.
- Nodes named in LEFT_OUT_NAMES drive GL behind Coin's back (the
  section view's quick fill switches depth testing and the stencil):
  inside a pass they corrupt its depth texture.

A node kit holding either is left out whole: a kit's children cannot be
rebuilt. Only the groups above a left-out node are copied; everything
else stays shared with the model. After ShowRoom's view_utils.without.
"""

from __future__ import annotations

from typing import Any

Chain = tuple[int, ...]

#: The node types left out, and whether behind hidden switches too.
#: Hidden scaled kits as well: shown later by a switch (the plane picker)
#: without a document change, they would be drawn until the next search.
LEFT_OUT = (("SoShapeScale", True), ("SoAnnotation", True))
#: Nodes left out by name, behind hidden switches too (section_fill.py).
LEFT_OUT_NAMES = ("NxtSectionFill",)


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
    searches = []
    for name, everywhere in LEFT_OUT:
        kind = coin.SoType.fromName(coin.SbName(name))
        if not kind.isBad():
            search = coin.SoSearchAction()
            search.setType(kind, True)
            search.setSearchingAll(everywhere)
            searches.append(search)
    for name in LEFT_OUT_NAMES:
        search = coin.SoSearchAction()
        search.setName(coin.SbName(name))
        search.setSearchingAll(True)
        searches.append(search)
    try:
        for search in searches:
            search.setInterest(coin.SoSearchAction.ALL)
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


def listing(root: Any, chains: set[Chain],
            address: Any) -> tuple[tuple[int, ...], ...]:
    """The children of every group `without` copies, by address.

    Unchanged, the copy still matches the scene: what it shares follows
    the scene by itself, and its switches follow the originals'.
    """
    above = sorted({c[:i] for c in chains for i in range(len(c))})
    found = []
    for path in above:
        node = root
        for i in path:
            node = node.getChild(i)
        found.append(tuple(address(node.getChild(i))
                           for i in range(node.getNumChildren())))
    return tuple(found)


class Drawn:
    """Per model root, what the passes draw of it, until the root changes.

    A root's node id changes with anything beneath it, preselection
    included: it is searched again, but its copy is kept unless what is
    left out, or the groups above it, changed. Swapping copies while a
    face is hovered left the passes drawing nothing.
    """

    def __init__(self, coin: Any, address: Any) -> None:
        self._coin = coin
        self._address = address
        #: Per root address: its node id, what the passes draw of it, and
        #: what that copy was made from (chains left out, their listing).
        self._kept: dict[int, tuple[int, Any, set[Chain], Any]] = {}

    def of(self, roots: list[Any]) -> list[Any]:
        """What the passes draw of `roots`; forgets roots no longer here."""
        present = {self._address(n) for n in roots}
        self._kept = {k: v for k, v in self._kept.items() if k in present}
        return [self._one(n) for n in roots]

    def _one(self, root: Any) -> Any:
        key, node_id = self._address(root), root.getNodeId()
        kept = self._kept.get(key)
        if kept is not None and kept[0] == node_id:
            return kept[1]
        chains = left_out(self._coin, root)
        made = listing(root, chains, self._address)
        if kept is not None and kept[2] == chains and kept[3] == made:
            result = kept[1]
        elif () in chains:              # the root itself is left out
            result = self._coin.SoGroup()
        else:
            result = (without(self._coin, root, chains) if chains
                      else root)
        self._kept[key] = (node_id, result, chains, made)
        return result

    def clear(self) -> None:
        self._kept.clear()
