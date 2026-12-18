# Changelog

## Unreleased (on `main`)

- **CorrRadErr** (process step checkbox, P6.1): corrects the rotary stage's remaining angle error on a cylinder with
  an X shift of the segment, ΔX = r · Δφ. The radius per cluster comes from BildHatcher's `<job>_info.json` next to
  the `.jcode`. Needs a rotary motor and a `.jcode`; the sign is the setting `rotary_motors.radial_correction_sign`.
  The run log records target / actual angle and ΔX per segment. Not yet tested on the machine.
- The process step file dialog shows `.jcode` files by default.
- **Work area per toolhead** (P6.2): the machine profile can give a head its own limits
  (`toolheads.<head>.work_area`). The 1064 nm head may go down to Z 30; the 455 nm head keeps Z 62.
- **Quick rotary positioning** (P6.3): setting `rotary_motors.precise_positioning` (default `true`). With `false`
  the stage accepts the servo's first stop within 4 ticks instead of correcting to the tick: shorter pauses between
  clusters; CorrRadErr can take out the rest.
- **No XY move to the J0 point between clusters** (P6.4): it approached every cluster from a random side, and the
  axes' backlash showed as seams. The head now goes straight to the next cluster's start; Z is only raised before a
  segment (never lowered on its own).
- **Rotary approach from one side** (P6.5): setting `rotary_motors.same_direction_approach` (default `false`). On,
  the stage reaches every job angle with a rising angle: a lower angle is approached from `approach_overshoot_deg`
  (default 1°) below, a higher one directly. So the belt's backlash is the same for every cluster.
- **New settings appear in your settings file** (P6.6): at start, keys of the bundled `Default_Settings.json` that
  your copy lacks are added with their default value (your values stay; the old file is kept as a backup).
- **Rotary target rounded to the nearest tick** (P6.7): it was cut off, so the stage stood up to one tick (20 µm on
  a 39 mm radius) short. The run log lists target and reached angle of every rotary segment (`rotary_positions`),
  with CorrRadErr or without. Per segment it also shows the rotary's corrections and whether its last motion ran
  backward (`back_ticks`, P6.8), which the gear's backlash may have eaten.
- B32: the rotary stages can be reconnected after a fault.
- B36: a lost `ok` of the idle position poll (swallowed by a firmware message) is only a warning; three in a row
  are still an error. Before, it put the app into the error state after a finished job.
- B35: CorrRadErr can be switched on again for BildHatcher 2.3 exports: the info file `format_version` 2 has the
  radius on the process block instead of in `clusters[]`; both formats are read.
- B34: a garbled (`okk`) or lost `ok` from the Artisan no longer stops a job: any answer starting with `ok` counts,
  and a job move without an ack is checked with `M114` (machine at the target → the job goes on, with a warning).
- B33: a process step loads J-codes with relative `J1` names (BildHatcher 2.x export folder); a missing segment
  file is an error instead of a step with 0 s.

## 2.0.0 – release candidate (2026-11-26, hardware test 2026-12-05)

This is a full revision of Machine Control. Branch `revision_2.0`, details in [REVISION_PLAN.md](REVISION_PLAN.md).
Every change was tested on the simulated machine and on the Artisan
([tests/RELEASE_2.0_TEST.md](tests/RELEASE_2.0_TEST.md)).

### Safety

- **The laser goes off on every stop, error, pause, job end and app exit.** In 1.x it went off only when the G-code
  footer was reached (B01).
- **Closing the app during a job stops the machine** like the Stop button. Before, the machine ran its buffered
  moves to the end (B29).
- A lost connection or a missing acknowledgement **ends the job with an error**. In 1.x the job "ran" on without the
  machine (B02, B03).
- **STOP (F9)** and **EMERGENCY STOP (F12)** in a new machine bar, each with a confirmation (Enter confirms). In 1.x
  the emergency stop was not reachable (B04).
- **Checks before a job starts:** a job is refused before anything moves if it leaves the work area, has power or
  feed outside the limits, comes before homing or finds an unknown toolhead (B08, B09).
- No jogging while a job is paused. Resume restores laser mode and power (B05).
- **Rotary stages never keep spinning.** They stop on disconnect, on app exit, on bus errors, when a wait times out
  and on Stop (B06).
- Widgets are only changed in the UI thread, and serial I/O no longer runs in the UI thread (B07, B12).

### Machine and jobs

- New machine core without Qt (`machine_core/`): one thread owns the port and works through commands, events and an
  explicit state machine.
- **Jobs run in absolute machine coordinates** without `G92`. Burn positions are unchanged (C5).
- **The work position is no longer overwritten after a job** (B18), and a cancel leaves the head where it stopped.
- **Part rotation per process step:** the rotation is taken from a stored position, such as the three-point holder
  fit. Rotation about Z is applied, tilt is only shown (P2.6).
- The bounding box no longer shifts the stored box and leaves no `G92` behind (B10).
- **J-code v0.1 header (optional):** format version, machine, toolhead and a SHA-256 per file. A mismatch is refused,
  and paths are relative. Old J-codes without a header run as before. See [docs/JCODE_SPEC.md](docs/JCODE_SPEC.md).
- File names with parentheses work. `G20`, arcs, `G28` and `G92` inside jobs are refused. BildHatcher's
  `===` lines are no longer sent to the machine (B24).
- **Machine profile** `Documents\MachineControl\profiles\snapmaker_artisan.json`: work area (measured travel
  X 0–407, Y 0–407, Z 62–420; an existing copy must be updated by hand), limits, both heads with laser offsets, laser-off lines. Your laser offsets are taken over once. See
  [docs/MACHINE_PROFILE.md](docs/MACHINE_PROFILE.md).
- **Run log:** one file per job in `Documents\MachineControl\runs`, with result, head, files and checksums.
- **Protocol log** of every line to and from the machine: `Documents\MachineControl\logs\protocol.log`.

### Rotary stages

- **New servo position mode** (`rotary_motors.control_mode = "position"`): the ST3215 positions itself and the PC
  corrects the last ticks. Measured to ±1 tick (±0.03° at 3:1), with no oscillation. The servo also holds its
  position if the PC fails. **This is the default** since the hardware test (C16); `"wheel"` (the 1.x controller)
  can still be chosen in the settings and applies on the next connect of the rotary board.
- Gear ratio per motor in the settings (`gear_ratio`, `gear_ratios`), ready for the 5:1 upgrade.
- Optional loop recording `rotary_motors.record_loop`.
- Each rotary tab shows its own motor's position (B26).
- The rotary board connects on the first try and again after a disconnect (B30): the port no longer resets the
  ESP32 board, the connect waits up to 5 s for the board, and "no servo answers" is reported as an error.

### User interface

- **Atelier look from BildHatcher**, dark or bright: use the "Bright mode" button or the `ui.theme` setting.
- Settings with fixed values are drop-downs in the settings dialog.
- **Error info** in the machine bar shows the last error with its time, also after it was acknowledged.
- Open drop-down lists are no longer transparent; the mouse wheel no longer changes values in spin boxes and
  drop-downs. Step size and axis speed take presets from an arrow inside the box.
- Stored positions show up in the list again (B28); a removed process step no longer causes errors in the terminal
  (B27). The stored position rows fit the list on Full HD screens (B31).
- `simulator` port for trying the app without a machine.

### User data

- Settings, stored positions and sample holders now live in **`Documents\MachineControl\settings`**. They are copied
  once from the old place on the first start (B21).
- The 1.x files are not changed, so 1.x keeps working with them.
- If 2.0 is installed somewhere else than 1.x, start it once with
  `--migrate-from "<1.x folder>\settings"`.

### Known open points

- Laser behaviour when the connection is lost in the middle of a burn (C13).
- Whether `G28` clears a `G92` left by 1.x (C14) – 2.0 never sends `G92` and homes on every connect.
- Z minimum of the 1064 nm head not measured yet; Z ≥ 62 applies to both heads.
- Toolhead detection relies on the length of the `M1006` answer (C7).
- After an E-stop the job thread may wait up to 10 s for an acknowledgement before it ends. Laser, state and run log
  are correct in the meantime.
- The "Crosshair is OFF" button text is slightly clipped.
