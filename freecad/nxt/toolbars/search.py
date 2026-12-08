"""Command search's results: a list under the search field on a strip.

A frameless window of its own, as a QML view cannot draw past its bounds
and a strip is one row tall. It never takes the keyboard: the field keeps
typing, and passes Up, Down, Enter and Escape on through the bridge.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..core.qt import QtCore, QtGui, QtWidgets

#: The most results listed.
MOST = 12
KEY_ROLE = QtCore.Qt.ItemDataRole.UserRole


@dataclass(frozen=True)
class Result:
    """One command found: its key, icon, label and where it is from."""

    key: str
    icon: QtGui.QIcon
    text: str
    origin: str = ""


class ResultsPopup(QtWidgets.QFrame):
    """The results, picked by click or by the field's keys."""

    def __init__(self, parent: QtWidgets.QWidget,
                 run: Callable[[str], None]) -> None:
        # A tool tip's window: never activated, so the field keeps the
        # keyboard (a tool window was activated on some platforms).
        flags = (QtCore.Qt.WindowType.ToolTip
                 | QtCore.Qt.WindowType.FramelessWindowHint
                 | QtCore.Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(parent, flags)
        self.setObjectName("NxtCommandSearchResults")
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
        self._run = run
        self._picks = 0
        self._list = QtWidgets.QListWidget(self)
        self._list.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self._list.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self._list.setUniformItemSizes(True)
        self._list.itemClicked.connect(self._clicked)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.addWidget(self._list)

    def show_results(self, results: list[Result], at: QtCore.QPoint,
                     width: int, note: str = "") -> None:
        """List `results` below `at` (screen), at least `width` wide.

        `note`, if any, closes the list, greyed and not pickable.
        """
        self._list.clear()
        if not results and not note:
            self.hide()
            return
        for result in results[:MOST]:
            text = result.text if not result.origin \
                else "%s  —  %s" % (result.text, result.origin)
            item = QtWidgets.QListWidgetItem(result.icon, text)
            item.setData(KEY_ROLE, result.key)
            self._list.addItem(item)
        self._picks = self._list.count()
        if note:
            hint = QtWidgets.QListWidgetItem(note)
            hint.setFlags(QtCore.Qt.ItemFlag.NoItemFlags)
            self._list.addItem(hint)
        self._list.setCurrentRow(0 if self._picks else -1)
        rows = self._list.count()
        height = self._list.sizeHintForRow(0) * rows + 4
        wide = max(width, self._list.sizeHintForColumn(0) + 24)
        self.setGeometry(at.x(), at.y(), wide, height)
        self.show()
        self.raise_()

    def step(self, delta: int) -> None:
        """Move the current result by `delta`, wrapping round."""
        count = self._picks
        if count:
            self._list.setCurrentRow(
                (self._list.currentRow() + delta) % count)

    def accept(self) -> bool:
        """Run the current result; whether there was one."""
        item = self._list.currentItem()
        if item is None or not self.isVisible() \
                or item.data(KEY_ROLE) is None:
            return False
        self._finish(item)
        return True

    def keys(self) -> list[str]:
        return [self._list.item(r).data(KEY_ROLE)
                for r in range(self._picks)]

    def _clicked(self, item: QtWidgets.QListWidgetItem) -> None:
        if item.data(KEY_ROLE) is not None:
            self._finish(item)

    def _finish(self, item: QtWidgets.QListWidgetItem) -> None:
        key = str(item.data(KEY_ROLE))
        self.hide()
        self._run(key)


class SearchPopup(QtWidgets.QFrame):
    """A field and its results in one popup: the floating command search.

    Opened by Ctrl+Space at the top of the 3D view, and by a side strip's
    search button (no room for a field there). It takes the keyboard and
    closes on a click outside, as menus do.
    """

    def __init__(self, parent: QtWidgets.QWidget,
                 find: Callable[[str], list[Result]],
                 run: Callable[[str], None],
                 note: Callable[[], str] = lambda: "") -> None:
        super().__init__(parent, QtCore.Qt.WindowType.Popup)
        self._note = note
        self.setObjectName("NxtCommandSearchPopup")
        self.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
        self._find = find
        self._run = run
        self.field = QtWidgets.QLineEdit(self)
        self.field.setClearButtonEnabled(True)
        self.field.setPlaceholderText(QtCore.QCoreApplication.translate(
            "Nxt", "Search commands"))
        self.field.textChanged.connect(self._typed)
        self.field.returnPressed.connect(self._accept)
        self.field.installEventFilter(self)
        self._picks = 0
        self._list = QtWidgets.QListWidget(self)
        self._list.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self._list.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self._list.itemClicked.connect(self._clicked)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(self.field)
        layout.addWidget(self._list)

    def open_at(self, at: QtCore.QPoint, width: int) -> None:
        """Show the popup at `at` (screen), empty, with the keyboard."""
        self.field.clear()
        self._list.clear()
        self._list.hide()
        self.setFixedWidth(width)
        self.adjustSize()
        self.move(at)
        self.show()
        self.field.setFocus()

    def keys(self) -> list[str]:
        return [self._list.item(r).data(KEY_ROLE)
                for r in range(self._picks)]

    def eventFilter(self, watched: QtCore.QObject,  # noqa: N802
                    event: QtCore.QEvent) -> bool:
        if watched is self.field and event.type() == \
                QtCore.QEvent.Type.KeyPress:
            key = QtGui.QKeyEvent.key(event)  # type: ignore[arg-type]
            count = self._list.count()
            count = self._picks
            if key in (QtCore.Qt.Key.Key_Up, QtCore.Qt.Key.Key_Down) \
                    and count:
                step = -1 if key == QtCore.Qt.Key.Key_Up else 1
                self._list.setCurrentRow(
                    (self._list.currentRow() + step) % count)
                return True
        return False

    def _typed(self, text: str) -> None:
        self._list.clear()
        for result in self._find(text) if text.strip() else []:
            label = result.text if not result.origin \
                else "%s  —  %s" % (result.text, result.origin)
            item = QtWidgets.QListWidgetItem(result.icon, label)
            item.setData(KEY_ROLE, result.key)
            self._list.addItem(item)
        self._picks = self._list.count()
        note = self._note() if text.strip() else ""
        if note:
            hint = QtWidgets.QListWidgetItem(note)
            hint.setFlags(QtCore.Qt.ItemFlag.NoItemFlags)
            self._list.addItem(hint)
        shown = self._list.count() > 0
        self._list.setVisible(shown)
        if shown:
            self._list.setCurrentRow(0 if self._picks else -1)
            self._list.setFixedHeight(
                self._list.sizeHintForRow(0) * self._list.count() + 4)
        self.adjustSize()

    def _accept(self) -> None:
        item = self._list.currentItem()
        if item is not None and item.data(KEY_ROLE) is not None:
            self._finish(item)

    def _clicked(self, item: QtWidgets.QListWidgetItem) -> None:
        if item.data(KEY_ROLE) is not None:
            self._finish(item)

    def _finish(self, item: QtWidgets.QListWidgetItem) -> None:
        key = str(item.data(KEY_ROLE))
        self.hide()
        self._run(key)
