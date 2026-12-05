from __future__ import annotations
from pathlib import Path
from typing import Any, Dict, List, Callable, Optional, Union

from PyQt6 import uic
import theme
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox, QLabel, QLineEdit,
    QDoubleSpinBox, QSpinBox, QCheckBox, QPushButton, QFileDialog, QMessageBox,
    QSizePolicy, QLayout, QComboBox
)

# Adjust import to your module name
import Settings_Manager as settings_module
SettingsManager = settings_module.SettingsManager

# settings with a fixed set of allowed values: shown as a drop-down instead of free text
CHOICES: Dict[str, List[str]] = {
    "rotary_motors.control_mode": ["wheel", "position"],   # C16: v1.0 PID on the PC / the servo's own position loop
    "rotary_motors.series": ["STS", "SC"],
    "ui.theme": ["dark", "light"],                          # P4.2
}

JsonObj = Dict[str, Any]
JsonVal = Union[dict, list, str, int, float, bool, None]


class SettingsEditorWidget(QWidget):
    """
    Loads a preformatted UI widget (.ui) and populates the contained
    vertical layout 'settings_verticalLayout' dynamically from the settings JSON.
    """
    def __init__(self, settings: SettingsManager, ui_path: Path, parent: Optional[QWidget]=None):
        super().__init__(parent)
        self.s = settings
        self._ui_path = Path(ui_path)
        self._updating_from_settings = False
        self._path_setters: Dict[str, Callable[[Any], None]] = {}
        self._path_readers: Dict[str, Callable[[], Any]] = {}

        # --- Load UI ---
        if not self._ui_path.exists():
            raise FileNotFoundError(f"Settings UI file not found: {self._ui_path}")
        # load the .ui into this instance so widgets are available as attributes
        theme.load_ui(str(self._ui_path), self)

        # Reference to the target layout
        obj = getattr(self, "settings_verticalLayout", None)
        if obj is None:
            raise RuntimeError(
                "The UI does not contain an object named 'settings_verticalLayout' (widget or layout)."
            )

        if isinstance(obj, QLayout):
            # Perfect: we already have the layout
            self._target_layout: QVBoxLayout = obj  # type: ignore[assignment]
        elif isinstance(obj, QWidget):
            # It's a widget — take its layout or give it one
            lay = obj.layout()
            if lay is None:
                lay = QVBoxLayout(obj)
            if not isinstance(lay, QVBoxLayout):
                # if it's not a VBox, QLayout is fine — we handle it generically
                pass
            self._target_layout = lay  # type: ignore[assignment]
        else:
            raise RuntimeError(
                f"'settings_verticalLayout' is a {type(obj).__name__}, expected QWidget or QLayout."
            )

        # Connect Buttons
        self._connect_button("load_settings_button", self._action_load)
        self._connect_button("save_default_button", self._action_save_default)
        self._connect_button("save_settings_button", self._action_save_as)
        self._connect_button("load_default_button", lambda: self._action_load(default=True))

        # initial build
        self.rebuild_from_settings()

        # Settings events
        self.s.settingChanged.connect(self._on_setting_changed)
        self.s.settingsReplaced.connect(self.rebuild_from_settings)

    # ---------------- Find & connect buttons ----------------
    def _connect_button(self, object_name: str, slot: Callable[[], None]):
        btn = self.findChild(QPushButton, object_name)
        if btn is not None:
            btn.clicked.connect(slot)

    # ---------------- File actions ----------------
    def _action_load(self,default: bool=False):
        if default:
            try:
                self.s.load_default()
                QMessageBox.information(self, "Settings", "Loaded default settings.")
            except Exception as e:
                QMessageBox.critical(self, "Error loading", str(e))
            return
        fn, _ = QFileDialog.getOpenFileName(self, "Load settings", "", "JSON (*.json)")
        if not fn:
            return
        try:
            self.s.load_user_file(Path(fn))
            QMessageBox.information(self, "Settings", f"Loaded:\n{fn}")
        except Exception as e:
            QMessageBox.critical(self, "Error loading", str(e))

    def _action_save_default(self):
        try:
            msg = QMessageBox()
            ret = msg.question(self, "Confirm Overwrite",
                                 "This will overwrite the default settings file. Continue?",
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            #msg.exec()
            if ret == QMessageBox.StandardButton.No:
                return
            self.s.save_default()
            QMessageBox.information(self, "Settings", f"Saved as default settings.")
        except Exception as e:
            QMessageBox.critical(self, "Error saving", str(e))

    def _action_save_as(self):
        fn, _ = QFileDialog.getSaveFileName(self, "Save settings as…", "settings.json", "JSON (*.json)")
        if not fn:
            return
        try:
            self.s.save_user_file_as(Path(fn))
            QMessageBox.information(self, "Settings", f"Saved as:\n{fn}")
        except Exception as e:
            QMessageBox.critical(self, "Error saving", str(e))

    # ---------------- Rebuild ----------------
    def rebuild_from_settings(self):
        data = self.s.merged()
        self._clear_layout(self._target_layout)
        self._path_setters.clear()
        self._path_readers.clear()

        if not isinstance(data, dict):
            # defensive: root should be a dict
            box = self._make_group_box("Settings", self._target_layout)
            self._add_value_widget("(root)", data, "root", box.layout())
        else:
            for key in sorted(data.keys()):
                val = data[key]
                path = key
                if isinstance(val, dict):
                    self._add_group_for_dict(title=key, d=val, base_path=path, parent_layout=self._target_layout)
                else:
                    # Top-level scalar -> its own GroupBox with a single row
                    box = self._make_group_box(key, self._target_layout)
                    self._add_value_widget(key, val, path, box.layout())

        # Stretch at the end so the top isn't cramped
        self._target_layout.addStretch(1)

    def _clear_layout(self, layout: QVBoxLayout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

    # ---------------- Builder (recursive) ----------------
    def _add_group_for_dict(self, title: str, d: JsonObj, base_path: str, parent_layout: QVBoxLayout):
        box = self._make_group_box(title, parent_layout)
        layout = box.layout()
        for k in sorted(d.keys()):
            v = d[k]
            path = f"{base_path}.{k}"
            self._add_value_widget(k, v, path, layout)

    def _add_value_widget(self, key: str, v: JsonVal, path: str, parent_layout: QVBoxLayout):
        if isinstance(v, dict):
            self._add_group_for_dict(key, v, path, parent_layout)
            return

        if isinstance(v, list):
            if self._list_is_scalar(v):
                self._add_scalar_list_row(key, v, path, parent_layout)
            else:
                row = self._make_row(parent_layout)
                row.addWidget(QLabel(f"{key} (list of objects currently not supported)"))
            return

        # --- Scalar values (String/Int/Float/Bool/None) ---
        self._add_scalar_row(key, v, path, parent_layout)

    def _list_is_scalar(self, arr: List[Any]) -> bool:
        if not arr:
            return True
        scalar_types = (str, int, float, bool)
        return all(isinstance(x, scalar_types) or x is None for x in arr)

    # ---------------- Leaf renderer ----------------
    def _add_scalar_row(self, key: str, value: Any, path: str, parent_layout: QVBoxLayout):
        row = self._make_row(parent_layout)

        label = QLabel(key)
        label.setMinimumWidth(180)
        row.addWidget(label)

        if path in CHOICES:
            editor, getter, connect_change = self._make_choice_editor(CHOICES[path])
        else:
            editor, getter, connect_change = self._make_scalar_editor(value)

        # Settings -> UI
        def apply(val):
            self._updating_from_settings = True
            try:
                self._apply_scalar_value(editor, val)
            finally:
                self._updating_from_settings = False

        self._path_setters[path] = apply

        # UI -> Settings
        connect_change(lambda *_: self._on_ui_scalar_changed(path, getter))

        # initial value from settings (if missing, use the default value)
        apply(self.s.get(path, value))
        row.addWidget(editor, 1)
        

        row.addStretch(1)

    def _add_scalar_list_row(self, key: str, values: List[Any], path: str, parent_layout: QVBoxLayout):
        row = self._make_row(parent_layout)

        label = QLabel(key)
        label.setMinimumWidth(180)
        row.addWidget(label)

        container = QWidget()
        hl = QHBoxLayout(container)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)

        # get current values
        current_vals = self.s.get(path, values)
        if not isinstance(current_vals, list):
            current_vals = list(values)

        element_editors: List[QWidget] = []
        element_getters: List[Callable[[], Any]] = []
        element_connectors: List[Callable[[Callable], None]] = []

        for val in current_vals:
            ed, get, connect = self._make_scalar_editor(val)
            element_editors.append(ed)
            element_getters.append(get)
            element_connectors.append(connect)
            hl.addWidget(ed)

        def apply_list(new_vals):
            if not isinstance(new_vals, list) or len(new_vals) != len(element_editors):
                # structure/length changed -> full rebuild
                self.rebuild_from_settings()
                return
            self._updating_from_settings = True
            try:
                for ed, v in zip(element_editors, new_vals):
                    self._apply_scalar_value(ed, v)
            finally:
                self._updating_from_settings = False

        self._path_setters[path] = apply_list

        def on_any_changed(*_):
            if self._updating_from_settings:
                return
            new_list = [g() for g in element_getters]
            self.s.set(path, new_list, layer="user", persist=True)

        for connect in element_connectors:
            connect(on_any_changed)

        apply_list(current_vals)
        row.addWidget(container, 1)
        row.addStretch(0)

    # ---------------- Editor factory ----------------
    def _make_scalar_editor(self, sample: Any) -> tuple[QWidget, Callable[[], Any], Callable[[Callable], None]]:
        # Bool
        if isinstance(sample, bool):
            w = QCheckBox()
            def getter(): return bool(w.isChecked())
            def connect(cb): w.stateChanged.connect(cb)
            return w, getter, connect

        # Int (non-bool)
        if isinstance(sample, int) and not isinstance(sample, bool):
            w = QSpinBox()
            w.setRange(-2_000_000_000, 2_000_000_000)
            def getter(): return int(w.value())
            def connect(cb): w.valueChanged.connect(cb)
            return theme.block_wheel(w), getter, connect

        # Float
        if isinstance(sample, float):
            w = QDoubleSpinBox()
            w.setRange(-1e12, 1e12)
            w.setDecimals(6)
            w.setSingleStep(0.1)
            def getter(): return float(w.value())
            def connect(cb): w.valueChanged.connect(cb)
            return theme.block_wheel(w), getter, connect

        # String / None -> LineEdit
        w = QLineEdit()
        def getter(): return w.text()
        # "finished editing" is often enough; otherwise use textEdited for live updates
        def connect(cb): w.editingFinished.connect(cb)
        return w, getter, connect

    def _make_choice_editor(self, choices: List[str]) -> tuple[QWidget, Callable[[], Any], Callable[[Callable], None]]:
        w = QComboBox()
        w.addItems(choices)
        def getter(): return w.currentText()
        def connect(cb): w.currentTextChanged.connect(cb)
        return theme.block_wheel(w), getter, connect

    def _apply_scalar_value(self, editor: QWidget, val: Any):
        if isinstance(editor, QComboBox):
            text = "" if val is None else str(val)
            if editor.findText(text) < 0:
                editor.addItem(text)        # an unknown value in the file stays visible (and is not changed)
            editor.setCurrentText(text)
        elif isinstance(editor, QCheckBox):
            editor.setChecked(bool(val))
        elif isinstance(editor, QSpinBox):
            try: editor.setValue(int(val))
            except Exception: pass
        elif isinstance(editor, QDoubleSpinBox):
            try: editor.setValue(float(val))
            except Exception: pass
        elif isinstance(editor, QLineEdit):
            editor.setText("" if val is None else str(val))

    # ---------------- Events ----------------
    def _on_ui_scalar_changed(self, path: str, getter: Callable[[], Any]):
        if self._updating_from_settings:
            return
        val = getter()
        self.s.set(path, val, layer="user", persist=True)

    def _on_setting_changed(self, path: str, value: Any):
        apply = self._path_setters.get(path)
        if apply:
            apply(value)

    # ---------------- Helpers ----------------
    def _make_group_box(self, title: str, parent_layout: QVBoxLayout) -> QGroupBox:
        box = QGroupBox(title)
        # Important: not 'Maximum', otherwise content may "disappear"
        box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        parent_layout.addWidget(box)
        return box

    def _make_row(self, parent_layout: QVBoxLayout) -> QHBoxLayout:
        row_container = QWidget()
        row = QHBoxLayout(row_container)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        parent_layout.addWidget(row_container)
        return row
    