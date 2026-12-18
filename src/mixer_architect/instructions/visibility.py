"""
Box-level estimate of how much of a part the reader can see in a step image.

The camera here must match `instructionStepRenderer.ts`: orthographic, 35 degrees up and 35 degrees around,
in one of four quarter turns. For parts pressed on from below the model is turned over about the camera's
horizontal axis, so left stays left on the page. The Studio measures the real share again when it draws.
"""

from __future__ import annotations

import math
from typing import Dict, Iterable, List, Sequence, Tuple

import numpy as np

from mixer_architect.instructions.build_model import Box
from mixer_architect.instructions.contracts import Side

CAMERA_ELEVATION_DEG = 35.0
CAMERA_AZIMUTH_DEG = -55.0  # 35 degrees around from the model's front (-Y, Z up)
PIXEL_LDU = 3.0
_DEPTH_TOLERANCE = 0.75

Raster = Tuple[np.ndarray, np.ndarray]  # flat pixel indices, depth toward the camera


class View:
    """One camera over one fixed page area."""

    def __init__(self, boxes: Iterable[Box], quarter_turn: int, side: Side, margin_ldu: float = 260.0) -> None:
        el = math.radians(CAMERA_ELEVATION_DEG)
        az = math.radians(CAMERA_AZIMUTH_DEG + 90.0 * quarter_turn)
        toward = np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
        right = np.array([-math.sin(az), math.cos(az), 0.0])
        up = np.cross(toward, right)
        if side is Side.BELOW:  # half turn about the camera's horizontal axis
            toward, up = -toward, -up
        self.toward, self.right, self.up = toward, right, up

        corners = np.array(
            [[b[i], b[j], b[k]] for b in boxes for i in (0, 3) for j in (1, 4) for k in (2, 5)], dtype=float
        )
        sx, sy = corners @ right, corners @ up
        self._x0 = float(sx.min()) - margin_ldu
        self._y0 = float(sy.min()) - margin_ldu
        self._w = int((sx.max() + margin_ldu - self._x0) / PIXEL_LDU) + 2
        self._h = int((sy.max() + margin_ldu - self._y0) / PIXEL_LDU) + 2

    def empty_depth(self) -> np.ndarray:
        return np.full(self._w * self._h, -np.inf)

    def raster(self, boxes: Sequence[Box], lift: Tuple[float, float, float] = (0.0, 0.0, 0.0)) -> Raster:
        """Front surface of a group of boxes, found by casting one ray per pixel."""
        merged: Dict[str, List[np.ndarray]] = {"i": [], "d": []}
        for b in boxes:
            lo = np.array(b[:3], dtype=float) + lift
            hi = np.array(b[3:], dtype=float) + lift
            corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
            cx, cy = corners @ self.right, corners @ self.up
            ix = np.arange(
                max(0, int((cx.min() - self._x0) / PIXEL_LDU)),
                min(self._w, int((cx.max() - self._x0) / PIXEL_LDU) + 2),
            )
            iy = np.arange(
                max(0, int((cy.min() - self._y0) / PIXEL_LDU)),
                min(self._h, int((cy.max() - self._y0) / PIXEL_LDU) + 2),
            )
            if ix.size == 0 or iy.size == 0:
                continue
            gx, gy = np.meshgrid(self._x0 + (ix + 0.5) * PIXEL_LDU, self._y0 + (iy + 0.5) * PIXEL_LDU)
            near = np.full(gx.shape, np.inf)
            far = np.full(gx.shape, -np.inf)
            for axis in range(3):
                origin = gx * self.right[axis] + gy * self.up[axis]
                t1 = (lo[axis] - origin) / self.toward[axis]
                t2 = (hi[axis] - origin) / self.toward[axis]
                near = np.minimum(near, np.maximum(t1, t2))
                far = np.maximum(far, np.minimum(t1, t2))
            hit = near > far
            merged["i"].append((iy[:, None] * self._w + ix[None, :])[hit])
            merged["d"].append(near[hit])
        if not merged["i"]:
            return np.empty(0, dtype=np.int64), np.empty(0)
        idx, depth = np.concatenate(merged["i"]), np.concatenate(merged["d"])
        if len(merged["i"]) > 1:
            order = np.lexsort((-depth, idx))
            idx, depth = idx[order], depth[order]
            first = np.ones(idx.size, dtype=bool)
            first[1:] = idx[1:] != idx[:-1]
            idx, depth = idx[first], depth[first]
        return idx, depth


def paint(buffer: np.ndarray, raster: Raster) -> None:
    idx, depth = raster
    buffer[idx] = np.maximum(buffer[idx], depth)


def visible_share(buffer: np.ndarray, raster: Raster) -> float:
    """Share of the raster's own outline that nothing else covers."""
    idx, depth = raster
    if idx.size == 0:
        return 0.0
    return float(np.count_nonzero(depth >= buffer[idx] - _DEPTH_TOLERANCE)) / float(idx.size)
