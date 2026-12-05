from PyQt6 import QtCore, QtGui, QtWidgets

class CustomGraphicsView(QtWidgets.QGraphicsView):
    def __init__(self, parent=None):
        super().__init__(parent)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setGeometry(1, 1, self.parent().width() - 2, self.parent().height() - 2)

class CustomGroupBox(QtWidgets.QGroupBox):
    def __init__(self, parent=None):
        super().__init__(parent)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setGeometry(self.parent().width() - self.width() - 2, 1, self.width(), self.height())

class PresetButton(QtWidgets.QToolButton):
    """A small drop-down arrow inside a spin box with a menu of preset values (v2.0, P5.1).

    The user can still type any value; picking a preset always sets it, also when it equals the last pick
    (a separate combo box did not react then, as its current text did not change). The menu shows every value in full.
    """
    WIDTH = 16

    def __init__(self, spinbox, values):
        super().__init__(spinbox)
        import theme
        self.spinbox = spinbox
        self.setObjectName("presetButton")
        self.setCursor(QtCore.Qt.CursorShape.ArrowCursor)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.setIcon(QtGui.QIcon(str(theme.ICON_DIR / "combo-down.svg")))
        self.setIconSize(QtCore.QSize(10, 6))
        self.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QtWidgets.QMenu(self)
        for value in values:
            menu.addAction(str(value), lambda v=float(value): self.pick(v))
        self.setMenu(menu)
        edit = spinbox.findChild(QtWidgets.QLineEdit)
        if edit is not None:
            edit.setTextMargins(0, 0, self.WIDTH, 0)   # the text does not run under the arrow
        spinbox.installEventFilter(self)
        self._place()
        self.show()   # made after the window was shown: Qt does not show it by itself

    def pick(self, value):
        self.spinbox.setValue(value)

    def _place(self):
        rect = self.spinbox.rect()
        self.setGeometry(rect.right() - self.WIDTH - 1, 2, self.WIDTH, rect.height() - 4)

    def eventFilter(self, obj, event):
        if event.type() == QtCore.QEvent.Type.Resize:
            self._place()
        return False
