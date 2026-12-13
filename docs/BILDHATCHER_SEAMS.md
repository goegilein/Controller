# Seam-free process blocks on a cylinder – guide for BildHatcher

Status: 2026-12-13. Machine control ≥ P6.7 (REVISION_PLAN.md). Scope: hatch lines parallel to the cylinder axis
(machine Y), process blocks side by side around the circumference, the rotary stage turns between the blocks
(`J0 … R<angle>`). Flat jobs need nothing of this: there the per-block overshoot (0.1–1 mm, already in BildHatcher
2.3) gave seams that are practically invisible.

## Why seams remain on a cylinder

A seam is visible when the distance between the last line of one block and the first line of the next differs from
the line pitch `p`. On the curved test (`yellow_rect_39mmRad_1mmOvershoot`, r = 39 mm, p = 50 µm, run 2026-12-13 16:19)
the deviations came from the resolution of two axes, not from backlash:

| Axis | Resolution | On the part |
|---|---|---|
| Rotary stage | 4096 ticks per motor revolution × gear 3:1 = **12 288 ticks per stage revolution**, 1 tick = 0.029297° | **r × 0.000511 rad** = 19.94 µm at r = 39 mm |
| Artisan X / Y | **80 steps/mm** (Marlin rounds every target to the nearest step) | 12.5 µm |
| Artisan Z | 400 steps/mm | 2.5 µm |

- The machine control rounds every rotary target (`rot_base + R`) to the nearest tick (since P6.7; before, it cut off).
  The servo reached that tick exactly in every measured segment.
- A block step of 1.4691° is 50.15 ticks. The stage can only turn 50 (or 51), so every seam was 2.9 µm too narrow.
- CorrRadErr shifts a block in X by the remaining angle error, but Marlin rounds that shift to 12.5 µm. Two neighbour
  blocks with nearly the same error get the same shift, and the 2.9 µm stay. Exactly those two seams were visible.
- Observation: a seam that is slightly **too narrow** (overlap) is visible earlier than one slightly too wide.

The four measures below take these effects out in the job itself. 1 and 2 are the important ones.

## Hardware data to store in the BildHatcher machine profile

| Key (suggestion) | Value for the Artisan + ST3215 rotary | Used for |
|---|---|---|
| `rotary_ticks_per_rev` | 12288 (= 4096 × gear 3) | measure 1 |
| `rotary_rounding` | `"nearest"` (machine control ≥ P6.7) | measure 1 |
| `steps_per_mm_x`, `steps_per_mm_y` | 80, 80 | measures 1 and 2 |
| `steps_per_mm_z` | 400 | measure 2 (Z of curved lines) |
| `seam_bias_um` | 2.0 (to be calibrated, measure 4) | measure 4 |

If the gear or the servo is changed, `rotary_ticks_per_rev` must be changed with it (the machine control's setting
`rotary_motors.gear_ratio` / `gear_ratios` holds the same gear).

## Measure 1 – the rotary step in whole ticks

Every block step `ΔR` (difference of the `R` of two neighbour blocks) must be a whole number `n` of ticks:

    τ   = 360° / rotary_ticks_per_rev            (0.029296875°)
    ΔR  = n · τ
    arc = r · n · τ · π/180                      (block step on the surface, mm)

Then all targets `rot_base + R_i` have the same fraction of a tick, are rounded the same way and stand the same
distance from the ideal angle. The error is common to all blocks (the whole image is shifted by < 10 µm, invisible),
and no seam gets a share of it. `rot_base` (set in the machine control) does not have to be known.

The block step must also fit the lines. With whole ticks alone that is rarely exact (r = 39 mm, p = 50 µm:
50 ticks = 0.99709 mm against 20 lines = 1.0 mm, −2.9 µm per seam, as in the test). The second grid helps: every
block can also be moved in X by a whole number `m` of X steps against the previous one. The seam error is then

    e(n, m, k) = r · n · τ_rad + m / steps_per_mm_x − k · p     (k = number of line pitches per block)

and block `i` (0, 1, 2 …) gets the X offset `i · m / steps_per_mm_x` on all its lines. Choose `n`, `m`, `k` together:

```python
import math

def block_step(r_mm, p_mm, width_mm, ticks_per_rev=12288, steps_per_mm=80, bias_um=2.0, spread=0.15, max_m=4):
    """Rotary step n (ticks), X step m per block (machine steps) and k lines per block for blocks of about
    width_mm; returns (n, m, k, seam_error_um)."""
    tau = 2 * math.pi / ticks_per_rev                      # rad per tick
    best = None
    n_lo = max(1, int((1 - spread) * width_mm / (r_mm * tau)))
    n_hi = int((1 + spread) * width_mm / (r_mm * tau)) + 1
    for n in range(n_lo, n_hi + 1):
        for m in range(-max_m, max_m + 1):
            advance = r_mm * n * tau + m / steps_per_mm    # surface advance from block to block
            k = round(advance / p_mm)
            err_um = (advance - k * p_mm) * 1000
            score = abs(err_um - bias_um) + 0.01 * abs(m) + 0.001 * abs(k * p_mm - width_mm)
            if best is None or score < best[4]:
                best = (n, m, k, err_um, score)
    return best[:4]
```

Results for blocks of about 1 mm (seam error in µm):

| r | p | bias 0 → (n, m, k, e) | bias +2 µm → (n, m, k, e) |
|---|---|---|---|
| 39 mm | 50 µm | 42, +1, 17, +0.05 | 54, −2, 21, +1.85 |
| 25 mm | 50 µm | 88, −2, 22, −0.08 | 90, 0, 23, +0.49 |
| 60 mm | 50 µm | 33, −1, 20, −0.07 | 29, +1, 18, +2.21 |

- The X offset grows with the block number (6 blocks with m = +1: 0 … 62.5 µm). On a cylinder the Z of each line
  must be computed from its shifted X (the lines move slightly off the apex; at 0.6 mm that is 4.6 µm in Z).
- The J0 `X` of every block stays the same; the offset goes into the line coordinates (or into J0 `X`, also a whole
  number of steps).

- Each block then holds `k` lines (the block step), the lines of one block continue the pitch `p` exactly.
- Write `R` with at least 6 decimals (1e-6° ≈ 0.00003 tick).
- Sort the blocks by rising `R`: with `rotary_motors.same_direction_approach` the stage then goes straight from block
  to block without the extra overshoot move.

## Measure 2 – lines on the X step grid

Marlin rounds every X to 1/80 mm. If the lines of different blocks lie on different fractions of a step, they are
rounded differently, up to ±6.25 µm per block.

- Line pitch `p` a multiple of 12.5 µm (25, 37.5, 50, 62.5 … µm). With 30 µm, for example, the lines would come out
  alternately 25 and 37.5 µm apart.
- Every line X (relative to J0) a multiple of 0.0125 mm, the J0 `X` too. In the test the lines were at −0.482,
  −0.432 … (all blocks the same fraction): that works as long as every block uses the same X positions. A block with
  other X positions (the last block in the first test started at −0.232) must stay on the same grid.
- The approach / overshoot moves (G0) do not matter.
- On a curved surface, Z of the lines on a multiple of 2.5 µm (much finer than needed; optional).

The X position of the part (`transform` of the process step and laser offset in the machine control) is not known to
BildHatcher. That does not matter: a common offset rounds all blocks the same way.

## Measure 3 – the real radius

The arc of a block step is `r · ΔR`. A radius error Δr changes every seam by

    Δe = Δr · ΔR_rad   (≈ 2.6 µm per 0.1 mm radius error for 1 mm blocks at r = 39 mm)

- Measure the diameter with a caliper at the area that is burned, at several positions along the axis (a cone or an
  oval part needs a radius per position).
- Use the radius of the burned surface (the coating thickness counts).
- Enter it in the hatch settings; it also goes into `<job>_info.json` → `cylinder_radius_mm`, which CorrRadErr uses.

## Measure 4 – a slightly wide seam on purpose (`seam_bias_um`)

What is left after measures 1–3 (servo tolerance, radius) should land on the side that is less visible, i.e. slightly
wide. `block_step(..., bias_um=…)` chooses `n`/`m`/`k` with that seam error.

Calibration job (one test plate, flat or curved): 6 blocks, the seams set on purpose to −5, −2.5, 0, +2.5, +5,
+10 µm (vary the block start in X on a flat part, in whole X steps of 12.5 µm combined with `n` on a cylinder). The smallest bias at which no
line shows is the value for `seam_bias_um`.

## What the machine control does

- Rounds `rot_base + R` to the nearest tick (P6.7) and approaches it from below with `same_direction_approach`.
- Logs target and reached angle of every block in the run log (`runs\*.json`, `rotary_positions`): with measure 1 all
  `delta_deg` values must be the same; a different one means the servo did not reach its tick.
- CorrRadErr shifts X by the remaining angle error. With measure 1 that shift is the same for all blocks, so it does
  not add a seam. It only helps when the servo misses a tick.

## Optional: more in `<job>_info.json`

Helps to check a job afterwards; the machine control does not need it:
`rotary_step_ticks` (n), `x_step_offset` (m), `lines_per_step` (k), `seam_error_um` (e) per process block.
