#!/usr/bin/env python3
"""
Blinded Human Recognition Trial Pack Builder (`scripts/build_blinded_recognition_pack.py`, `Phase X5.2` & `Phase Z5.1`).

Implements `airplane-assessment-22Nov.md` (§5), `usability-study-protocol.md` (§2.1–2.2), and
`remediation-plan-uat-26nov.md` (`Z5.1` / `App. A Z5.3`):
  1. Builds two independent, randomized, unbadged participant packs:
       - `static_starting_view/`: Unattended starting-view PNG renders (`azimuth=215°`, `elevation=28°`)
         with zero prompt labels, zero filenames, and zero UI badges.
       - `rotatable_webgl/`: Self-contained offline WebGL (`gl.DEPTH_TEST`) 3D `.dat` triangle + edge viewer
         HTML + sanitized `.mpd` files with ALL semantic `0 FILE` submodel names, `.dat` part IDs, `0 Name:`,
         and `0 !MIXER_*` tags scrubbed to opaque buffers (`0` pre-lock label/filename hints).
  2. Keeps `v060_baseline_biplane`, `v070_upgraded_biplane`, and `v070_swept_wing_airliner` separately
     identifiable alongside architectural/vehicle distractors ONLY inside `answer_key.secret.json`.
  3. Preserves the published two-stage participant response instrument (`usability-study-protocol.md` §2.2 &
     `scripts/score_blinded_responses.py`): Stage 1 locks `verbatim_free_text` (`readOnly`), then Stage 2 reveals
     `Intended category:` and records `expectation_match_1_to_5` (`1–5`), keeping `human_recognition_status: "UNMEASURED"`.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import random
import re
import sys
from typing import Any, Dict, List, Tuple
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT / "vendor") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "vendor"))

from mixer_architect.contracts import (  # noqa: E402
    ArchitectRequest,
    CatalogLicensePolicy,
    FoundationPolicySpec,
    LocalityPolicy,
)
from mixer_architect.coordinator import JobExecutionContext  # noqa: E402
from mixer_architect.default_pipeline import execute_architect_pipeline  # noqa: E402
from mixer_architect.scene_reconstructor import reconstruct_assembly_from_mpd_strict  # noqa: E402
from mixer_architect.verification.dual_renderer import (  # noqa: E402
    extract_assembly_world_triangles,
    render_unbadged_studio_starting_view,
)

PREDEFINED_AIRCRAFT_HIT_TERMS: Tuple[str, ...] = (
    "plane",
    "airplane",
    "aeroplane",
    "aircraft",
    "biplane",
    "prop plane",
    "propeller plane",
    "jet",
    "jetliner",
    "airliner",
    "passenger plane",
    "glider",
    "sailplane",
    "fighter",
    "fighter jet",
    "fighter plane",
)


def scrub_mpd_semantic_identifiers(raw_mpd: str, trial_token: str) -> str:
    """
    Strip semantic `0 FILE <name>.ldr` identifiers, `0 Name:`, `0 Author:`, and `0 !MIXER_*` comments
    so rotatable viewer participants cannot infer the subject from submodel/file names!
    """
    file_names: List[str] = []
    for ln in raw_mpd.splitlines():
        s = ln.strip()
        if s.upper().startswith("0 FILE "):
            orig = s[7:].strip()
            if orig and orig not in file_names:
                file_names.append(orig)

    mapping: Dict[str, str] = {}
    for idx, orig in enumerate(file_names):
        mapping[orig] = f"{trial_token}_part_{idx:02d}.ldr"
        mapping[orig.lower()] = f"{trial_token}_part_{idx:02d}.ldr"

    out_lines: List[str] = []
    for ln in raw_mpd.splitlines():
        s = ln.strip()
        low = s.lower()
        if low.startswith("0 file "):
            orig = s[7:].strip()
            out_lines.append(f"0 FILE {mapping.get(orig, mapping.get(orig.lower(), f'{trial_token}.ldr'))}")
            continue
        if low.startswith(("0 !mixer_", "0 name:", "0 author:", "0 //", "0 title:")):
            continue
        if s.startswith("1 "):
            toks = s.split(None, 14)
            if len(toks) == 15:
                ref = toks[14].strip()
                if ref in mapping or ref.lower() in mapping:
                    toks[14] = mapping.get(ref, mapping.get(ref.lower(), ref))
                    out_lines.append(" ".join(toks))
                    continue
        out_lines.append(ln)
    return "\n".join(out_lines) + "\n"


def _extract_opaque_3d_webgl_buffers(sanitized_mpd: str) -> Dict[str, Any]:
    """
    Extract world-space `.dat` triangles, face normals, `LDConfig` sRGB colors, and structural crease edges
    in Studio's exact Three.js Strategy 2 `+Y`-up world basis `V_Three = (X_tb, Z_tb, Y_tb)` (`LDrawTransforms.ts`
    `S = diag(1, -1, 1)`, `det = -1`, reversed vertex winding `(v0, v2, v1)`) as compact Base64 binary buffers
    with zero `.dat` part IDs or semantic names (`Phase R2` / `UAT-007`).
    """
    recon = reconstruct_assembly_from_mpd_strict(sanitized_mpd, allow_empty_scene=True)
    tris_tb, tri_srgb, _tri_alpha = extract_assembly_world_triangles(recon.assembly)
    if tris_tb.shape[0] == 0:
        empty_b64 = base64.b64encode(b"").decode("ascii")
        return {
            "tri_count": 0,
            "edge_vertex_count": 0,
            "center": [0.0, 0.0, 0.0],
            "half_extents": [20.0, 20.0, 20.0],
            "radius": 60.0,
            "pos_b64": empty_b64,
            "nrm_b64": empty_b64,
            "col_b64": empty_b64,
            "edge_b64": empty_b64,
        }

    # Map `(X_tb, Y_tb, Z_tb) -> (X_tb, Z_tb, Y_tb)` and swap `(v0, v1, v2) -> (v0, v2, v1)` (`det = -1`)
    tris_3js = np.ascontiguousarray(tris_tb[:, [0, 2, 1], :][:, :, [0, 2, 1]], dtype=np.float64)
    pts_flat = tris_3js.reshape(-1, 3)
    bmin = np.min(pts_flat, axis=0)
    bmax = np.max(pts_flat, axis=0)
    center = 0.5 * (bmin + bmax)
    half_extents = np.maximum(0.5 * (bmax - bmin), 1.0)
    centered_tris = (tris_3js - center[None, None, :]).astype(np.float32)
    radius = float(max(24.0, np.max(np.linalg.norm(centered_tris.reshape(-1, 3), axis=1))))

    e1 = centered_tris[:, 1, :] - centered_tris[:, 0, :]
    e2 = centered_tris[:, 2, :] - centered_tris[:, 0, :]
    fn = np.cross(e1, e2)
    fn_len = np.linalg.norm(fn, axis=1, keepdims=True)
    valid = fn_len[:, 0] > 1e-5
    centered_tris = centered_tris[valid]
    tri_srgb_v = np.clip(np.round(tri_srgb[valid]), 0, 255).astype(np.uint8)
    fn = (fn[valid] / np.maximum(fn_len[valid], 1e-8)).astype(np.float32)

    n_t = int(centered_tris.shape[0])
    pos_arr = np.ascontiguousarray(centered_tris.reshape(n_t * 3, 3), dtype="<f4")
    nrm_arr = np.ascontiguousarray(np.repeat(fn, 3, axis=0), dtype="<f4")
    col_arr = np.ascontiguousarray(np.repeat(tri_srgb_v, 3, axis=0), dtype=np.uint8)

    # Extract sharp structural feature / boundary edges (`dot(n1, n2) < 0.82` or single-incident edge)
    q_verts = np.round(centered_tris * 2.0).astype(np.int32)
    edge_map: Dict[Tuple[Tuple[int, int, int], Tuple[int, int, int]], List[int]] = {}
    edge_pts_map: Dict[Tuple[Tuple[int, int, int], Tuple[int, int, int]], Tuple[np.ndarray, np.ndarray]] = {}
    for ti in range(n_t):
        qv = q_verts[ti]
        rv = centered_tris[ti]
        for a, b in ((0, 1), (1, 2), (2, 0)):
            ka = (int(qv[a, 0]), int(qv[a, 1]), int(qv[a, 2]))
            kb = (int(qv[b, 0]), int(qv[b, 1]), int(qv[b, 2]))
            if ka == kb:
                continue
            ek = (ka, kb) if ka < kb else (kb, ka)
            lst = edge_map.get(ek)
            if lst is None:
                edge_map[ek] = [ti]
                edge_pts_map[ek] = (rv[a], rv[b])
            elif len(lst) < 2:
                lst.append(ti)

    feature_segs: List[np.ndarray] = []
    for ek, t_list in edge_map.items():
        keep = False
        if len(t_list) == 1:
            keep = True
        else:
            dot_n = abs(float(np.dot(fn[t_list[0]], fn[t_list[1]])))
            if dot_n < 0.82:
                keep = True
        if keep:
            pa, pb = edge_pts_map[ek]
            feature_segs.append(pa)
            feature_segs.append(pb)

    edge_arr = (
        np.ascontiguousarray(np.vstack(feature_segs), dtype="<f4")
        if feature_segs
        else np.zeros((0, 3), dtype="<f4")
    )

    return {
        "tri_count": n_t,
        "edge_vertex_count": int(edge_arr.shape[0]),
        "center": [round(float(c), 3) for c in center],
        "half_extents": [round(float(h), 3) for h in half_extents],
        "radius": round(radius, 3),
        "pos_b64": base64.b64encode(pos_arr.tobytes()).decode("ascii"),
        "nrm_b64": base64.b64encode(nrm_arr.tobytes()).decode("ascii"),
        "col_b64": base64.b64encode(col_arr.tobytes()).decode("ascii"),
        "edge_b64": base64.b64encode(edge_arr.tobytes()).decode("ascii"),
    }


def _build_interactive_trial_html(
    trial_id: str,
    sanitized_mpd: str,
    intended_reveal_label: str,
    pack_sha256: str = "",
    default_response_origin: str = "HUMAN_PARTICIPANT",
) -> str:
    geom = _extract_opaque_3d_webgl_buffers(sanitized_mpd)
    label_b64 = base64.b64encode(intended_reveal_label.encode("utf-8")).decode("ascii")
    geom_json = json.dumps(geom, separators=(",", ":"))
    trial_json = json.dumps(trial_id)
    pack_sha_json = json.dumps(pack_sha256)
    origin_json = json.dumps(default_response_origin)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Trial {trial_id}</title>
  <style>
    body {{ margin: 0; font-family: system-ui, sans-serif; background: #0f172a; color: #f8fafc; display: grid; grid-template-columns: 1fr 340px; height: 100vh; }}
    #canvas-wrap {{ position: relative; overflow: hidden; background: #0f172a; }}
    canvas {{ width: 100%; height: 100%; display: block; cursor: grab; touch-action: none; }}
    canvas:active {{ cursor: grabbing; }}
    #hud-controls {{ position: absolute; left: 14px; bottom: 14px; display: flex; gap: 8px; align-items: center; }}
    #hud-controls button {{ background: rgba(30, 41, 59, 0.9); border: 1px solid #475569; color: #e2e8f0; padding: 6px 10px; border-radius: 6px; font-size: 12px; cursor: pointer; }}
    aside {{ padding: 20px; background: #1e293b; border-left: 1px solid #334155; display: flex; flex-direction: column; gap: 14px; }}
    input, select, button {{ padding: 8px 10px; border-radius: 6px; border: 1px solid #475569; background: #0f172a; color: #f8fafc; font-size: 14px; }}
    button {{ background: #0284c7; border: none; font-weight: 600; cursor: pointer; }}
    button:disabled {{ opacity: 0.55; cursor: default; }}
    #stage2 {{ display: none; border-top: 1px solid #334155; padding-top: 14px; }}
  </style>
</head>
<body>
  <div id="canvas-wrap">
    <canvas id="gl" data-testid="blinded-webgl-canvas"></canvas>
    <div id="hud-controls">
      <button id="resetView" type="button">Reset view</button>
    </div>
  </div>
  <aside>
    <h2>Trial <code>{trial_id}</code></h2>
    <p>Drag on the 3D model to orbit freely and scroll to zoom. Do not use external hints.</p>
    <div id="stage1">
      <label for="freeText">1. In 1–4 words, what object is this brick model?</label>
      <input id="freeText" type="text" placeholder="Type your spontaneous answer…" autocomplete="off" />
      <button id="lockStage1" type="button">Lock Answer &amp; Continue</button>
    </div>
    <div id="stage2">
      <p>Intended category: <strong id="revealLabel"></strong></p>
      <label for="expectScore">2. How well does this model match what you would expect (1 = Not at all, 5 = Unmistakable)?</label>
      <select id="expectScore">
        <option value="5">5 — Unmistakable</option>
        <option value="4">4 — Clear match</option>
        <option value="3" selected>3 — Partial / recognizable after hint</option>
        <option value="2">2 — Weak resemblance</option>
        <option value="1">1 — Does not match at all</option>
      </select>
      <button id="exportJson" type="button">Download Trial Response JSON</button>
    </div>
  </aside>
  <script>
    const GEOM = {geom_json};
    const REVEAL_B64 = {json.dumps(label_b64)};

    function b64ToBytes(b64) {{
      if (!b64) return new Uint8Array(0);
      const bin = atob(b64);
      const out = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
      return out;
    }}

    const posBytes = b64ToBytes(GEOM.pos_b64);
    const nrmBytes = b64ToBytes(GEOM.nrm_b64);
    const colBytes = b64ToBytes(GEOM.col_b64);
    const edgeBytes = b64ToBytes(GEOM.edge_b64);
    const positions = new Float32Array(posBytes.buffer);
    const normals = new Float32Array(nrmBytes.buffer);
    const colorsU8 = colBytes;
    const edgePositions = new Float32Array(edgeBytes.buffer);

    const DEFAULT_AZ_DEG = 215.0;
    const DEFAULT_EL_DEG = 28.0;
    const FOV_Y_RAD = 45.0 * Math.PI / 180.0;
    let azimuthDeg = DEFAULT_AZ_DEG;
    let elevationDeg = DEFAULT_EL_DEG;
    let zoomScale = 1.0;

    const cv = document.getElementById('gl');
    const gl = cv.getContext('webgl', {{ antialias: true, preserveDrawingBuffer: true }});

    function computeCameraBasis(azDeg, elDeg) {{
      // Exact mirror of `SceneManager.fitCameraToModelBounds` (`SceneManager.ts` L497-508) in Three.js `+Y`-up space
      const az = azDeg * Math.PI / 180.0;
      const el = elDeg * Math.PI / 180.0;
      const dx = Math.sin(az) * Math.cos(el);
      const dy = Math.sin(el);
      const dz = Math.cos(az) * Math.cos(el);
      const dl = Math.hypot(dx, dy, dz) || 1.0;
      const dir = [dx / dl, dy / dl, dz / dl];
      const fx = -dir[0], fy = -dir[1], fz = -dir[2];
      let ux = 0, uy = 1, uz = 0;
      if (Math.abs(fy) > 0.99) {{ ux = 0; uy = 0; uz = 1; }}
      let rx = fy * uz - fz * uy;
      let ry = fz * ux - fx * uz;
      let rz = fx * uy - fy * ux;
      const rl = Math.hypot(rx, ry, rz) || 1.0;
      rx /= rl; ry /= rl; rz /= rl;
      let vux = ry * fz - rz * fy;
      let vuy = rz * fx - rx * fz;
      let vuz = rx * fy - ry * fx;
      const ul = Math.hypot(vux, vuy, vuz) || 1.0;
      vux /= ul; vuy /= ul; vuz /= ul;
      return {{ dir, fwd: [fx, fy, fz], right: [rx, ry, rz], up: [vux, vuy, vuz] }};
    }}

    function buildMvpMatrix(aspect) {{
      const {{ dir, fwd, right, up }} = computeCameraBasis(azimuthDeg, elevationDeg);
      const tanHalfV = Math.tan(FOV_Y_RAD * 0.5);
      const tanHalfH = tanHalfV * Math.max(0.2, aspect);
      const maxAllowedNdc = Math.min(0.84, 1.0 / 1.22);
      const hx = (GEOM.half_extents && GEOM.half_extents[0]) || GEOM.radius;
      const hy = (GEOM.half_extents && GEOM.half_extents[1]) || GEOM.radius;
      const hz = (GEOM.half_extents && GEOM.half_extents[2]) || GEOM.radius;

      let requiredDist = 40.0;
      let maxW = 0.0;
      for (const sx of [-hx, hx]) {{
        for (const sy of [-hy, hy]) {{
          for (const sz of [-hz, hz]) {{
            const u = Math.abs(sx * right[0] + sy * right[1] + sz * right[2]);
            const v = Math.abs(sx * up[0] + sy * up[1] + sz * up[2]);
            const w = sx * dir[0] + sy * dir[1] + sz * dir[2];
            maxW = Math.max(maxW, Math.abs(w));
            const dH = w + u / Math.max(1e-4, maxAllowedNdc * tanHalfH);
            const dV = w + v / Math.max(1e-4, maxAllowedNdc * tanHalfV);
            requiredDist = Math.max(requiredDist, dH, dV);
          }}
        }}
      }}

      const dist = requiredDist / Math.max(0.35, Math.min(3.5, zoomScale));
      const eye = [dir[0] * dist, dir[1] * dist, dir[2] * dist];
      const near = Math.max(0.5, (dist - maxW) * 0.08);
      const far = Math.max(10000.0, (dist + maxW) * 8.0);

      const f = 1.0 / tanHalfV;
      const nf = 1.0 / (near - far);
      const p00 = f / Math.max(0.2, aspect);
      const p11 = f;
      const p22 = (far + near) * nf;
      const p23 = -1.0;
      const p32 = (2.0 * far * near) * nf;

      // View matrix (Three.js +Y up world -> camera space: +X=right, +Y=up, -Z=fwd)
      const v00 = right[0], v10 = right[1], v20 = right[2], v30 = -(right[0]*eye[0] + right[1]*eye[1] + right[2]*eye[2]);
      const v01 = up[0],    v11 = up[1],    v21 = up[2],    v31 = -(up[0]*eye[0]    + up[1]*eye[1]    + up[2]*eye[2]);
      const v02 = -fwd[0],  v12 = -fwd[1],  v22 = -fwd[2],  v32 =  (fwd[0]*eye[0]   + fwd[1]*eye[1]   + fwd[2]*eye[2]);

      return new Float32Array([
        p00 * v00, p11 * v01, p22 * v02, p23 * v02,
        p00 * v10, p11 * v11, p22 * v12, p23 * v12,
        p00 * v20, p11 * v21, p22 * v22, p23 * v22,
        p00 * v30, p11 * v31, p22 * v32 + p32, p23 * v32
      ]);
    }}

    let triProg = null, edgeProg = null, posBuf = null, nrmBuf = null, colBuf = null, edgeBuf = null;
    if (gl && GEOM.tri_count > 0) {{
      const compile = (type, src) => {{
        const sh = gl.createShader(type);
        gl.shaderSource(sh, src);
        gl.compileShader(sh);
        return sh;
      }};
      const link = (vsSrc, fsSrc) => {{
        const p = gl.createProgram();
        gl.attachShader(p, compile(gl.VERTEX_SHADER, vsSrc));
        gl.attachShader(p, compile(gl.FRAGMENT_SHADER, fsSrc));
        gl.linkProgram(p);
        return p;
      }};
      triProg = link(
        `attribute vec3 aPos;
         attribute vec3 aNrm;
         attribute vec3 aCol;
         uniform mat4 uMvp;
         uniform vec3 uFwd;
         varying vec3 vCol;
         void main() {{
           vec3 n = normalize(aNrm);
           if (dot(n, -uFwd) < 0.0) n = -n;
           vec3 sun = normalize(vec3(0.45, 0.72, -0.55));
           float ndl = max(dot(n, sun), 0.0);
           float hemi = 0.5 * (n.y + 1.0);
           float lit = 0.38 + 0.50 * ndl + 0.16 * hemi;
           vCol = clamp(aCol * lit, 0.0, 1.0);
           gl_Position = uMvp * vec4(aPos, 1.0);
         }}`,
        `precision mediump float;
         varying vec3 vCol;
         void main() {{ gl_FragColor = vec4(vCol, 1.0); }}`
      );
      edgeProg = link(
        `attribute vec3 aPos;
         uniform mat4 uMvp;
         void main() {{
           vec4 cp = uMvp * vec4(aPos, 1.0);
           cp.z -= 0.0012 * cp.w;
           gl_Position = cp;
         }}`,
        `precision mediump float;
         void main() {{ gl_FragColor = vec4(0.08, 0.11, 0.17, 0.85); }}`
      );

      posBuf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
      gl.bufferData(gl.ARRAY_BUFFER, positions, gl.STATIC_DRAW);

      nrmBuf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, nrmBuf);
      gl.bufferData(gl.ARRAY_BUFFER, normals, gl.STATIC_DRAW);

      colBuf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, colBuf);
      gl.bufferData(gl.ARRAY_BUFFER, colorsU8, gl.STATIC_DRAW);

      if (GEOM.edge_vertex_count > 0) {{
        edgeBuf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, edgeBuf);
        gl.bufferData(gl.ARRAY_BUFFER, edgePositions, gl.STATIC_DRAW);
      }}
    }}

    function draw() {{
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      const w = Math.max(2, Math.floor(cv.clientWidth * dpr));
      const h = Math.max(2, Math.floor(cv.clientHeight * dpr));
      if (cv.width !== w || cv.height !== h) {{ cv.width = w; cv.height = h; }}

      if (gl && triProg && GEOM.tri_count > 0) {{
        gl.viewport(0, 0, w, h);
        gl.enable(gl.DEPTH_TEST);
        gl.depthFunc(gl.LEQUAL);
        gl.clearColor(0.059, 0.090, 0.165, 1.0);
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

        const mvp = buildMvpMatrix(w / h);
        const {{ fwd }} = computeCameraBasis(azimuthDeg, elevationDeg);

        gl.useProgram(triProg);
        gl.uniformMatrix4fv(gl.getUniformLocation(triProg, 'uMvp'), false, mvp);
        gl.uniform3fv(gl.getUniformLocation(triProg, 'uFwd'), new Float32Array(fwd));

        const locPos = gl.getAttribLocation(triProg, 'aPos');
        gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
        gl.enableVertexAttribArray(locPos);
        gl.vertexAttribPointer(locPos, 3, gl.FLOAT, false, 0, 0);

        const locNrm = gl.getAttribLocation(triProg, 'aNrm');
        gl.bindBuffer(gl.ARRAY_BUFFER, nrmBuf);
        gl.enableVertexAttribArray(locNrm);
        gl.vertexAttribPointer(locNrm, 3, gl.FLOAT, false, 0, 0);

        const locCol = gl.getAttribLocation(triProg, 'aCol');
        gl.bindBuffer(gl.ARRAY_BUFFER, colBuf);
        gl.enableVertexAttribArray(locCol);
        gl.vertexAttribPointer(locCol, 3, gl.UNSIGNED_BYTE, true, 0, 0);

        gl.drawArrays(gl.TRIANGLES, 0, GEOM.tri_count * 3);

        if (edgeBuf && GEOM.edge_vertex_count > 0) {{
          gl.useProgram(edgeProg);
          gl.uniformMatrix4fv(gl.getUniformLocation(edgeProg, 'uMvp'), false, mvp);
          const locE = gl.getAttribLocation(edgeProg, 'aPos');
          gl.bindBuffer(gl.ARRAY_BUFFER, edgeBuf);
          gl.enableVertexAttribArray(locE);
          gl.vertexAttribPointer(locE, 3, gl.FLOAT, false, 0, 0);
          gl.drawArrays(gl.LINES, 0, GEOM.edge_vertex_count);
        }}
      }}
    }}

    let dragging = false, lx = 0, ly = 0;
    cv.addEventListener('pointerdown', e => {{ dragging = true; lx = e.clientX; ly = e.clientY; cv.setPointerCapture(e.pointerId); }});
    cv.addEventListener('pointerup', () => {{ dragging = false; }});
    cv.addEventListener('pointercancel', () => {{ dragging = false; }});
    cv.addEventListener('pointermove', e => {{
      if (!dragging) return;
      azimuthDeg = (azimuthDeg - (e.clientX - lx) * 0.65) % 360.0;
      elevationDeg = Math.max(-80.0, Math.min(80.0, elevationDeg + (e.clientY - ly) * 0.55));
      lx = e.clientX; ly = e.clientY;
      draw();
    }});
    cv.addEventListener('wheel', e => {{
      e.preventDefault();
      zoomScale = Math.max(0.45, Math.min(3.0, zoomScale * (e.deltaY < 0 ? 1.1 : 0.91)));
      draw();
    }}, {{ passive: false }});
    document.getElementById('resetView').onclick = () => {{
      azimuthDeg = DEFAULT_AZ_DEG;
      elevationDeg = DEFAULT_EL_DEG;
      zoomScale = 1.0;
      draw();
    }};
    window.addEventListener('resize', draw);
    window.__TRIAL_VIEWER__ = {{
      renderer: gl ? 'WEBGL_DEPTH_TEST' : 'UNAVAILABLE',
      triangleCount: GEOM.tri_count,
      edgeVertexCount: GEOM.edge_vertex_count,
      getState: () => ({{ azimuthDeg, elevationDeg, zoomScale }}),
      setOrbitDeg: (az, el, z = 1.0) => {{ azimuthDeg = az; elevationDeg = el; zoomScale = z; draw(); }}
    }};
    draw();

    document.getElementById('lockStage1').onclick = () => {{
      const val = document.getElementById('freeText').value.trim();
      if (!val) return;
      document.getElementById('freeText').readOnly = true;
      document.getElementById('lockStage1').disabled = true;
      document.getElementById('revealLabel').textContent = atob(REVEAL_B64);
      document.getElementById('stage2').style.display = 'block';
    }};
    document.getElementById('exportJson').onclick = () => {{
      const params = new URLSearchParams(window.location.search || '');
      const rec = {{
        trial_id: {trial_json},
        condition: 'ROTATABLE_WEBGL',
        assigned_condition: 'ROTATABLE_WEBGL',
        pack_sha256: {pack_sha_json},
        study_session_id: params.get('session') || '',
        participant_id: params.get('participant') || '',
        response_origin: params.get('origin') || {origin_json},
        verbatim_free_text: document.getElementById('freeText').value.trim(),
        expectation_match_1_to_5: parseInt(document.getElementById('expectScore').value, 10)
      }};
      const blob = new Blob([JSON.stringify(rec, null, 2)], {{ type: 'application/json' }});
      const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `{trial_id}_response.json`; a.click();
    }};
  </script>
</body>
</html>
"""


def build_blinded_recognition_pack(out_dir: Path, seed: int = 20261122) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    part_dir = out_dir / "participant_pack"
    static_dir = part_dir / "static_starting_view"
    rot_dir = part_dir / "rotatable_webgl"
    static_dir.mkdir(parents=True, exist_ok=True)
    rot_dir.mkdir(parents=True, exist_ok=True)

    # 1. Assemble stimuli keeping baseline biplane, upgraded biplane, and swept-wing airliner separately identifiable!
    stimuli: List[Dict[str, str]] = []

    baseline_fixture = REPO_ROOT / "tests" / "fixtures" / "airplane_v060_baseline" / "airplane_tabletop_87.mpd"
    if baseline_fixture.is_file():
        stimuli.append(
            {
                "archetype_id": "v060_baseline_biplane",
                "is_aircraft": "true",
                "intended_category": "airplane",
                "mpd_text": baseline_fixture.read_text(encoding="utf-8"),
            }
        )

    v082_fixture = REPO_ROOT / "tests" / "fixtures" / "airplane_v082_calibrated" / "airplane_calibrated_tabletop.mpd"
    if v082_fixture.is_file():
        stimuli.append(
            {
                "archetype_id": "upgraded_v082_sculpted_biplane",
                "is_aircraft": "true",
                "intended_category": "airplane",
                "mpd_text": v082_fixture.read_text(encoding="utf-8"),
            }
        )

    gen_specs = [
        ("v070_upgraded_biplane", True, "airplane", "biplane"),
        ("v070_swept_wing_airliner", True, "airplane", "commercial airliner"),
        ("distractor_gable_cottage", False, "cottage house", "gable cottage"),
        ("distractor_cog_ship", False, "sailing ship", "medieval cog ship"),
        ("distractor_lighthouse", False, "lighthouse tower", "coastal lighthouse"),
    ]
    for arch_id, is_air, intended_cat, prompt in gen_specs:
        req = ArchitectRequest(
            request_id=f"study-{arch_id[:18]}",
            text_prompt=prompt,
            foundation_policy=FoundationPolicySpec.TABLE_FRICTION_ONLY,
            catalog_license_policy=CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG,
            locality_policy=LocalityPolicy.OFFLINE,
            scale_preset="CALIBRATED",
        )
        res = execute_architect_pipeline(JobExecutionContext(job_id=f"job-{arch_id}", request=req))
        if res.mpd_text:
            stimuli.append(
                {
                    "archetype_id": arch_id,
                    "is_aircraft": "true" if is_air else "false",
                    "intended_category": intended_cat,
                    "mpd_text": res.mpd_text,
                }
            )

    rng_static = random.Random(seed)
    rng_rot = random.Random(seed + 9973)

    static_order = list(stimuli)
    rot_order = list(stimuli)
    rng_static.shuffle(static_order)
    rng_rot.shuffle(rot_order)

    secret_trials: Dict[str, Dict[str, Any]] = {}
    static_manifest: List[Dict[str, str]] = []
    rot_manifest: List[Dict[str, str]] = []

    # 2. Emit Static Starting-View Pack (unbadged, opaque trial IDs)
    for idx, stim in enumerate(static_order, start=1):
        tok = hashlib.sha256(f"static:{seed}:{idx}:{stim['archetype_id']}".encode("utf-8")).hexdigest()[:8]
        trial_id = f"S-{idx:02d}-{tok}"
        clean_mpd = scrub_mpd_semantic_identifiers(stim["mpd_text"], f"s_{tok}")
        start_img = render_unbadged_studio_starting_view(clean_mpd, width=720, height=540)
        img_name = f"{trial_id}.png"
        start_img.save(static_dir / img_name, format="PNG")

        static_manifest.append({"trial_id": trial_id, "condition": "STATIC_STARTING_VIEW", "stimulus_file": img_name})
        secret_trials[trial_id] = {
            "condition": "STATIC_STARTING_VIEW",
            "archetype_id": stim["archetype_id"],
            "is_aircraft": stim["is_aircraft"] == "true",
            "intended_category": stim["intended_category"],
        }

    # 3. Compute deterministic `pack_sha256` over trial IDs and scrubbed stimulus digests before emitting HTML/manifests
    rot_prepared: List[Tuple[str, str, Dict[str, str]]] = []
    pack_hasher = hashlib.sha256()
    for m_entry in static_manifest:
        s_bytes = (static_dir / m_entry["stimulus_file"]).read_bytes()
        pack_hasher.update(f"{m_entry['trial_id']}:{hashlib.sha256(s_bytes).hexdigest()}\n".encode("utf-8"))
    for idx, stim in enumerate(rot_order, start=1):
        tok = hashlib.sha256(f"rot:{seed}:{idx}:{stim['archetype_id']}".encode("utf-8")).hexdigest()[:8]
        trial_id = f"R-{idx:02d}-{tok}"
        clean_mpd = scrub_mpd_semantic_identifiers(stim["mpd_text"], f"r_{tok}")
        rot_prepared.append((trial_id, clean_mpd, stim))
        pack_hasher.update(f"{trial_id}:{hashlib.sha256(clean_mpd.encode('utf-8')).hexdigest()}\n".encode("utf-8"))
    pack_sha256 = pack_hasher.hexdigest()

    # Emit Rotatable WebGL Pack (independent randomization, scrubbed `.mpd` + unbadged 3D WebGL HTML bound to `pack_sha256`)
    for trial_id, clean_mpd, stim in rot_prepared:
        mpd_name = f"{trial_id}.mpd"
        html_name = f"{trial_id}.html"
        (rot_dir / mpd_name).write_text(clean_mpd, encoding="utf-8")
        (rot_dir / html_name).write_text(
            _build_interactive_trial_html(trial_id, clean_mpd, stim["intended_category"], pack_sha256=pack_sha256),
            encoding="utf-8",
        )

        rot_manifest.append(
            {
                "trial_id": trial_id,
                "condition": "ROTATABLE_WEBGL",
                "viewer_html": html_name,
                "sanitized_mpd": mpd_name,
            }
        )
        secret_trials[trial_id] = {
            "condition": "ROTATABLE_WEBGL",
            "archetype_id": stim["archetype_id"],
            "is_aircraft": stim["is_aircraft"] == "true",
            "intended_category": stim["intended_category"],
        }

    # Verify zero semantic leakage in participant_pack (`.mpd`, `.json`, AND `.html`!)
    forbidden_leaks = re.compile(r"\b(airplane|biplane|airliner|cottage|lighthouse|cog_ship|fuselage)\b", re.I)
    for p_file in part_dir.rglob("*"):
        if p_file.is_file() and p_file.suffix in (".mpd", ".json", ".html"):
            txt = p_file.read_text(encoding="utf-8")
            if forbidden_leaks.search(txt):
                raise RuntimeError(f"Blinding check failed — semantic leak detected in {p_file.name}")

    template_sheet = {
        "pack_sha256": pack_sha256,
        "instructions": (
            "Complete Stage 1 (verbatim_free_text) for each trial BEFORE viewing Stage 2 "
            "(intended category & expectation_match_1_to_5). Assign independent participant groups to "
            "STATIC_STARTING_VIEW vs ROTATABLE_WEBGL."
        ),
        "static_starting_view_trials": static_manifest,
        "rotatable_webgl_trials": rot_manifest,
        "response_row_schema": {
            "study_session_id": "STUDY-2026-11-S01",
            "participant_id": "P01",
            "assigned_condition": "STATIC_STARTING_VIEW",
            "pack_sha256": pack_sha256,
            "response_origin": "HUMAN_PARTICIPANT",
            "trial_id": "S-01-xxxxxxxx",
            "condition": "STATIC_STARTING_VIEW",
            "verbatim_free_text": "",
            "expectation_match_1_to_5": 3,
        },
    }
    (part_dir / "trial_sheet_template.json").write_text(json.dumps(template_sheet, indent=2) + "\n", encoding="utf-8")

    key_payload = {
        "schema_version": "2.0",
        "pack_sha256": pack_sha256,
        "human_recognition_status": "UNMEASURED",
        "seed": seed,
        "accepted_aircraft_hit_terms": list(PREDEFINED_AIRCRAFT_HIT_TERMS),
        "trials": secret_trials,
    }
    key_path = out_dir / "answer_key.secret.json"
    key_path.write_text(json.dumps(key_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    return {
        "pack_sha256": pack_sha256,
        "human_recognition_status": "UNMEASURED",
        "stimuli_count": len(stimuli),
        "static_trials": len(static_manifest),
        "rotatable_trials": len(rot_manifest),
        "participant_pack_dir": str(part_dir),
        "secret_key_path": str(key_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build blinded static & rotatable recognition trial packs.")
    parser.add_argument("--output-dir", type=Path, required=True, help="Output directory for blinded study pack.")
    parser.add_argument("--seed", type=int, default=20261122, help="Deterministic shuffle seed.")
    args = parser.parse_args()
    summary = build_blinded_recognition_pack(args.output_dir, seed=args.seed)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
