"""CorrRadErr (REVISION_PLAN.md P6.1): radial correction of the rotary stage's remaining angle error.

The servo stops a few ticks off the target angle (C16, `ServoPositionMotor.accept`). On a cylinder of radius r a
remaining angle error Δφ moves the surface under the laser by r·Δφ across the cylinder axis. The cylinder axis is
along machine Y, so the error is taken out with X: every point of the segment is shifted by

    ΔX = s · r · Δφ(rad),    Δφ = actual angle (from the servo ticks) − target angle (rot_base + J0 R)

with s = `rotary_motors.radial_correction_sign` (+1: a higher angle moves the surface toward +X). No Z correction.

The radius per segment comes from BildHatcher's `<jcode stem>_info.json` next to the `.jcode`:
`process_blocks[].clusters[]` with `file` (the J1 file) and `cylinder_radius_mm` (format_version 1), or, without
`clusters`, `file` and `cylinder_radius_mm` on the process block itself (format_version 2, BildHatcher 2.3). Files are matched by their base
name, case ignored (BildHatcher 2.x writes relative names; older exports had absolute paths).
"""
import json
import math
from pathlib import Path


class InfoError(Exception):
    pass


def info_path(job_path):
    """`<folder>/<stem>_info.json` of a job file."""
    p = Path(job_path)
    return p.with_name(f"{p.stem}_info.json")


def _key(file_name):
    return Path(str(file_name).replace("\\", "/")).name.lower()


def read_radii(job_path):
    """{J1 base name (lower case): cylinder radius in mm} from the job's info file; InfoError if it is missing or
    invalid. A cluster without a radius maps to None."""
    path = info_path(job_path)
    if not path.is_file():
        raise InfoError(f"info file {path.name} not found next to {Path(job_path).name}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise InfoError(f"info file {path.name} cannot be read: {e}") from e
    blocks = data.get("process_blocks") if isinstance(data, dict) else None
    if not isinstance(blocks, list):
        raise InfoError(f"info file {path.name}: no process_blocks")
    radii = {}
    for block in blocks:
        if not isinstance(block, dict):
            continue
        entries = block.get("clusters")
        if entries is None:                        # format_version 2: one J1 file per process block (B35)
            entries = [block] if "file" in block else []
        for cluster in entries or []:
            if not isinstance(cluster, dict) or not cluster.get("file"):
                raise InfoError(f"info file {path.name}: a cluster without a file")
            radius = cluster.get("cylinder_radius_mm")
            if radius is not None:
                try:
                    radius = float(radius)
                except (TypeError, ValueError):
                    raise InfoError(f"info file {path.name}: {cluster['file']}: invalid radius {radius!r}") from None
                if not math.isfinite(radius) or radius <= 0:
                    raise InfoError(f"info file {path.name}: {cluster['file']}: invalid radius {radius!r}")
            key = _key(cluster["file"])
            if key in radii and radii[key] != radius:
                raise InfoError(f"info file {path.name}: {cluster['file']} listed twice with different radii")
            radii[key] = radius
    return radii


def segment_radii(job_path, sources):
    """The radius for each J1 file in `sources` (in order); InfoError naming the first file without one."""
    radii = read_radii(job_path)
    result = []
    for source in sources:
        radius = radii.get(_key(source))
        if radius is None:
            raise InfoError(f"{info_path(job_path).name}: no cylinder radius for {Path(source).name}")
        result.append(radius)
    return result


def check_job(job_path):
    """UI check when CorrRadErr is switched on: None if every J1 of the job has a radius, else the problem text."""
    from machine_core.jcode import JobError, read_job
    try:
        segment_radii(job_path, [seg.source for seg in read_job(job_path).segments])
    except InfoError as e:
        return str(e)
    except JobError as e:
        return f"job file cannot be read: {e}"
    return None


def correction_x(radius, target_deg, actual_deg, sign=1):
    """ΔX in mm for a remaining angle error."""
    return sign * radius * math.radians(actual_deg - target_deg)
