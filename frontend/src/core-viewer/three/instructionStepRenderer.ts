/**
 * Offscreen drawing of building-instruction pictures (`instructionStepRenderer.ts`).
 *
 * The server decides every camera, frame and scale (`drawing.py`); this module only draws. Bricks are placed
 * in raw LDraw coordinates, and the camera is given in the same coordinates. The live viewport flips one axis
 * instead, which mirrors the model, so its scene must never be reused here.
 *
 * It uses its own renderer and scene. The live view does not change or flicker while a booklet is drawn.
 */

import * as THREE from 'three';
import { getColorHexNumber, getColorOpacity } from '../../ldraw-mpd/ldconfigColors';
import { GeometryData, PartGeometryLoader } from './PartGeometryLoader';

export type Vec3 = [number, number, number];

export interface InstructionImageJob {
  id: string;
  kind: 'step' | 'assembly' | 'part';
  camera: { right: Vec3; up: Vec3; toward: Vec3; center: Vec3 };
  mm_per_ldu: number;
  width_mm: number;
  height_mm: number;
  assembly_id: string | null;
  before: number;
  new: number;
  is_subassembly?: boolean;
  lift: Vec3;
  arrow: { start: Vec3; end: Vec3 } | null;
  part_id: string | null;
  color_id: number | null;
}

export interface InstructionDrawing {
  pixels_per_inch: number;
  min_visible_share: number;
  highlight: string;
  bricks: Record<string, { part_id: string; color_id: number; position: Vec3; rotation: number[] }>;
  orders: Record<string, string[]>;
  images: InstructionImageJob[];
}

export interface ScreenPoint {
  x: number;
  y: number;
}

export interface ScreenArrow {
  start: ScreenPoint;
  end: ScreenPoint;
}

/**
 * Anchor a vertical insertion arrow from the probe visibility masks of one lifted part/cluster.
 * - When the bottom of the lifted cluster is unoccluded, the arrow spans from its visible bottom edge down by `deltaPy`.
 * - When an overhanging front wall occludes the socketed bottom (e.g. a stem entering an inverted cap), the arrow
 *   straddles the visible entry rim instead of projecting onto the outer bottom of the occluding model.
 */
export function anchorMaskArrow(
  sceneMask: Uint8Array,
  aloneMask: Uint8Array,
  size: number,
  width: number,
  height: number,
  deltaPy: number,
  placedMask?: Uint8Array
): ScreenArrow | null {
  if (deltaPy < 4) return null;
  let sumC = 0;
  let count = 0;
  for (let r = 0; r < size; r++) {
    const row = r * size;
    for (let c = 0; c < size; c++) {
      if (sceneMask[row + c] > 0) {
        sumC += c;
        count += 1;
      }
    }
  }
  const active = count >= 4 ? sceneMask : aloneMask;
  if (count < 4) {
    sumC = 0;
    count = 0;
    for (let r = 0; r < size; r++) {
      const row = r * size;
      for (let c = 0; c < size; c++) {
        if (active[row + c] > 0) {
          sumC += c;
          count += 1;
        }
      }
    }
  }
  if (count === 0) return null;
  const meanC = sumC / count;

  // Pick the column closest to `meanC` that actually contains visible pixels (handles hollow rings cleanly).
  let bestCol = Math.round(meanC);
  let bestDist = Infinity;
  let bestLowRow = size;
  for (let c = 0; c < size; c++) {
    let lowRow = -1;
    for (let r = 0; r < size; r++) {
      if (active[r * size + c] > 0) {
        lowRow = r;
        break;
      }
    }
    if (lowRow < 0) continue;
    const dist = Math.abs(c - meanC);
    if (dist < bestDist - 1.5 || (Math.abs(dist - bestDist) <= 1.5 && lowRow < bestLowRow)) {
      bestDist = dist;
      bestCol = c;
      bestLowRow = lowRow;
    }
  }

  const toY = (r: number) => ((size - 0.5 - r) / size) * height;
  const c0 = Math.max(0, bestCol - 2);
  const c1 = Math.min(size - 1, bestCol + 2);

  // Collect contiguous vertical runs in `active` (top-to-bottom on the page, i.e. high row `r` to low row `r`),
  // so a tiny sliver peeking out below an overhanging shell cannot hijack the main lifted upper body.
  const runs: Array<{ rLow: number; rHigh: number }> = [];
  let curHigh = -1;
  let curLow = -1;
  let gap = 0;
  for (let r = size - 1; r >= 0; r--) {
    const row = r * size;
    let hit = false;
    for (let c = c0; c <= c1; c++) {
      if (active[row + c] > 0) {
        hit = true;
        break;
      }
    }
    if (hit) {
      if (curHigh < 0) curHigh = r;
      curLow = r;
      gap = 0;
    } else if (curHigh >= 0) {
      gap += 1;
      if (gap >= 4) {
        runs.push({ rLow: curLow, rHigh: curHigh });
        curHigh = -1;
        curLow = -1;
        gap = 0;
      }
    }
  }
  if (curHigh >= 0) runs.push({ rLow: curLow, rHigh: curHigh });
  if (runs.length === 0) return null;

  const maxSpan = Math.max(...runs.map((seg) => seg.rHigh - seg.rLow + 1));
  const mainRun = runs.find((seg) => seg.rHigh - seg.rLow + 1 >= Math.max(3, maxSpan * 0.35)) ?? runs[0];
  const visTopY = toY(mainRun.rHigh);
  const visBotY = toY(mainRun.rLow);

  let aloneBotY = -Infinity;
  for (let r = 0; r < size; r++) {
    const row = r * size;
    for (let c = c0; c <= c1; c++) {
      if (aloneMask[row + c] > 0) {
        aloneBotY = Math.max(aloneBotY, toY(r));
      }
    }
  }
  const cx = ((bestCol + 0.5) / size) * width;
  const occludedTol = (height / size) * 3.5;

  if (aloneBotY <= visBotY + occludedTol) {
    if (placedMask) {
      const pc0 = Math.max(0, bestCol - 4);
      const pc1 = Math.min(size - 1, bestCol + 4);
      let placedBotY = -Infinity;
      for (let r = 0; r < size; r++) {
        const row = r * size;
        for (let c = pc0; c <= pc1; c++) {
          if (placedMask[row + c] > 0) {
            placedBotY = Math.max(placedBotY, toY(r));
          }
        }
      }
      if (!Number.isFinite(placedBotY) || visBotY - 2 + deltaPy > placedBotY - 6) {
        // Front-draped tall sub-assembly reaches the bottom silhouette of `placed`: press downward from above its top.
        const pressLen = Math.max(56, Math.min(deltaPy, 92));
        const endY = Math.max(36, visTopY - 6);
        const startY = Math.max(10, endY - pressLen);
        return endY - startY >= 6 ? { start: { x: cx, y: startY }, end: { x: cx, y: endY } } : null;
      }
    }
    const startY = Math.max(10, visBotY - 2);
    const endY = Math.min(height - 10, startY + deltaPy);
    return endY - startY >= 6 ? { start: { x: cx, y: startY }, end: { x: cx, y: endY } } : null;
  }

  const visSpan = Math.max(12, visBotY - visTopY);
  const upLen = Math.max(28, Math.min(deltaPy * 0.7, visSpan * 0.65, 95));
  const downLen = Math.max(14, Math.min(deltaPy * 0.4, 28, height - 10 - visBotY));
  const startY = Math.max(10, visBotY - upLen);
  const endY = Math.min(height - 10, visBotY + downLen);
  return endY - startY >= 6 ? { start: { x: cx, y: startY }, end: { x: cx, y: endY } } : null;
}

export interface DrawnImage {
  id: string;
  blob: Blob;
  /** Share of the least visible new part that can be seen; 1 for pictures without new parts. */
  visibleShare: number;
  /** The plan had no arrow, but a new part was hidden, so it was drawn lifted away. */
  arrowAdded: boolean;
}

const EDGE_LAYER = 1;
const DARK_EDGE = 0x141414;
const LIGHT_EDGE = 0xd5d9dd;
const LIGHTENED_BLACK = 0x2c2c2c;
const MIN_EDGE_CONTRAST = 3;
/** Edges are drawn at these sub-pixel offsets to make an even line of about 2 pixels (0.5 pt at 300 ppi). */
const EDGE_OFFSETS: Array<[number, number]> = [
  [-0.5, -0.5],
  [0.5, -0.5],
  [-0.5, 0.5],
  [0.5, 0.5],
];
const OUTLINE_PX = 5;
const PROBE_PX = 420;
const LIFTS_LDU = [32, 56, 80, 120, 160, 200, 240];

function relativeLuminance(hex: number): number {
  const channel = (v: number) => {
    const c = v / 255;
    return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * channel((hex >> 16) & 255) + 0.7152 * channel((hex >> 8) & 255) + 0.0722 * channel(hex & 255);
}

export function contrastRatio(a: number, b: number): number {
  const [hi, lo] = [relativeLuminance(a), relativeLuminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/** Black parts become dark grey so their edges can be seen. */
export function drawnFillColor(colorId: number): number {
  const hex = getColorHexNumber(colorId);
  return relativeLuminance(hex) < relativeLuminance(LIGHTENED_BLACK) ? LIGHTENED_BLACK : hex;
}

/** Dark edges where they reach 3:1 against the part, otherwise whichever of light or dark contrasts more. */
export function drawnEdgeColor(fill: number): number {
  const dark = contrastRatio(fill, DARK_EDGE);
  if (dark >= MIN_EDGE_CONTRAST) return DARK_EDGE;
  return contrastRatio(fill, LIGHT_EDGE) > dark ? LIGHT_EDGE : DARK_EDGE;
}

export function brickMatrix(position: Vec3, r: number[]): THREE.Matrix4 {
  return new THREE.Matrix4().set(
    r[0], r[1], r[2], position[0],
    r[3], r[4], r[5], position[1],
    r[6], r[7], r[8], position[2],
    0, 0, 0, 1
  );
}

/** Grow `mask` by `radius` pixels and return only the added ring. */
export function outlineRing(mask: Uint8Array, width: number, height: number, radius: number): Uint8Array {
  const across = new Uint8Array(mask.length);
  for (let y = 0; y < height; y++) {
    let reach = -1;
    for (let x = 0; x < width; x++) {
      const i = y * width + x;
      if (mask[i]) reach = x + radius;
      if (x <= reach) across[i] = 1;
    }
    reach = width;
    for (let x = width - 1; x >= 0; x--) {
      const i = y * width + x;
      if (mask[i]) reach = x - radius;
      if (x >= reach) across[i] = 1;
    }
  }
  const ring = new Uint8Array(mask.length);
  for (let x = 0; x < width; x++) {
    let reach = -1;
    for (let y = 0; y < height; y++) {
      const i = y * width + x;
      if (across[i]) reach = y + radius;
      if (y <= reach && !mask[i]) ring[i] = 1;
    }
    reach = height;
    for (let y = height - 1; y >= 0; y--) {
      const i = y * width + x;
      if (across[i]) reach = y - radius;
      if (y >= reach && !mask[i]) ring[i] = 1;
    }
  }
  return ring;
}

interface ColorMaterials {
  fill: THREE.Material;
  edge: THREE.Material;
}

export class InstructionStepRenderer {
  private readonly renderer: THREE.WebGLRenderer;
  private readonly scene = new THREE.Scene();
  private readonly lights = new THREE.Group();
  private readonly loader: PartGeometryLoader;
  private readonly materials = new Map<string, THREE.Material>();
  private readonly geometry = new Map<string, GeometryData>();
  private readonly bricks = new Map<string, THREE.Group>();
  private readonly probe = new THREE.WebGLRenderTarget(PROBE_PX, PROBE_PX, { depthBuffer: true });
  private readonly idMaterials: THREE.MeshBasicMaterial[] = [];
  private readonly hiddenMaterial = new THREE.MeshBasicMaterial({ color: 0x000000, side: THREE.DoubleSide });

  constructor(
    private readonly drawing: InstructionDrawing,
    partsLibraryPath = '/ldraw/'
  ) {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
    this.renderer.setPixelRatio(1);
    this.renderer.autoClear = false;
    this.renderer.setClearColor(0x000000, 0);
    this.probe.texture.colorSpace = THREE.NoColorSpace;
    this.loader = new PartGeometryLoader({ partsLibraryPath, smoothNormals: true });

    // Flat, shadow-free shading. The lights travel with the camera, so a turned-over model is lit the same way.
    this.lights.add(new THREE.AmbientLight(0xffffff, 1.9));
    const key = new THREE.DirectionalLight(0xffffff, 1.35);
    key.position.set(-0.35, 1, 0.45);
    this.lights.add(key, key.target);
    this.scene.add(this.lights);
  }

  /** Load every part first, so a missing part stops the export before any page is made. */
  async prepare(signal?: AbortSignal): Promise<void> {
    const partIds = new Set<string>();
    for (const b of Object.values(this.drawing.bricks)) partIds.add(b.part_id);
    for (const job of this.drawing.images) if (job.part_id) partIds.add(job.part_id);
    await Promise.all(
      Array.from(partIds).map(async (id) => {
        this.geometry.set(id, await this.loader.loadPartGeometry(`${id}.dat`));
      })
    );
    signal?.throwIfAborted();
    for (const [id, b] of Object.entries(this.drawing.bricks)) {
      const group = this.makePart(b.part_id, b.color_id);
      group.matrixAutoUpdate = false;
      group.matrix.copy(brickMatrix(b.position, b.rotation));
      group.visible = false;
      this.scene.add(group);
      this.bricks.set(id, group);
    }
    this.scene.updateMatrixWorld(true);
  }

  async draw(
    job: InstructionImageJob,
    encodeOptions?: InstructionDrawEncodeOptions
  ): Promise<DrawnImage> {
    if (job.kind === 'part') return this.drawPart(job);
    const order = this.drawing.orders[job.assembly_id ?? ''] ?? [];
    const placed = order.slice(0, job.before);
    const added = order.slice(job.before, job.before + job.new);
    const width = Math.round((job.width_mm / 25.4) * this.drawing.pixels_per_inch);
    const height = Math.round((job.height_mm / 25.4) * this.drawing.pixels_per_inch);
    const camera = this.makeCamera(job, job.width_mm / job.mm_per_ldu, job.height_mm / job.mm_per_ldu);

    this.show(placed, added);
    let { lift } = job;
    let moving = lift[0] !== 0 || lift[1] !== 0 || lift[2] !== 0 ? added : ([] as string[]);
    let share = 1;
    let arrowAdded = false;
    if (added.length > 0) {
      this.moveBy(added, lift);
      const shares = this.visibleShares(added, camera);
      share = Math.min(...shares);
      if (share < this.drawing.min_visible_share && !job.arrow) {
        this.moveBy(added, [0, 0, 0]);
        ({ lift, moving, share } = this.liftIntoView(job, added, shares, camera));
        arrowAdded = true;
      }
    }

    const arrows =
      moving.length > 0 && (job.arrow || arrowAdded)
        ? this.buildArrows(moving, placed, added, lift, job.arrow, camera, width, height)
        : [];
    const canvas = this.paint(camera, width, height);
    if (added.length > 0) this.paintOutline(canvas, added, camera, width, height);
    for (const seg of arrows) this.paintScreenArrow(canvas, seg);
    this.moveBy(added, [0, 0, 0]);
    const blob = await encodeCanvasPicture(canvas, job.kind, encodeOptions);
    return { id: job.id, blob, visibleShare: share, arrowAdded };
  }

  dispose(): void {
    this.probe.dispose();
    this.hiddenMaterial.dispose();
    for (const m of this.idMaterials) m.dispose();
    for (const m of this.materials.values()) m.dispose();
    for (const d of this.geometry.values()) {
      d.group.traverse((o) => {
        if (o instanceof THREE.Mesh || o instanceof THREE.LineSegments) o.geometry.dispose();
      });
    }
    this.loader.clearCache();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
  }

  // --- Scene --------------------------------------------------------------------------------------------

  private colorMaterials(colorId: number, conditional: boolean, source: THREE.Material): ColorMaterials {
    const fillHex = drawnFillColor(colorId);
    const opacity = getColorOpacity(colorId);
    const remember = (key: string, make: () => THREE.Material) => {
      let m = this.materials.get(key);
      if (!m) {
        m = make();
        this.materials.set(key, m);
      }
      return m;
    };
    const fill = remember(
      `fill:${colorId}`,
      () =>
        new THREE.MeshLambertMaterial({
          color: fillHex,
          side: THREE.DoubleSide,
          transparent: opacity < 1,
          opacity,
          depthWrite: opacity >= 1,
          polygonOffset: true,
          polygonOffsetFactor: 1.5,
          polygonOffsetUnits: 2,
        })
    );
    const edge = remember(`edge:${colorId}:${conditional}`, () => {
      const hex = drawnEdgeColor(fillHex);
      if (!conditional) return new THREE.LineBasicMaterial({ color: hex });
      const copy = source.clone();
      (copy as unknown as { color: THREE.Color }).color.set(hex); // `color` is read-only on this material
      return copy;
    });
    return { fill, edge };
  }

  private makePart(partId: string, colorId: number): THREE.Group {
    const data = this.geometry.get(partId);
    if (!data) throw new Error(`Part ${partId} is not loaded.`);
    const group = data.group.clone();
    group.traverse((obj) => {
      const isLine = obj instanceof THREE.LineSegments;
      if (!isLine && !(obj instanceof THREE.Mesh)) return;
      const conditional = (obj as unknown as { isConditionalLine?: boolean }).isConditionalLine === true;
      const recolor = (m: THREE.Material): THREE.Material => {
        const code = Number(m.userData?.code ?? 16);
        const set = this.colorMaterials(code === 16 || code === 24 ? colorId : code, conditional, m);
        return isLine ? set.edge : set.fill;
      };
      const drawable = obj as THREE.Mesh | THREE.LineSegments;
      drawable.material = Array.isArray(drawable.material)
        ? drawable.material.map(recolor)
        : recolor(drawable.material);
      if (isLine) {
        drawable.layers.set(EDGE_LAYER);
      }
    });
    return group;
  }

  private show(...lists: string[][]): void {
    const wanted = new Set(lists.flat());
    for (const [id, group] of this.bricks) group.visible = wanted.has(id);
  }

  private moveBy(ids: string[], lift: Vec3): void {
    for (const id of ids) {
      const group = this.bricks.get(id);
      const b = this.drawing.bricks[id];
      if (!group || !b) continue;
      const at: Vec3 = [b.position[0] + lift[0], b.position[1] + lift[1], b.position[2] + lift[2]];
      group.matrix.copy(brickMatrix(at, b.rotation));
      group.updateMatrixWorld(true);
    }
  }

  private makeCamera(job: InstructionImageJob, spanX: number, spanY: number): THREE.OrthographicCamera {
    const { right, up, toward, center } = job.camera;
    const distance = 6000;
    const camera = new THREE.OrthographicCamera(-spanX / 2, spanX / 2, spanY / 2, -spanY / 2, 1, 2 * distance);
    camera.matrixAutoUpdate = false;
    camera.matrix.makeBasis(
      new THREE.Vector3(...right),
      new THREE.Vector3(...up),
      new THREE.Vector3(...toward)
    );
    camera.matrix.setPosition(new THREE.Vector3(...center).addScaledVector(new THREE.Vector3(...toward), distance));
    camera.updateMatrixWorld(true);
    camera.updateProjectionMatrix();
    this.lights.matrixAutoUpdate = false;
    this.lights.matrix.copy(camera.matrix).setPosition(0, 0, 0);
    this.lights.updateMatrixWorld(true);
    return camera;
  }

  // --- Drawing ------------------------------------------------------------------------------------------

  private paint(camera: THREE.OrthographicCamera, width: number, height: number): HTMLCanvasElement {
    const r = this.renderer;
    r.setRenderTarget(null);
    r.setSize(width, height, false);
    r.clear(true, true, true);
    camera.layers.set(0);
    r.render(this.scene, camera);
    camera.layers.set(EDGE_LAYER);
    for (const [dx, dy] of EDGE_OFFSETS) {
      camera.setViewOffset(width, height, dx, dy, width, height);
      r.render(this.scene, camera);
    }
    camera.clearViewOffset();
    camera.layers.set(0);

    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('This browser cannot draw the pictures (no 2D canvas).');
    ctx.drawImage(r.domElement, 0, 0);
    return canvas;
  }

  private idMaterial(index: number): THREE.MeshBasicMaterial {
    while (this.idMaterials.length <= index) {
      const value = this.idMaterials.length + 1;
      this.idMaterials.push(
        new THREE.MeshBasicMaterial({ color: new THREE.Color().setRGB(value / 255, 0, 0), side: THREE.DoubleSide })
      );
    }
    return this.idMaterials[index];
  }

  /** Render part numbers instead of colours: 0 for anything that is not a new part. */
  private renderIds(
    ids: string[],
    camera: THREE.OrthographicCamera,
    target: THREE.WebGLRenderTarget,
    onePart: boolean
  ): Uint8Array {
    const saved: Array<[THREE.Mesh, THREE.Material | THREE.Material[]]> = [];
    const number = new Map(ids.map((id, k) => [id, onePart ? 0 : k]));
    for (const [id, group] of this.bricks) {
      if (!group.visible) continue;
      const k = number.get(id);
      const flat = k === undefined ? this.hiddenMaterial : this.idMaterial(k);
      group.traverse((o) => {
        if (o instanceof THREE.Mesh) {
          saved.push([o, o.material]);
          o.material = Array.isArray(o.material) ? o.material.map(() => flat) : flat;
        }
      });
    }
    const r = this.renderer;
    r.setRenderTarget(target);
    r.clear(true, true, true);
    camera.layers.set(0);
    r.render(this.scene, camera);
    const pixels = new Uint8Array(target.width * target.height * 4);
    r.readRenderTargetPixels(target, 0, 0, target.width, target.height, pixels);
    r.setRenderTarget(null);
    for (const [mesh, material] of saved) mesh.material = material;
    const out = new Uint8Array(target.width * target.height);
    for (let i = 0; i < out.length; i++) out[i] = pixels[i * 4 + 3] > 0 ? pixels[i * 4] : 0;
    return out;
  }

  /** Per-brick visible share for each new part in `added`. */
  private visibleShares(added: string[], camera: THREE.OrthographicCamera): number[] {
    if (added.length === 0) return [];
    const visible = new Map<string, boolean>();
    for (const [id, group] of this.bricks) visible.set(id, group.visible);
    const seen = new Array<number>(added.length + 1).fill(0);
    for (const v of this.renderIds(added, camera, this.probe, false)) seen[v] += 1;
    const shares = added.map((id, k) => {
      this.show([id]);
      let alone = 0;
      for (const v of this.renderIds([id], camera, this.probe, false)) alone += v > 0 ? 1 : 0;
      return Math.round((alone > 0 ? seen[k + 1] / alone : 0) * 1000) / 1000;
    });
    for (const [id, group] of this.bricks) group.visible = visible.get(id) ?? false;
    return shares;
  }

  private visibleShare(added: string[], camera: THREE.OrthographicCamera): number {
    const shares = this.visibleShares(added, camera);
    return shares.length > 0 ? Math.min(...shares) : 1;
  }

  private maxProjectedTopNdc(ids: string[], camera: THREE.OrthographicCamera): number {
    const box = new THREE.Box3();
    for (const id of ids) box.expandByObject(this.bricks.get(id)!);
    if (box.isEmpty()) return -1;
    let top = -Infinity;
    const pt = new THREE.Vector3();
    for (const x of [box.min.x, box.max.x]) {
      for (const y of [box.min.y, box.max.y]) {
        for (const z of [box.min.z, box.max.z]) {
          top = Math.max(top, pt.set(x, y, z).project(camera).y);
        }
      }
    }
    return top;
  }

  private liftIntoView(
    job: InstructionImageJob,
    added: string[],
    initialShares: number[],
    camera: THREE.OrthographicCamera
  ): { lift: Vec3; moving: string[]; share: number } {
    // "Up" on the page is away from the model for both upright and turned-over views.
    // A pre-built sub-assembly moves as one rigid piece; loose parts lift only the hidden bricks when possible.
    const direction = Math.sign(job.camera.up[1]) || -1;
    const hidden = added.filter((_, k) => initialShares[k] < this.drawing.min_visible_share);
    const candidates =
      !job.is_subassembly && hidden.length > 0 && hidden.length < added.length ? [hidden, added] : [added];

    const searchSubset = (subset: string[]) => {
      this.moveBy(added, [0, 0, 0]);
      let best = { lift: [0, direction * LIFTS_LDU[0], 0] as Vec3, share: -1 };
      for (const amount of LIFTS_LDU) {
        const lift: Vec3 = [0, direction * amount, 0];
        this.moveBy(subset, lift);
        if (amount > LIFTS_LDU[0] && this.maxProjectedTopNdc(subset, camera) > 0.94) break;
        const share = this.visibleShare(added, camera);
        if (share > best.share + 0.02) best = { lift, share };
        if (share >= 0.5) break;
      }
      this.moveBy(added, [0, 0, 0]);
      return best;
    };

    const first = searchSubset(candidates[0]);
    if (candidates.length === 1 || first.share >= this.drawing.min_visible_share) {
      this.moveBy(candidates[0], first.lift);
      return { lift: first.lift, moving: candidates[0], share: first.share };
    }
    const fallback = searchSubset(added);
    const chosen = first.share >= fallback.share ? { subset: candidates[0], ...first } : { subset: added, ...fallback };
    this.moveBy(chosen.subset, chosen.lift);
    return { lift: chosen.lift, moving: chosen.subset, share: chosen.share };
  }

  private clusterBricks(ids: string[], lift: Vec3): string[][] {
    if (ids.length <= 1) return ids.length === 1 ? [ids] : [];
    this.moveBy(ids, [0, 0, 0]);
    const boxes = ids.map((id) => new THREE.Box3().setFromObject(this.bricks.get(id)!).expandByScalar(2.5));
    this.moveBy(ids, lift);
    const seen = new Array<boolean>(ids.length).fill(false);
    const clusters: string[][] = [];
    for (let i = 0; i < ids.length; i++) {
      if (seen[i]) continue;
      seen[i] = true;
      const queue = [i];
      const group: string[] = [];
      while (queue.length > 0) {
        const cur = queue.shift()!;
        group.push(ids[cur]);
        for (let j = 0; j < ids.length; j++) {
          if (!seen[j] && boxes[cur].intersectsBox(boxes[j])) {
            seen[j] = true;
            queue.push(j);
          }
        }
      }
      clusters.push(group);
    }
    return clusters;
  }

  private buildArrows(
    moving: string[],
    placed: string[],
    added: string[],
    lift: Vec3,
    fallbackArrow: { start: Vec3; end: Vec3 } | null,
    camera: THREE.OrthographicCamera,
    width: number,
    height: number
  ): ScreenArrow[] {
    const toPage = (p: Vec3): ScreenPoint => {
      const v = new THREE.Vector3(...p).project(camera);
      return { x: ((v.x + 1) / 2) * width, y: ((1 - v.y) / 2) * height };
    };
    const deltaPy = toPage([0, 0, 0]).y - toPage(lift).y;
    const clusters = this.clusterBricks(moving, lift);
    let placedMask: Uint8Array | undefined;
    if (placed.length > 0 && clusters.length > 0) {
      this.show(placed);
      placedMask = this.renderIds(placed, camera, this.probe, true);
    }
    const out: ScreenArrow[] = [];
    for (const cluster of clusters) {
      this.show(placed, added);
      const sceneMask = this.renderIds(cluster, camera, this.probe, true);
      this.show(cluster);
      const aloneMask = this.renderIds(cluster, camera, this.probe, true);
      this.show(placed, added);
      const anchored = anchorMaskArrow(sceneMask, aloneMask, PROBE_PX, width, height, deltaPy, placedMask);
      if (anchored) out.push(anchored);
    }
    if (out.length === 0 && fallbackArrow) {
      out.push({ start: toPage(fallbackArrow.start), end: toPage(fallbackArrow.end) });
    }
    return out;
  }

  private paintOutline(
    canvas: HTMLCanvasElement,
    added: string[],
    camera: THREE.OrthographicCamera,
    width: number,
    height: number
  ): void {
    const target = new THREE.WebGLRenderTarget(width, height, { depthBuffer: true });
    target.texture.colorSpace = THREE.NoColorSpace;
    const mask = this.renderIds(added, camera, target, true);
    target.dispose();
    const ring = outlineRing(mask, width, height, OUTLINE_PX);
    const ctx = canvas.getContext('2d')!;
    const image = ctx.getImageData(0, 0, width, height);
    const [red, green, blue] = [1, 3, 5].map((k) => parseInt(this.drawing.highlight.slice(k, k + 2), 16));
    for (let y = 0; y < height; y++) {
      const from = (height - 1 - y) * width;
      for (let x = 0; x < width; x++) {
        if (!ring[from + x]) continue;
        const i = (y * width + x) * 4;
        image.data[i] = red;
        image.data[i + 1] = green;
        image.data[i + 2] = blue;
        image.data[i + 3] = 255;
      }
    }
    ctx.putImageData(image, 0, 0);
  }

  private paintScreenArrow(canvas: HTMLCanvasElement, arrow: ScreenArrow): void {
    const a = arrow.start;
    const b = arrow.end;
    const length = Math.hypot(b.x - a.x, b.y - a.y);
    if (length < 4) return;
    const unit = { x: (b.x - a.x) / length, y: (b.y - a.y) / length };
    const head = Math.min(30, length * 0.6);
    const neck = { x: b.x - unit.x * head, y: b.y - unit.y * head };
    const ctx = canvas.getContext('2d')!;
    ctx.lineJoin = 'round';
    for (const [color, extra] of [['#FFFFFF', 6], [this.drawing.highlight, 0]] as Array<[string, number]>) {
      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.lineWidth = 7 + extra;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(neck.x, neck.y);
      ctx.stroke();
      ctx.lineWidth = extra;
      ctx.beginPath();
      ctx.moveTo(b.x, b.y);
      ctx.lineTo(neck.x - unit.y * head * 0.5, neck.y + unit.x * head * 0.5);
      ctx.lineTo(neck.x + unit.y * head * 0.5, neck.y - unit.x * head * 0.5);
      ctx.closePath();
      ctx.fill();
      if (extra > 0) ctx.stroke();
    }
  }

  private async drawPart(job: InstructionImageJob): Promise<DrawnImage> {
    const part = this.makePart(job.part_id ?? '', job.color_id ?? 16);
    this.show();
    this.scene.add(part);
    part.updateMatrixWorld(true);
    try {
      const right = new THREE.Vector3(...job.camera.right);
      const up = new THREE.Vector3(...job.camera.up);
      const span = { x0: Infinity, x1: -Infinity, y0: Infinity, y1: -Infinity };
      const point = new THREE.Vector3();
      part.traverse((o) => {
        if (!(o instanceof THREE.Mesh)) return;
        const positions = o.geometry.getAttribute('position');
        for (let i = 0; i < positions.count; i++) {
          point.fromBufferAttribute(positions, i).applyMatrix4(o.matrixWorld);
          span.x0 = Math.min(span.x0, point.dot(right));
          span.x1 = Math.max(span.x1, point.dot(right));
          span.y0 = Math.min(span.y0, point.dot(up));
          span.y1 = Math.max(span.y1, point.dot(up));
        }
      });
      const margin = 3;
      const spanX = span.x1 - span.x0 + margin * 2;
      const spanY = span.y1 - span.y0 + margin * 2;
      const scale = Math.min(job.mm_per_ldu, job.width_mm / spanX, job.height_mm / spanY);
      const pixels = (ldu: number) => Math.max(1, Math.floor(((ldu * scale) / 25.4) * this.drawing.pixels_per_inch));
      const center = right
        .clone()
        .multiplyScalar((span.x0 + span.x1) / 2)
        .addScaledVector(up, (span.y0 + span.y1) / 2);
      const camera = this.makeCamera(
        { ...job, camera: { ...job.camera, center: center.toArray() as Vec3 } },
        spanX,
        spanY
      );
      const canvas = this.paint(camera, pixels(spanX), pixels(spanY));
      return { id: job.id, blob: await toPng(canvas), visibleShare: 1, arrowAdded: false };
    } finally {
      this.scene.remove(part);
    }
  }
}

export interface InstructionDrawEncodeOptions {
  /** Use compact WebP (with paper-composited JPEG fallback on step canvases) to fit serverless 4.5 MB request caps. */
  compactStateless?: boolean;
  /** Target maximum bytes per non-part image when compactStateless is enabled. */
  maxStepBytes?: number;
  /** Booklet paper hex ('#E4E8EB' for screen, '#FFFFFF' for print) used if JPEG fallback is needed on step pictures. */
  paperFillHex?: string;
}

function canvasToBlob(canvas: HTMLCanvasElement, mimeType: string, quality?: number): Promise<Blob> {
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error('Could not save a picture.'))),
      mimeType,
      quality
    );
  });
}

function toPng(canvas: HTMLCanvasElement): Promise<Blob> {
  return canvasToBlob(canvas, 'image/png');
}

function compositeOntoOpaquePaper(source: HTMLCanvasElement, paperFillHex: string): HTMLCanvasElement {
  const out = document.createElement('canvas');
  out.width = source.width;
  out.height = source.height;
  const ctx = out.getContext('2d');
  if (!ctx) return source;
  ctx.fillStyle = paperFillHex;
  ctx.fillRect(0, 0, out.width, out.height);
  ctx.drawImage(source, 0, 0);
  return out;
}

export async function encodeCanvasPicture(
  canvas: HTMLCanvasElement,
  kind: InstructionImageJob['kind'],
  options?: InstructionDrawEncodeOptions
): Promise<Blob> {
  if (!options?.compactStateless || kind === 'part') {
    return toPng(canvas);
  }
  const budget = options.maxStepBytes ?? 140_000;
  const paperHex = options.paperFillHex ?? '#E4E8EB';
  const initialQuality = budget < 60_000 ? 0.72 : budget < 100_000 ? 0.8 : 0.86;

  let blob = await canvasToBlob(canvas, 'image/webp', initialQuality);
  if (blob.type === 'image/webp') {
    if (blob.size <= budget) return blob;
    const lowerQ = Math.max(0.42, initialQuality - 0.24);
    blob = await canvasToBlob(canvas, 'image/webp', lowerQ);
    if (blob.size <= budget || kind !== 'step') return blob;
  }

  if (kind === 'step' && blob.size > budget) {
    const opaque = compositeOntoOpaquePaper(canvas, paperHex);
    const jpegQ = blob.type === 'image/webp' ? 0.52 : initialQuality;
    const jpegBlob = await canvasToBlob(opaque, 'image/jpeg', jpegQ);
    if (jpegBlob.size < blob.size) {
      if (jpegBlob.type === 'image/jpeg' && jpegBlob.size > budget) {
        const tighter = await canvasToBlob(opaque, 'image/jpeg', 0.45);
        return tighter.size < jpegBlob.size ? tighter : jpegBlob;
      }
      return jpegBlob;
    }
  }
  return blob;
}
