"""P6.1 CorrRadErr: the rotary stage's remaining angle error is taken out with X (ΔX = s · r · Δφ)."""
import json
import math

import numpy as np
import pytest
from PyQt6 import QtWidgets

import Process_GUI_Interface
from machine_core import messages as m
from machine_core.job import JobStep, step_transform
from machine_core.radial import InfoError, check_job, correction_x, info_path, segment_radii
from machine_core.stages import TICKS_PER_REV, RotaryStages, SimStageBus
from test_app_smoke import app  # noqa: F401  (fixture)
from test_bridge import qapp  # noqa: F401  (fixture)
from test_core_job import JOBS, Rotary, burns, start_job
from test_core_worker import Rig


def write_job(folder, r_deg=31, clusters=None, info=True):
    """BildHatcher 2.x export: the .jcode, its segment and <stem>_info.json in one folder, relative names."""
    (folder / "Part_block-1_cluster-1.nc").write_bytes((JOBS / "long_moves.nc").read_bytes())
    jcode = folder / "Part.jcode"
    jcode.write_text(f"; BildHatcher\nJ0 X0 Y0 Z0 R{r_deg}\nJ1 Part_block-1_cluster-1.nc\n", encoding="utf-8")
    if info:
        if clusters is None:
            clusters = [{"number": 1, "file": "Part_block-1_cluster-1.nc", "cylinder_radius_mm": 39.0}]
        info_path(jcode).write_text(json.dumps({"format_version": 1, "process_blocks": [
            {"number": 1, "hatch_settings": {"cylinder_radius_mm": 39.0}, "clusters": clusters}]}), encoding="utf-8")
    return jcode


# --------------------------------------------------------------------------- info file

def test_radius_per_j1_file_by_base_name(tmp_path):
    jcode = write_job(tmp_path, clusters=[
        {"file": r"C:\old\export\PART_block-1_cluster-1.nc", "cylinder_radius_mm": 39},   # old absolute path, case
        {"file": "Part_block-1_cluster-2.nc", "cylinder_radius_mm": 20.5}])
    assert info_path(jcode).name == "Part_info.json"
    assert segment_radii(jcode, [str(tmp_path / "Part_block-1_cluster-1.nc"), "part_block-1_cluster-2.nc"]) == [39.0, 20.5]
    assert check_job(jcode) is None


@pytest.mark.parametrize("clusters, info, message", [
    (None, False, "Part_info.json not found"),
    ([{"file": "Part_block-1_cluster-1.nc", "cylinder_radius_mm": None}], True, "no cylinder radius for"),
    ([{"file": "other.nc", "cylinder_radius_mm": 39}], True, "no cylinder radius for"),
    ([{"file": "Part_block-1_cluster-1.nc", "cylinder_radius_mm": 39},
      {"file": "sub/part_block-1_cluster-1.nc", "cylinder_radius_mm": 40}], True, "different radii"),
    ([{"file": "Part_block-1_cluster-1.nc", "cylinder_radius_mm": -1}], True, "invalid radius"),
])
def test_missing_or_invalid_info(tmp_path, clusters, info, message):
    jcode = write_job(tmp_path, clusters=clusters, info=info)
    assert message in check_job(jcode)
    with pytest.raises(InfoError, match=message):
        segment_radii(jcode, ["Part_block-1_cluster-1.nc"])


def test_info_format_2_radius_on_the_process_block(tmp_path):
    """BildHatcher 2.3 (format_version 2): no clusters, `file` and `cylinder_radius_mm` on the process block (B35)."""
    jcode = write_job(tmp_path)
    info_path(jcode).write_text(json.dumps({"format_version": 2, "process_blocks": [
        {"number": 1, "file": "Part_block-1_cluster-1.nc", "cylinder_radius_mm": 39.0,
         "hatch_settings": {"cylinder_radius_mm": 39.0}},
        {"number": 2, "file": "Part_block-2.nc", "cylinder_radius_mm": 20.5}]}), encoding="utf-8")
    assert segment_radii(jcode, ["Part_block-1_cluster-1.nc", "part_block-2.nc"]) == [39.0, 20.5]
    assert check_job(jcode) is None


def test_broken_info_file(tmp_path):
    jcode = write_job(tmp_path)
    info_path(jcode).write_text("{ broken", encoding="utf-8")
    assert "cannot be read" in check_job(jcode)


def test_correction_formula():
    assert correction_x(39.0, 30.0, 30.1) == pytest.approx(39.0 * math.radians(0.1))
    assert correction_x(39.0, 30.0, 30.1, sign=-1) == pytest.approx(-39.0 * math.radians(0.1))


def test_flag_goes_through_the_start_message():
    step = JobStep("s", "a.jcode", step_transform(1, 2, 3), rot_motor_id=1, rot_base=5, corr_rad_err=True)
    assert JobStep.from_dict(m.from_json(m.to_json(m.StartJob((step.to_dict(),)))).steps[0]).corr_rad_err is True
    assert JobStep.from_dict({"name": "s", "path": "a", "transform": [0.0] * 16}).corr_rad_err is False   # old message


# --------------------------------------------------------------------------- job on the simulated machine

def run_with_stage(tmp_path, corr, sign=1, deadband=6):
    """Position mode with a servo that stops `deadband` ticks short of every goal: after the corrections it stands
    2 ticks short of the target (within the accept window)."""
    tmp_path.mkdir(exist_ok=True)
    bus = SimStageBus((1,), cycle_dt=0.02)
    bus.servo_deadband = deadband
    stages = RotaryStages(lambda: bus, control_mode="position")
    stages.radial_correction_sign = sign
    stages.connect()
    runs = tmp_path / "runs"
    rig = Rig(rotary=stages, run_log_dir=str(runs))
    rig.connect()
    jcode = write_job(tmp_path)
    start_job(rig, [JobStep("s", str(jcode), step_transform(100, 100, 0), rot_motor_id=1, corr_rad_err=corr)],
              timeout=60)
    actual = stages.precise_angle(1)
    result = burns(rig.sim), rig.sent(), actual, [json.loads(p.read_text(encoding="utf-8")) for p in runs.glob("*.json")]
    rig.close()
    stages.disconnect()
    return result


def test_the_stage_stopping_short_is_corrected_with_x(tmp_path):
    plain, _, actual, _ = run_with_stage(tmp_path / "a", corr=False)
    corrected, sent, actual2, (log,) = run_with_stage(tmp_path / "b", corr=True)
    target_ticks = int(31 / 360 * TICKS_PER_REV * 3)
    assert round(actual * TICKS_PER_REV * 3 / 360) == round(actual2 * TICKS_PER_REV * 3 / 360) == target_ticks - 2
    delta = actual2 - 31
    dx = 39.0 * math.radians(delta)
    assert dx < -0.03                                                       # the servo stood short: ΔX < 0
    assert len(plain) == len(corrected) > 5
    for (p0, armed0), (p1, armed1) in zip(plain, corrected):
        assert np.allclose(np.subtract(p1, p0), [dx, 0, 0], atol=1.5e-3), (p0, p1)
        assert armed0 == armed1
    (corr,) = log["radial_corrections"]
    assert corr["file"] == "Part_block-1_cluster-1.nc" and corr["radius_mm"] == 39.0
    assert corr["target_deg"] == 31 and corr["delta_deg"] == pytest.approx(delta, abs=1e-6)
    assert corr["dx_mm"] == pytest.approx(dx, abs=1e-6)
    assert log["steps"][0]["corr_rad_err"] is True and log["result"] == "done"


def test_reached_angle_is_logged_without_corr_rad_err_too(tmp_path):
    """P6.7: every segment on a rotary records target and reached angle in the run log."""
    _, _, actual, (log,) = run_with_stage(tmp_path, corr=False)
    (pos,) = log["rotary_positions"]
    assert pos["file"] == "Part_block-1_cluster-1.nc" and pos["target_deg"] == 31
    assert pos["actual_deg"] == pytest.approx(actual, abs=1e-6) and pos["delta_deg"] < 0
    assert pos["corrections"] == "+++" and pos["backward_correction"] is False and pos["back_ticks"] == 0   # P6.8
    assert log["radial_corrections"] == []


def test_sign_setting_flips_the_correction(tmp_path):
    _, _, actual, (log,) = run_with_stage(tmp_path, corr=True, sign=-1)
    dx = log["radial_corrections"][0]["dx_mm"]
    assert dx == pytest.approx(-39.0 * math.radians(actual - 31), abs=1e-6) and dx > 0.03


class PreciseRotary(Rotary):
    """The fake rotary of the job tests, standing `error_deg` off every target."""

    def __init__(self, sim, error_deg=0.0):
        super().__init__(sim)
        self.error_deg = error_deg
        self.angle = 0.0
        self.radial_correction_sign = 1

    def move_to_angle(self, sid, angle, wait_for_position=False, **kwargs):
        super().move_to_angle(sid, angle, wait_for_position, **kwargs)
        self.angle = angle + self.error_deg
        return True

    def precise_angle(self, sid):
        return self.angle

    def accept_window_deg(self, sid):
        return 5 / TICKS_PER_REV * 360 / 3


def refused_texts(tmp_path, jcode, x=100.0, corr=True):
    rig = Rig(realtime=False, rotary=PreciseRotary(None))
    rig.worker.rotary.sim = rig.sim
    rig.connect()
    before = len(rig.sim.trace)
    start_job(rig, [JobStep("s", str(jcode), step_transform(x, 100, 0), rot_motor_id=1, corr_rad_err=corr)])
    texts = [e.text for e in rig.of(m.LogLine) if "job refused" in e.text]
    moved = any(line.startswith(("G0", "G1")) for _, line in rig.sim.trace[before:])
    rig.close()
    return texts, moved


@pytest.mark.parametrize("clusters, info, message", [
    (None, False, "CorrRadErr: info file Part_info.json not found"),
    ([{"file": "Part_block-1_cluster-1.nc"}], True, "CorrRadErr: Part_info.json: no cylinder radius"),
])
def test_preflight_reads_the_info_again(tmp_path, clusters, info, message):
    texts, moved = refused_texts(tmp_path, write_job(tmp_path, clusters=clusters, info=info))
    assert any(message in t for t in texts), texts
    assert not moved


def test_work_area_check_includes_the_correction_margin(tmp_path):
    """long_moves reaches X 30 + laser offset 21.3; at step X 348.68 it ends 0.02 mm inside the work area (X ≤ 400).
    The margin r × 5 ticks (39 mm × 0.146°) = 0.1 mm does not fit any more."""
    jcode = write_job(tmp_path)
    assert refused_texts(tmp_path, jcode, x=348.68, corr=False) == ([], True)
    texts, moved = refused_texts(tmp_path, jcode, x=348.68, corr=True)
    assert any("outside the work area" in t for t in texts) and not moved


def test_a_fake_error_shifts_the_first_move_too(tmp_path):
    """The segment's lines only write the axes they change; the head is moved to the shifted origin first, so a
    first line without X still burns at the corrected X."""
    rig = Rig(realtime=False, rotary=PreciseRotary(None, error_deg=0.1))
    rig.worker.rotary.sim = rig.sim
    rig.connect()
    start_job(rig, [JobStep("s", str(write_job(tmp_path)), step_transform(100, 100, 0), rot_motor_id=1,
                            corr_rad_err=True)])
    dx = 39.0 * math.radians(0.1)
    xs = [pos[0] for pos, armed in burns(rig.sim)]
    rig.close()
    assert xs and min(xs) == pytest.approx(100 + 21.3 + dx, abs=1e-3)


# --------------------------------------------------------------------------- process step UI

def test_checkbox_needs_motor_jcode_and_info(app, tmp_path, monkeypatch):
    warnings = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda parent, title, text: warnings.append(text))
    g = app.gui
    g.add_process_step_button.click()
    step = app.ph.process_step_list[0]
    widget = g.process_steps_listWidget.itemWidget(g.process_steps_listWidget.item(0))
    box = widget.corr_rad_err_checkbox
    jcode = write_job(tmp_path)

    def load(path):
        monkeypatch.setattr(Process_GUI_Interface.QFileDialog, "getOpenFileName", lambda **kw: (str(path), ""))
        widget.load_file_button.click()

    assert not box.isEnabled()
    load(jcode)
    assert not box.isEnabled()                                              # no motor yet
    widget.rot_mot_combobox.setCurrentText("RotMot 1")
    assert box.isEnabled()
    box.setChecked(True)
    assert box.isChecked() and step.corr_rad_err and warnings == []
    assert app.ph.job_steps()[0].corr_rad_err is True

    widget.rot_mot_combobox.setCurrentText("None")                         # motor off -> unticked, disabled
    assert not box.isChecked() and not step.corr_rad_err and not box.isEnabled()
    widget.rot_mot_combobox.setCurrentText("RotMot 1")
    box.setChecked(True)
    load(jcode)                                                             # another (here: the same) file
    assert not box.isChecked() and not step.corr_rad_err and box.isEnabled()

    info_path(jcode).unlink()
    box.setChecked(True)                                                    # no info file: message, stays off
    assert not box.isChecked() and not step.corr_rad_err
    assert len(warnings) == 1 and "Part_info.json not found" in warnings[0]

    load(JOBS / "long_moves.nc")                                            # a plain .nc: not possible
    assert not box.isEnabled()
