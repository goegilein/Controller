"""Shared test fixtures: the real ArtisanController / ProcessHandler on a simulated Artisan (no hardware)."""
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MACHINECONTROL_USER_DIR", tempfile.mkdtemp(prefix="machinecontrol_user_"))  # keep tests out of ~/Documents

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import pytest  # noqa: E402
from PyQt6.QtWidgets import QMessageBox  # noqa: E402

import Artisan_Controller  # noqa: E402
import Process_Handler  # noqa: E402
from Settings_Manager import SettingsManager  # noqa: E402
from sim_artisan import FakeRotMotors, FakeSerial, SimArtisan  # noqa: E402

FIXTURES = TESTS / "fixtures"

# The simulator tests drive the travel of the first measurement (X from -29, Z down to 0). The real work area of the
# profile (measured 2026-11-29: Z from 62) would refuse those moves, so the tests get this one; tests marked
# `real_work_area` (the profile tests) keep the real values.
SIM_WORK_AREA = ((-29.0, 400.0), (0.0, 402.0), (0.0, 404.0))


def pytest_configure(config):
    config.addinivalue_line("markers", "real_work_area: use the work area of the machine profile, not the simulator's")


@pytest.fixture(autouse=True)
def simulator_work_area(request, monkeypatch):
    if request.node.get_closest_marker("real_work_area"):
        return
    from machine_core import profile as machine_profile
    from machine_core import worker as machine_worker
    init, apply = machine_worker.ArtisanConfig.__init__, machine_profile.apply

    def sim_init(self, *args, **kwargs):
        init(self, *args, **kwargs)
        if "work_area" not in kwargs:
            self.work_area = SIM_WORK_AREA
            self.toolhead_work_areas = {}

    def sim_apply(loaded, config):
        apply(loaded, config)
        config.work_area = SIM_WORK_AREA
        config.toolhead_work_areas = {}
        return config

    monkeypatch.setattr(machine_worker.ArtisanConfig, "__init__", sim_init)
    monkeypatch.setattr(machine_profile, "apply", sim_apply)


class _AnswerHoming:
    """Replaces the QMessageBox in ArtisanController.connect(): answers the homing question with Yes."""
    StandardButton = QMessageBox.StandardButton

    def question(self, *args):
        return QMessageBox.StandardButton.Yes


def make_artisan(monkeypatch, sim):
    monkeypatch.setattr(Artisan_Controller.serial, "Serial", lambda *a, **k: FakeSerial(sim, *a, **k))
    monkeypatch.setattr(Artisan_Controller, "QMessageBox", _AnswerHoming)
    settings = SettingsManager(default_settings_path=FIXTURES / "settings.json")
    controller = Artisan_Controller.ArtisanController(settings=settings)
    controller.connect()
    return controller


@pytest.fixture
def sim():
    return SimArtisan()


@pytest.fixture
def artisan(monkeypatch, sim):
    controller = make_artisan(monkeypatch, sim)
    yield controller
    controller.connected = False  # stops the tracking thread without disconnect()'s 1.5 s sleep
    time.sleep(0.15)


@pytest.fixture
def process_handler(monkeypatch, sim, artisan):
    monkeypatch.setattr(Process_Handler, "time", SimpleNamespace(sleep=lambda s: None, time=time.time))  # skip settle sleeps
    return Process_Handler.ProcessHandler(None, artisan, FakeRotMotors(sim))
