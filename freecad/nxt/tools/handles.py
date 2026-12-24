"""FreeCAD's drag handles in the 3D view's scene."""

from __future__ import annotations

from typing import Any

#: The scene nodes that hold a handle: an arrow, and a rotation handle.
LINEAR = "SoLinearDraggerContainer"
ROTATION = "SoRotationDraggerContainer"


def handle_paths(view: Any, kind: str) -> Any:
    """The scene path to each handle of `kind`, as FreeCAD made them.

    A list of its own: a search's paths go with the search. A path is
    good for as long as the list is held.
    """
    from pivy import coin
    node_type = coin.SoType.fromName(kind)
    if node_type.isBad():
        return coin.SoPathList()
    search = coin.SoSearchAction()
    search.setType(node_type)
    search.setInterest(coin.SoSearchAction.ALL)
    search.setSearchingAll(True)
    search.apply(view.getSceneGraph())
    return coin.SoPathList(search.getPaths())
