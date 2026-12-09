/**
 * Multi-Part Document (`.mpd` / `.ldr`) Lossless AST Parser & Recursive World-Pose Flattener (`mpdParser.ts`).
 *
 * Guarantees (`V1.1` & `V2.2` / `N01` & `N05`):
 *   1. Full `0 FILE <name> ... 0 NOFILE` submodel hierarchy parsing with cycle & max-depth (`16`) guards.
 *   2. Strict `.mpd` grammar parity with Python `identity_and_locks.py`: rejects inline Type-2..5 primitive
 *      geometry, embedded `.dat` / `!LDRAW_ORG Part` blocks, malformed Type-1 records, and duplicate or
 *      dangling `0 !MIXER_INST` tags via `MPDParseError`.
 *   3. Exact `< 10^-4 LDU` world-pose parity with Python `parse_mpd_world_instances` and `topo_brick` `_C_LDRAW_TO_ZUP`.
 *   4. Persistent `0 !MIXER_INST <id>` instance ID preservation (`0` UUID churn across Monaco edits & AI updates).
 *   5. `0 STEP` build-instruction boundary tracking and recursive `color 16` / `color 24` inheritance.
 */

import * as THREE from 'three';
import { LDrawModel, LDrawPiece, RotationMatrix } from '../core-viewer/ldraw/LDrawDataModels';

export const MAX_MPD_RECURSION_DEPTH = 16;
export const MAX_EXPANDED_MPD_LEAVES = 10000;

export class MPDParseError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'MPDParseError';
  }
}

export type Mat3 = [
  number, number, number,
  number, number, number,
  number, number, number,
];

export type Vec3Tuple = [number, number, number];

export interface MPDLineNode {
  rawLine: string;
  lineType: 'META_FILE' | 'META_NOFILE' | 'META_STEP' | 'META_MIXER_INST' | 'TYPE_1' | 'OTHER';
  mixerInstId?: string;
  colorCode?: number;
  positionLDraw?: Vec3Tuple;
  rotationLDraw?: Mat3;
  targetRef?: string;
  stepIndexInBlock: number;
}

export interface MPDSubmodelBlock {
  name: string;
  displayName: string;
  isPartBlock: boolean;
  lines: MPDLineNode[];
  stepCount: number;
}

export interface SubmodelInstanceSummary {
  submodelInstanceId: string;
  definitionName: string;
  displayName: string;
  parentBlockName: string;
  lineIndexInParentBlock: number;
  colorCode: number;
  worldPositionLDraw: Vec3Tuple;
  worldRotationLDraw: Mat3;
  leafBrickIds: string[];
}

export interface FlattenedWorldBrick {
  brickInstanceId: string;
  explicitTag: string | null;
  submodelInstancePath: string[];
  ownerSubmodelInstanceId: string | null;
  definitionBlock: string;
  lineIndexInBlock: number;
  partId: string;
  rawPartRef: string;
  resolvedColorId: number;
  resolvedEdgeColorId: number;
  worldPosLDraw: Vec3Tuple;
  worldRotLDraw: Mat3;
  worldPosTopoZUp: Vec3Tuple;
  worldRotTopoZUp: Mat3;
  globalStepIndex: number;
  localStepIndex: number;
}

export interface ParsedMPDDocument {
  preambleLines: string[];
  blocks: Map<string, MPDSubmodelBlock>;
  blockOrder: string[];
  rootBlockName: string;
  submodelInstances: SubmodelInstanceSummary[];
  leaves: FlattenedWorldBrick[];
  totalBuildSteps: number;
}

export function mat3Identity(): Mat3 {
  return [1, 0, 0, 0, 1, 0, 0, 0, 1];
}

export function mat3Mul(a: Mat3, b: Mat3): Mat3 {
  return [
    a[0] * b[0] + a[1] * b[3] + a[2] * b[6],
    a[0] * b[1] + a[1] * b[4] + a[2] * b[7],
    a[0] * b[2] + a[1] * b[5] + a[2] * b[8],

    a[3] * b[0] + a[4] * b[3] + a[5] * b[6],
    a[3] * b[1] + a[4] * b[4] + a[5] * b[7],
    a[3] * b[2] + a[4] * b[5] + a[5] * b[8],

    a[6] * b[0] + a[7] * b[3] + a[8] * b[6],
    a[6] * b[1] + a[7] * b[4] + a[8] * b[7],
    a[6] * b[2] + a[7] * b[5] + a[8] * b[8],
  ];
}

export function mat3Transpose(a: Mat3): Mat3 {
  return [
    a[0], a[3], a[6],
    a[1], a[4], a[7],
    a[2], a[5], a[8],
  ];
}

export function mat3MulVec(m: Mat3, v: Vec3Tuple): Vec3Tuple {
  return [
    m[0] * v[0] + m[1] * v[1] + m[2] * v[2],
    m[3] * v[0] + m[4] * v[1] + m[5] * v[2],
    m[6] * v[0] + m[7] * v[1] + m[8] * v[2],
  ];
}

export function vec3Add(a: Vec3Tuple, b: Vec3Tuple): Vec3Tuple {
  return [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
}

export function vec3Sub(a: Vec3Tuple, b: Vec3Tuple): Vec3Tuple {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
}

const C_LDRAW_TO_ZUP: Mat3 = [
  1, 0, 0,
  0, 0, 1,
  0, -1, 0,
];
const C_ZUP_TO_LDRAW: Mat3 = mat3Transpose(C_LDRAW_TO_ZUP);

export function ldrawPoseToTopoZUp(posLDraw: Vec3Tuple, rotLDraw: Mat3): { pos: Vec3Tuple; rot: Mat3 } {
  return {
    pos: mat3MulVec(C_LDRAW_TO_ZUP, posLDraw),
    rot: mat3Mul(mat3Mul(C_LDRAW_TO_ZUP, rotLDraw), C_ZUP_TO_LDRAW),
  };
}

function cleanScalar(val: number, decimals: number, eps: number): number {
  const factor = Math.pow(10, decimals);
  const r = Math.round(val * factor) / factor;
  return Math.abs(r) < eps ? 0 : r;
}

export function canonicalizeVec3(v: Vec3Tuple): Vec3Tuple {
  return [cleanScalar(v[0], 3, 1e-5), cleanScalar(v[1], 3, 1e-5), cleanScalar(v[2], 3, 1e-5)];
}

export function canonicalizeMat3(m: Mat3): Mat3 {
  return m.map((x) => cleanScalar(x, 4, 1e-6)) as Mat3;
}

function parseStrictFiniteNumber(token: string, label: string, blockName: string): number {
  if (!/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(token)) {
    throw new MPDParseError(`Invalid numeric ${label} token '${token}' in block '${blockName}'`);
  }
  const v = Number(token);
  if (!Number.isFinite(v)) {
    throw new MPDParseError(`Non-finite ${label} token '${token}' in block '${blockName}'`);
  }
  return v;
}

function parseBlockLines(
  rawLines: string[],
  blockName: string
): { nodes: MPDLineNode[]; stepCount: number } {
  const nodes: MPDLineNode[] = [];
  let curStep = 0;
  let hasContentInCurrentStep = false;
  let awaitingType1ForTag: string | null = null;
  const seenBlockTags = new Set<string>();

  for (const rawLine of rawLines) {
    const trimmed = rawLine.trim();
    if (!trimmed) {
      nodes.push({ rawLine, lineType: 'OTHER', stepIndexInBlock: curStep });
      continue;
    }

    if (/^0\s+STEP\s*$/i.test(trimmed)) {
      if (awaitingType1ForTag !== null) {
        throw new MPDParseError(
          `Dangling 0 !MIXER_INST tag '${awaitingType1ForTag}' before 0 STEP in block '${blockName}'`
        );
      }
      nodes.push({ rawLine, lineType: 'META_STEP', stepIndexInBlock: curStep });
      curStep += 1;
      hasContentInCurrentStep = false;
      continue;
    }

    if (/^0\s+!MIXER_INST(?:\s|$)/i.test(trimmed)) {
      const mInst = trimmed.match(/^0\s+!MIXER_INST\s+(\S+)\s*$/i);
      if (!mInst) {
        throw new MPDParseError(`Malformed 0 !MIXER_INST tag line in block '${blockName}': ${trimmed}`);
      }
      const tagId = mInst[1].trim();
      if (awaitingType1ForTag !== null) {
        throw new MPDParseError(
          `Consecutive 0 !MIXER_INST tag '${tagId}' without intervening Type-1 placement in '${blockName}'`
        );
      }
      if (seenBlockTags.has(tagId)) {
        throw new MPDParseError(`Duplicate persistent 0 !MIXER_INST tag '${tagId}' in block '${blockName}'`);
      }
      seenBlockTags.add(tagId);
      awaitingType1ForTag = tagId;
      nodes.push({
        rawLine,
        lineType: 'META_MIXER_INST',
        mixerInstId: tagId,
        stepIndexInBlock: curStep,
      });
      continue;
    }

    if (/^[2345](?:\s|$)/.test(trimmed)) {
      throw new MPDParseError(
        `Inline LDraw Type-${trimmed[0]} primitive geometry is forbidden in strict .mpd block '${blockName}': ${trimmed}`
      );
    }

    if (/^1(?:\s|$)/.test(trimmed)) {
      const toks = trimmed.split(/\s+/);
      if (toks.length < 15) {
        throw new MPDParseError(
          `Malformed Type-1 line (expected >= 15 tokens, got ${toks.length}) in block '${blockName}': ${trimmed}`
        );
      }
      if (!/^\d+$/.test(toks[1])) {
        throw new MPDParseError(`Invalid Type-1 integer color code '${toks[1]}' in block '${blockName}'`);
      }
      const colorCode = parseInt(toks[1], 10);
      if (!Number.isSafeInteger(colorCode) || colorCode < 0) {
        throw new MPDParseError(`Out-of-range Type-1 color code '${toks[1]}' in block '${blockName}'`);
      }
      const pos: Vec3Tuple = [
        parseStrictFiniteNumber(toks[2], 'X', blockName),
        parseStrictFiniteNumber(toks[3], 'Y', blockName),
        parseStrictFiniteNumber(toks[4], 'Z', blockName),
      ];
      const rot: Mat3 = [
        parseStrictFiniteNumber(toks[5], 'R00', blockName),
        parseStrictFiniteNumber(toks[6], 'R01', blockName),
        parseStrictFiniteNumber(toks[7], 'R02', blockName),
        parseStrictFiniteNumber(toks[8], 'R10', blockName),
        parseStrictFiniteNumber(toks[9], 'R11', blockName),
        parseStrictFiniteNumber(toks[10], 'R12', blockName),
        parseStrictFiniteNumber(toks[11], 'R20', blockName),
        parseStrictFiniteNumber(toks[12], 'R21', blockName),
        parseStrictFiniteNumber(toks[13], 'R22', blockName),
      ];
      const targetRef = toks.slice(14).join(' ').trim();
      if (!targetRef) {
        throw new MPDParseError(`Missing Type-1 target reference in block '${blockName}': ${trimmed}`);
      }
      awaitingType1ForTag = null;
      hasContentInCurrentStep = true;
      nodes.push({
        rawLine,
        lineType: 'TYPE_1',
        colorCode,
        positionLDraw: pos,
        rotationLDraw: rot,
        targetRef,
        stepIndexInBlock: curStep,
      });
      continue;
    }

    if (!/^0(?:\s|$)/.test(trimmed)) {
      throw new MPDParseError(`Unsupported LDraw record syntax in block '${blockName}': ${trimmed}`);
    }

    nodes.push({ rawLine, lineType: 'OTHER', stepIndexInBlock: curStep });
  }

  if (awaitingType1ForTag !== null) {
    throw new MPDParseError(
      `Dangling 0 !MIXER_INST tag '${awaitingType1ForTag}' at end of block '${blockName}'`
    );
  }

  const stepCount = Math.max(1, hasContentInCurrentStep ? curStep + 1 : curStep);
  return { nodes, stepCount };
}

export function parseMPDDocument(
  mpdText: string,
  defaultParentColor = 15,
  maxExpandedLeaves = MAX_EXPANDED_MPD_LEAVES
): ParsedMPDDocument {
  const rawBlockMap = new Map<string, { displayName: string; rawLines: string[] }>();
  const blockOrder: string[] = [];
  const preambleLines: string[] = [];

  let curKey: string | null = null;
  let curDisplay = 'main.ldr';
  let curRawLines: string[] = [];

  for (const rawLine of mpdText.split(/\r?\n/)) {
    const mFile = rawLine.match(/^\s*0\s+FILE\s+(.+?)\s*$/i);
    if (mFile) {
      if (curKey !== null) {
        rawBlockMap.set(curKey, { displayName: curDisplay, rawLines: curRawLines });
      } else if (blockOrder.length === 0 && curRawLines.length > 0) {
        preambleLines.push(...curRawLines);
      }
      curDisplay = mFile[1].trim();
      curKey = curDisplay.toLowerCase();
      if (rawBlockMap.has(curKey)) {
        throw new MPDParseError(`Duplicate 0 FILE block '${curDisplay}' in MPD`);
      }
      blockOrder.push(curKey);
      curRawLines = [];
      continue;
    }
    if (/^\s*0\s+NOFILE\s*$/i.test(rawLine)) {
      if (curKey !== null) {
        rawBlockMap.set(curKey, { displayName: curDisplay, rawLines: curRawLines });
        curKey = null;
        curRawLines = [];
      }
      continue;
    }
    if (curKey !== null || blockOrder.length === 0) {
      curRawLines.push(rawLine);
    } else if (rawLine.trim()) {
      const leadTok = rawLine.trim().split(/\s+/)[0];
      if (leadTok !== '0' || /^0\s+!MIXER_INST(?:\s|$)/i.test(rawLine.trim())) {
        throw new MPDParseError(`Unexpected LDraw record outside 0 FILE ... 0 NOFILE block: ${rawLine.trim()}`);
      }
    }
  }

  if (curKey !== null) {
    rawBlockMap.set(curKey, { displayName: curDisplay, rawLines: curRawLines });
  }
  if (blockOrder.length === 0) {
    rawBlockMap.set('main.ldr', { displayName: 'main.ldr', rawLines: curRawLines });
    blockOrder.push('main.ldr');
  }

  const blocks = new Map<string, MPDSubmodelBlock>();
  for (const key of blockOrder) {
    const entry = rawBlockMap.get(key)!;
    const hdr = entry.rawLines.slice(0, 15).join('\n').toLowerCase();
    const isPartBlock =
      key.endsWith('.dat') ||
      hdr.includes('!ldraw_org part') ||
      hdr.includes('!ldraw_org primitive') ||
      hdr.includes('!ldraw_org subpart');
    if (isPartBlock) {
      throw new MPDParseError(
        `Embedded part/primitive definition block '${entry.displayName}' is forbidden in strict .mpd assemblies`
      );
    }
    const { nodes, stepCount } = parseBlockLines(entry.rawLines, entry.displayName);
    blocks.set(key, {
      name: key,
      displayName: entry.displayName,
      isPartBlock: false,
      lines: nodes,
      stepCount,
    });
  }

  const rootBlockName = blockOrder[0];
  const leaves: FlattenedWorldBrick[] = [];
  const submodelInstances: SubmodelInstanceSummary[] = [];
  const submodelMap = new Map<string, SubmodelInstanceSummary>();
  const seenLeafIds = new Set<string>();
  const seenSubmodelPaths = new Set<string>();
  let globalStepCursor = 0;

  function walk(
    blockName: string,
    rParent: Mat3,
    tParent: Vec3Tuple,
    inheritedColor: number,
    inheritedEdgeColor: number,
    instPath: string[],
    ownerSubInstId: string | null,
    activeStack: Set<string>,
    depth: number
  ): void {
    if (depth > MAX_MPD_RECURSION_DEPTH) {
      throw new MPDParseError(`MPD submodel recursion depth exceeded limit (${MAX_MPD_RECURSION_DEPTH}) at ${blockName}`);
    }
    if (activeStack.has(blockName)) {
      throw new MPDParseError(`Cyclic MPD submodel reference detected involving ${blockName}`);
    }
    const blk = blocks.get(blockName);
    if (!blk) return;

    const nextStack = new Set(activeStack);
    nextStack.add(blockName);

    let pendingInstTag: string | null = null;
    let localType1Idx = 0;
    let prevLocalStep = 0;

    for (let lineIdx = 0; lineIdx < blk.lines.length; lineIdx++) {
      const node = blk.lines[lineIdx];
      if (node.lineType === 'META_STEP') {
        globalStepCursor += 1;
        prevLocalStep = node.stepIndexInBlock + 1;
        continue;
      }
      if (node.lineType === 'META_MIXER_INST' && node.mixerInstId) {
        pendingInstTag = node.mixerInstId;
        continue;
      }
      if (node.lineType !== 'TYPE_1') {
        continue;
      }

      const rawColor = node.colorCode!;
      const effColor = rawColor === 16 ? inheritedColor : rawColor === 24 ? inheritedEdgeColor : rawColor;
      const effEdge = rawColor === 16 ? inheritedEdgeColor : 24;

      const rLocal = node.rotationLDraw!;
      const tLocal = node.positionLDraw!;
      const rWorld = mat3Mul(rParent, rLocal);
      const tWorld = vec3Add(mat3MulVec(rParent, tLocal), tParent);

      const rawRef = node.targetRef!;
      const refLow = rawRef.toLowerCase().replace(/\\/g, '/');
      const explicitId = pendingInstTag;
      pendingInstTag = null;
      const stepUid = explicitId ?? `${blockName}#${localType1Idx}`;
      localType1Idx += 1;

      const targetBlock = blocks.get(refLow);
      if (targetBlock && !targetBlock.isPartBlock) {
        const subInstId = explicitId ?? `sub:${[...instPath, stepUid].join('/')}`;
        const subPathKey = [...instPath, subInstId].join('/');
        if (seenSubmodelPaths.has(subPathKey)) {
          throw new MPDParseError(`Duplicate persistent submodelInstanceId '${subPathKey}' in MPD`);
        }
        seenSubmodelPaths.add(subPathKey);
        const summary: SubmodelInstanceSummary = {
          submodelInstanceId: subInstId,
          definitionName: refLow,
          displayName: targetBlock.displayName,
          parentBlockName: blockName,
          lineIndexInParentBlock: lineIdx,
          colorCode: effColor,
          worldPositionLDraw: canonicalizeVec3(tWorld),
          worldRotationLDraw: canonicalizeMat3(rWorld),
          leafBrickIds: [],
        };
        submodelInstances.push(summary);
        submodelMap.set(subInstId, summary);

        walk(
          refLow,
          rWorld,
          tWorld,
          effColor,
          effEdge,
          [...instPath, subInstId],
          subInstId,
          nextStack,
          depth + 1
        );
      } else {
        const partClean = refLow.replace(/\.(dat|ldr)$/i, '');
        const leafId =
          explicitId && instPath.length <= 1
            ? explicitId
            : instPath.length > 0
            ? `${instPath.join('/')}::${stepUid}`
            : stepUid;

        if (leaves.length >= maxExpandedLeaves) {
          throw new MPDParseError(
            `Expanded MPD leaf count exceeded safety cap (${maxExpandedLeaves}); rejecting exponential submodel expansion`
          );
        }
        if (seenLeafIds.has(leafId)) {
          throw new MPDParseError(`Duplicate persistent brickInstanceId '${leafId}' in MPD`);
        }
        seenLeafIds.add(leafId);

        const zup = ldrawPoseToTopoZUp(tWorld, rWorld);
        const leaf: FlattenedWorldBrick = {
          brickInstanceId: leafId,
          explicitTag: explicitId,
          submodelInstancePath: instPath,
          ownerSubmodelInstanceId: ownerSubInstId,
          definitionBlock: blockName,
          lineIndexInBlock: lineIdx,
          partId: partClean,
          rawPartRef: rawRef,
          resolvedColorId: effColor,
          resolvedEdgeColorId: effEdge,
          worldPosLDraw: canonicalizeVec3(tWorld),
          worldRotLDraw: canonicalizeMat3(rWorld),
          worldPosTopoZUp: canonicalizeVec3(zup.pos),
          worldRotTopoZUp: canonicalizeMat3(zup.rot),
          globalStepIndex: globalStepCursor,
          localStepIndex: prevLocalStep,
        };
        leaves.push(leaf);
        for (const ancId of instPath) {
          const s = submodelMap.get(ancId);
          if (s) s.leafBrickIds.push(leafId);
        }
      }
    }
  }

  walk(
    rootBlockName,
    mat3Identity(),
    [0, 0, 0],
    defaultParentColor,
    24,
    ['root'],
    null,
    new Set<string>(),
    0
  );

  const maxLeafStep = leaves.reduce((acc, l) => Math.max(acc, l.globalStepIndex), 0);
  return {
    preambleLines,
    blocks,
    blockOrder,
    rootBlockName,
    submodelInstances,
    leaves,
    totalBuildSteps: Math.max(1, maxLeafStep + 1),
  };
}

export function mpdDocumentToViewerModel(
  doc: ParsedMPDDocument,
  maxStepIndex?: number
): LDrawModel {
  const pieces: LDrawPiece[] = [];
  for (const lf of doc.leaves) {
    if (maxStepIndex !== undefined && lf.globalStepIndex > maxStepIndex) {
      continue;
    }
    const partWithExt = lf.partId.endsWith('.dat') ? lf.partId : `${lf.partId}.dat`;
    pieces.push({
      id: lf.brickInstanceId,
      colorCode: lf.resolvedColorId,
      position: new THREE.Vector3(lf.worldPosLDraw[0], lf.worldPosLDraw[1], lf.worldPosLDraw[2]),
      rotationMatrix: [...lf.worldRotLDraw] as RotationMatrix,
      partId: partWithExt,
    });
  }
  return {
    name: doc.rootBlockName,
    pieces,
  };
}
