"""What the effect's passes draw of each view provider root.

The passes draw the model again. Some nodes must stay out of them:

- An SoAnnotation drawn inside a pass queues a delayed path that Coin
  replays from the pass's own scene: lost gizmos, or a crash.
- Nodes named in LEFT_OUT_NAMES drive GL behind Coin's back (the
  section view's quick fill switches depth testing and the stencil):
  inside a pass they corrupt its depth texture.

SoShapeScale kits (an Origin's axes and planes, joint markers) size
themselves for the viewport of whatever pass draws them, and flipped
their scale every frame in a half-size depth pass: every pass that
draws the model now has the view's size (ao_pipeline.QUALITY), and the
kits stay in. Leaving them out meant copying the groups above each one,
hidden Origins too: some 20000 in a STEP assembly, 40 s to switch the
effect on.

A node kit holding a left-out node is left out whole: a kit's children
cannot be rebuilt. Only the groups above a left-out node are copied;
everything else stays shared with the model. After ShowRoom's
view_utils.without.
"""

from __future__ import annotations

from typing import Any

Chain = tuple[int, ...]

#: The node types left out, and whether behind hidden switches too.
LEFT_OUT = (("SoAnnotation", True),)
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


def without(coin: Any, node: Any, chains: set[Chain],
            copied: list[Any] | None = None) -> Any:
    """A copy of the groups above `chains`, sharing everything else.

    A left-out child becomes an empty group, so a switch's whichChild
    still points at the same child; a copied switch follows its
    original's. The groups copied are added to `copied`.
    """
    if copied is not None:
        copied.append(node)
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
            child = without(coin, child, below, copied)
        copy.addChild(child)
    return copy


def contents(coin: Any, groups: list[Any]) -> list[Any]:
    """The children of each group a copy was made from, held as Coin lists.

    Unchanged, the copy still matches the scene: what it shares follows
    the scene by itself, and its switches follow the originals'. How many
    there are does not tell: an undo and as many new features put others
    in their place, and the passes went on shading what was gone.

    Coin compares two lists in one pivy call: reading every child's
    address was some 15000 calls for a few bodies, a second's freeze.
    """
    return [coin.SoNodeList(group.getChildren()) for group in groups]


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
        #: what that copy was made from (chains left out, the groups
        #: copied and their contents). The groups are held with a Coin
        #: reference: a pivy wrapper alone keeps no node alive, and a
        #: deleted object's groups were read after FreeCAD freed them.
        self._kept: dict[int, tuple[int, Any, set[Chain], list[Any],
                                    list[Any]]] = {}

    def of(self, roots: list[Any]) -> list[Any]:
        """What the passes draw of `roots`; forgets roots no longer here."""
        present = {self._address(n) for n in roots}
        for key in [k for k in self._kept if k not in present]:
            _release(self._kept.pop(key)[3])
        return [self._one(n) for n in roots]

    def _one(self, root: Any) -> Any:
        key, node_id = self._address(root), root.getNodeId()
        kept = self._kept.get(key)
        if kept is not None and kept[0] == node_id:
            return kept[1]
        chains = left_out(self._coin, root)
        if (kept is not None and kept[2] == chains
                and contents(self._coin, kept[3]) == kept[4]):
            self._kept[key] = (node_id, *kept[1:])
            return kept[1]
        copied: list[Any] = []
        if () in chains:                # the root itself is left out
            result = self._coin.SoGroup()
        elif chains:
            result = without(self._coin, root, chains, copied)
        else:
            result = root
        if kept is not None:
            _release(kept[3])
        for group in copied:
            group.ref()
        self._kept[key] = (node_id, result, chains, copied,
                           contents(self._coin, copied))
        return result

    def clear(self) -> None:
        for kept in self._kept.values():
            _release(kept[3])
        self._kept.clear()


def _release(groups: list[Any]) -> None:
    for group in groups:
        group.unref()
