"""Cards that stay as they are laid out while their values change.

Laying the cards out anew builds every editor in them again, so a changed
value only replaces the spec of the field that shows it. Each card and
field says its place (`at`); QML asks for the newest spec of a place.
"""

from __future__ import annotations

from typing import Any

Spec = dict[str, Any]

#: What a card shows of its own that may change where it stands.
CARD = frozenset(("title", "summary", "count", "hint", "number",
                  "restCount"))
#: What a field shows that may change where it stands. The rest, like its
#: kind or its editor, decides how it is built.
FIELD = frozenset(("text", "unit", "checked", "options", "optionLabels",
                   "links", "chips", "expression", "readOnly", "mixed",
                   "tip", "picking", "pickHint", "label"))
#: The fields a card holds, and those one field holds.
ROWS = ("items", "after")
NESTED = ("lead", "trail")


def tag(cards: list[Spec], layout: int) -> None:
    """Name every place in `cards`, the `layout`th to be laid out."""
    for index, card in enumerate(cards):
        _tag_card(card, "%d/%d" % (layout, index))


def _tag_card(card: Spec, at: str) -> None:
    card["at"] = at
    for number, field in enumerate(_fields(card)):
        field["at"] = "%s.%d" % (at, number)
    for number, section in enumerate(card.get("sections") or ()):
        _tag_card(section, "%s/%d" % (at, number))


def changes(shown: list[Spec], cards: list[Spec]) -> dict[str, Spec] | None:
    """The specs in `cards` that differ from those `shown`, by place.

    None if the cards themselves differ and have to be laid out. Both
    lists are tagged alike.
    """
    found: dict[str, Spec] = {}
    if len(shown) != len(cards) or not all(
            _card_changes(old, new, found)
            for old, new in zip(shown, cards, strict=True)):
        return None
    return found


def _fields(card: Spec) -> list[Spec]:
    fields = [f for row in ROWS for f in card.get(row) or ()]
    for column in card.get("columns") or ():
        fields += column["items"]
    return fields


def _card_changes(old: Spec, new: Spec, found: dict[str, Spec]) -> bool:
    if _card_shape(old) != _card_shape(new):
        return False
    if any(old.get(key) != new.get(key) for key in CARD):
        found[new["at"]] = {k: v for k, v in new.items() if k in CARD}
    for was, now in zip(_fields(old), _fields(new), strict=True):
        if was == now:
            continue
        if _field_shape(was) != _field_shape(now):
            return False
        found[now["at"]] = now
    return all(_card_changes(was, now, found) for was, now in zip(
        old.get("sections") or (), new.get("sections") or (), strict=True))


def _card_shape(card: Spec) -> Spec:
    """All of a card but what changes in place, its rows by number."""
    shape = {k: v for k, v in card.items()
             if k not in CARD and k not in ROWS and k != "sections"}
    shape["columns"] = [(c["title"], len(c["items"]))
                        for c in card.get("columns") or ()]
    for row in (*ROWS, "sections"):
        shape[row] = len(card.get(row) or ())
    return shape


def _field_shape(field: Spec) -> Spec:
    shape = {k: v for k, v in field.items() if k not in FIELD
             and k not in NESTED and k not in ("parts", "beside")}
    for key in NESTED:
        shape[key] = _field_shape(field[key]) if field.get(key) else None
    shape["beside"] = [_field_shape(f) for f in field.get("beside") or ()]
    shape["parts"] = [p["path"] for p in field.get("parts") or ()]
    return shape
