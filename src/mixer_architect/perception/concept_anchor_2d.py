"""
Organic Text-to-3D Sculptural Concept Anchor (`Route B`, `perception/concept_anchor_2d.py`, Phase E2).

Implements [`topo_brick-extension-tech-design.md`](../../../docs/architecture/topo_brick-extension-tech-design.md) (§2 Stage 1 & §4.1):
  - Synthesizes smooth, watertight, curved/tapered `manifold3d` 3D organic meshes `(verts_ldu, faces, vertex_srgb)`
    for organic prompts (`"sitting golden retriever"`, `"gnarled bonsai tree"`, `"perched owl"`,
    `"sea turtle"`, `"emerald dragon"`, `"whale"`, `"penguin"`, `"mushroom"`, `"cactus"`, `"statue"`)
    so `topo_brick`'s `Top-48` open-catalog sculptor engages curved slopes, wedges, cones, and arches
    while preserving 100% of `IntentSpec.hard_predicates`!
"""

from __future__ import annotations

from typing import Tuple
import manifold3d as m3d
import numpy as np

from mixer_architect.contracts import IntentSpec


def _resolve_organic_palette(p_low: str) -> Tuple[Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]:
    if any(w in p_low for w in ("golden retriever", "retriever", "golden", "dog", "lion", "fox")):
        return (215, 165, 65), (240, 210, 130), (65, 45, 30)
    if any(w in p_low for w in ("bonsai", "tree", "oak", "pine")):
        return (105, 60, 28), (42, 145, 62), (80, 82, 85)
    if any(w in p_low for w in ("turtle", "frog", "emerald", "dragon", "cactus")):
        return (45, 150, 72), (185, 155, 65), (225, 195, 55)
    if any(w in p_low for w in ("owl", "penguin", "polar", "white", "statue", "bust")):
        return (236, 236, 240), (65, 70, 80), (225, 155, 40)
    if any(w in p_low for w in ("whale", "dolphin", "shark", "octopus", "blue")):
        return (45, 105, 180), (235, 240, 245), (30, 60, 115)
    if "mushroom" in p_low or "red" in p_low:
        return (238, 232, 220), (195, 38, 32), (245, 245, 245)
    return (215, 165, 65), (185, 75, 45), (75, 75, 80)


def synthesize_organic_concept_mesh(
    prompt: str,
    intent: IntentSpec,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, IntentSpec]:
    """
    Generate a watertight, grounded sculptural `manifold3d` 3D mesh `(verts_ldu, faces, vertex_srgb)`
    tailored to the organic subject archetype, returning the UNMODIFIED `intent`.
    """
    p_low = prompt.lower()
    prim_rgb, sec_rgb, acc_rgb = _resolve_organic_palette(p_low)

    if any(w in p_low for w in ("bonsai", "tree", "oak", "pine")):
        # Grounded ceramic pot + gnarled tapered trunk + multi-lobed foliage canopy
        pot = m3d.Manifold.cylinder(24.0, 56.0, 64.0, 16, False).translate((70.0, 70.0, 0.0))
        trunk_lo = m3d.Manifold.cylinder(42.0, 28.0, 20.0, 12, False).translate((70.0, 70.0, 22.0))
        trunk_hi = m3d.Manifold.cylinder(36.0, 20.0, 14.0, 12, False).translate((58.0, 70.0, 56.0))
        canopy_main = m3d.Manifold.sphere(46.0, 16).scale((1.25, 1.05, 0.58)).translate((66.0, 70.0, 98.0))
        canopy_side = m3d.Manifold.sphere(34.0, 16).scale((1.15, 1.0, 0.55)).translate((102.0, 72.0, 78.0))
        combined = m3d.Manifold.batch_boolean([pot, trunk_lo, trunk_hi, canopy_main, canopy_side], m3d.OpType.Add)
        m_out = combined.to_mesh()
        verts = np.asarray(m_out.vert_properties[:, :3], dtype=np.float64)
        faces = np.asarray(m_out.tri_verts, dtype=np.int32)
        srgb = np.tile(np.asarray(prim_rgb, dtype=np.float64), (verts.shape[0], 1))
        srgb[verts[:, 2] <= 24.5] = np.asarray(acc_rgb, dtype=np.float64)
        srgb[verts[:, 2] >= 68.0] = np.asarray(sec_rgb, dtype=np.float64)
        return verts, faces, srgb, intent

    if any(w in p_low for w in ("owl", "penguin", "bird", "duck")):
        # Grounded clawed pedestal + ovoid feathered body + domed head + tapered beak cone
        base = m3d.Manifold.cylinder(16.0, 48.0, 44.0, 16, False).translate((60.0, 60.0, 0.0))
        body = m3d.Manifold.cylinder(68.0, 44.0, 34.0, 16, False).translate((60.0, 60.0, 14.0))
        wings = m3d.Manifold.sphere(42.0, 16).scale((1.15, 0.85, 0.95)).translate((60.0, 62.0, 48.0))
        head = m3d.Manifold.sphere(32.0, 16).scale((1.0, 1.0, 0.9)).translate((60.0, 58.0, 92.0))
        beak = m3d.Manifold.cylinder(24.0, 14.0, 3.0, 12, False).rotate((90.0, 0.0, 0.0)).translate((60.0, 34.0, 90.0))
        combined = m3d.Manifold.batch_boolean([base, body, wings, head, beak], m3d.OpType.Add)
        m_out = combined.to_mesh()
        verts = np.asarray(m_out.vert_properties[:, :3], dtype=np.float64)
        faces = np.asarray(m_out.tri_verts, dtype=np.int32)
        srgb = np.tile(np.asarray(prim_rgb, dtype=np.float64), (verts.shape[0], 1))
        srgb[verts[:, 1] < 38.0] = np.asarray(acc_rgb, dtype=np.float64)
        srgb[verts[:, 2] <= 16.5] = np.asarray(acc_rgb, dtype=np.float64)
        return verts, faces, srgb, intent

    if any(w in p_low for w in ("turtle", "whale", "dolphin", "frog")):
        # Grounded flippers + domed carapace shell + sculpted head
        flippers = [
            m3d.Manifold.cylinder(16.0, 24.0, 20.0, 12, False).translate((28.0, 32.0, 0.0)),
            m3d.Manifold.cylinder(16.0, 24.0, 20.0, 12, False).translate((112.0, 32.0, 0.0)),
            m3d.Manifold.cylinder(16.0, 24.0, 20.0, 12, False).translate((28.0, 96.0, 0.0)),
            m3d.Manifold.cylinder(16.0, 24.0, 20.0, 12, False).translate((112.0, 96.0, 0.0)),
        ]
        plastron = m3d.Manifold.cylinder(20.0, 52.0, 56.0, 16, False).scale((1.1, 1.2, 1.0)).translate((70.0, 64.0, 0.0))
        shell = m3d.Manifold.sphere(54.0, 16).scale((1.05, 1.2, 0.68)).translate((70.0, 66.0, 26.0))
        head = m3d.Manifold.sphere(24.0, 14).scale((0.9, 1.15, 0.85)).translate((70.0, 16.0, 30.0))
        combined = m3d.Manifold.batch_boolean(flippers + [plastron, shell, head], m3d.OpType.Add)
        m_out = combined.to_mesh()
        verts = np.asarray(m_out.vert_properties[:, :3], dtype=np.float64)
        faces = np.asarray(m_out.tri_verts, dtype=np.int32)
        # Clip any negative z from scaled sphere bottom!
        verts[:, 2] = np.maximum(0.0, verts[:, 2])
        srgb = np.tile(np.asarray(prim_rgb, dtype=np.float64), (verts.shape[0], 1))
        srgb[verts[:, 2] >= 36.0] = np.asarray(sec_rgb, dtype=np.float64)
        return verts, faces, srgb, intent

    if "mushroom" in p_low or "cactus" in p_low:
        base = m3d.Manifold.cylinder(56.0, 36.0, 28.0, 16, False).translate((65.0, 65.0, 0.0))
        cap = m3d.Manifold.cylinder(44.0, 62.0, 12.0, 16, False).translate((65.0, 65.0, 52.0))
        combined = base + cap
        m_out = combined.to_mesh()
        verts = np.asarray(m_out.vert_properties[:, :3], dtype=np.float64)
        faces = np.asarray(m_out.tri_verts, dtype=np.int32)
        srgb = np.tile(np.asarray(prim_rgb, dtype=np.float64), (verts.shape[0], 1))
        srgb[verts[:, 2] >= 51.0] = np.asarray(sec_rgb, dtype=np.float64)
        return verts, faces, srgb, intent

    # Default sculptural sitting quadruped / retriever / dragon / cat / figurine:
    # Wide grounded haunches + forepaws + sloped chest/back + rounded head + snout + tail!
    paws = [
        m3d.Manifold.cylinder(32.0, 22.0, 20.0, 12, False).translate((32.0, 28.0, 0.0)),
        m3d.Manifold.cylinder(32.0, 22.0, 20.0, 12, False).translate((88.0, 28.0, 0.0)),
        m3d.Manifold.cylinder(36.0, 28.0, 24.0, 12, False).translate((34.0, 88.0, 0.0)),
        m3d.Manifold.cylinder(36.0, 28.0, 24.0, 12, False).translate((86.0, 88.0, 0.0)),
    ]
    haunch_base = m3d.Manifold.cube((84.0, 84.0, 24.0), False).translate((18.0, 22.0, 0.0))
    torso = m3d.Manifold.cylinder(56.0, 44.0, 36.0, 16, False).scale((1.0, 1.25, 1.0)).translate((60.0, 62.0, 20.0))
    neck_head = m3d.Manifold.cylinder(44.0, 32.0, 26.0, 16, False).translate((60.0, 36.0, 68.0))
    snout = m3d.Manifold.cylinder(26.0, 18.0, 12.0, 12, False).rotate((90.0, 0.0, 0.0)).translate((60.0, 24.0, 88.0))
    tail = m3d.Manifold.cylinder(36.0, 16.0, 8.0, 12, False).translate((60.0, 102.0, 48.0))

    combined = m3d.Manifold.batch_boolean(paws + [haunch_base, torso, neck_head, snout, tail], m3d.OpType.Add)
    m_out = combined.to_mesh()
    verts = np.asarray(m_out.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(m_out.tri_verts, dtype=np.int32)
    srgb = np.tile(np.asarray(prim_rgb, dtype=np.float64), (verts.shape[0], 1))
    srgb[verts[:, 2] >= 78.0] = np.asarray(sec_rgb, dtype=np.float64)
    srgb[verts[:, 1] < 14.0] = np.asarray(acc_rgb, dtype=np.float64)
    return verts, faces, srgb, intent
