/**
 * Structure-Preserving Canonical `.mpd` / `.ldr` Serializer & Copy-on-Write Submodel Updater (`mpdSerializer.ts`).
 *
 * Guarantees (`Remediation F06, F07, §9`):
 *   - Preserves pre-`0 FILE` header/preamble lines, `0 FILE <displayName> ... 0 NOFILE` blocks,
 *     `0 STEP` boundaries, and `0 !MIXER_INST <id>` tags (normalizing Type-1 floats to 4 decimals).
 *   - Collision-free `0 !MIXER_INST` stamping: pre-scans all existing tags before allocating new IDs (`F07`).
 *   - Copy-on-write submodel unsharing (`F06`): when editing a single brick instance inside a `.ldr`
 *     definition referenced multiple times, clones the shared `.ldr` chain along that instance's path
 *     so sibling instances (locked or unlocked) retain their exact world poses and persistent IDs!
 */

import {
  MPDLineNode,
  MPDSubmodelBlock,
  Mat3,
  ParsedMPDDocument,
  Vec3Tuple,
  mat3Identity,
  mat3Mul,
  mat3MulVec,
  mat3Transpose,
  parseMPDDocument,
  vec3Sub,
} from './mpdParser';

function fmtNum(n: number): string {
  const rounded = Math.round(n * 10000) / 10000;
  if (Math.abs(rounded) < 1e-6) return '0';
  if (Number.isInteger(rounded)) return String(rounded);
  return Number(rounded.toFixed(4)).toString();
}

export function formatType1Line(
  colorCode: number,
  posLDraw: Vec3Tuple,
  rotLDraw: Mat3,
  targetRef: string
): string {
  const p = posLDraw.map(fmtNum).join(' ');
  const r = rotLDraw.map(fmtNum).join(' ');
  return `1 ${colorCode} ${p} ${r} ${targetRef}`;
}

/**
 * Serialize a `ParsedMPDDocument` back to canonical `.mpd` text preserving preamble lines,
 * `0 FILE`, `0 STEP`, `0 !MIXER_INST`, and comment lines.
 */
export function serializeMPDDocument(doc: ParsedMPDDocument): string {
  const isMultiBlock = doc.blockOrder.length > 1 || doc.rootBlockName !== 'main.ldr';
  const out: string[] = [];

  if (isMultiBlock && doc.preambleLines.length > 0) {
    out.push(...doc.preambleLines);
  }

  for (let bIdx = 0; bIdx < doc.blockOrder.length; bIdx++) {
    const key = doc.blockOrder[bIdx];
    const blk = doc.blocks.get(key)!;
    if (isMultiBlock) {
      out.push(`0 FILE ${blk.displayName}`);
    }
    for (const node of blk.lines) {
      if (node.lineType === 'TYPE_1') {
        out.push(
          formatType1Line(
            node.colorCode!,
            node.positionLDraw!,
            node.rotationLDraw!,
            node.targetRef!
          )
        );
      } else {
        out.push(node.rawLine);
      }
    }
    if (isMultiBlock) {
      out.push('0 NOFILE');
      if (bIdx < doc.blockOrder.length - 1) {
        out.push('');
      }
    }
  }
  return out.join('\n') + '\n';
}

/**
 * Stamp collision-free `0 !MIXER_INST <prefix>_NNNNN` tags onto untagged Type-1 lines (`F07`).
 * Pre-scans all existing `0 !MIXER_INST` tags across the entire document so mixed tagged/untagged
 * models never allocate a duplicate tag!
 */
export function stampMissingMixerInstanceTags(mpdText: string, prefix = 'inst'): string {
  const lines = mpdText.split(/\r?\n/);
  const reservedIds = new Set<string>();
  for (const ln of lines) {
    const m = ln.match(/^\s*0\s+!MIXER_INST\s+(\S+)/);
    if (m) {
      reservedIds.add(m[1].trim());
    }
  }

  const out: string[] = [];
  let counter = 0;
  let prevHasTag = false;

  for (const ln of lines) {
    const s = ln.trim();
    if (/^0\s+!MIXER_INST\s+\S+/.test(s)) {
      prevHasTag = true;
      out.push(ln);
      continue;
    }
    if (s.startsWith('1 ') && s.split(/\s+/).length >= 15 && !prevHasTag) {
      while (reservedIds.has(`${prefix}_${String(counter).padStart(5, '0')}`)) {
        counter += 1;
      }
      const candId = `${prefix}_${String(counter).padStart(5, '0')}`;
      reservedIds.add(candId);
      out.push(`0 !MIXER_INST ${candId}`);
      counter += 1;
    }
    prevHasTag = false;
    out.push(ln);
  }
  return out.join('\n');
}

function cloneLineNode(node: MPDLineNode): MPDLineNode {
  return {
    ...node,
    positionLDraw: node.positionLDraw ? [...node.positionLDraw] : undefined,
    rotationLDraw: node.rotationLDraw ? ([...node.rotationLDraw] as Mat3) : undefined,
  };
}

function cloneSubmodelBlock(blk: MPDSubmodelBlock, newKey: string, newDisplayName: string): MPDSubmodelBlock {
  return {
    name: newKey,
    displayName: newDisplayName,
    isPartBlock: blk.isPartBlock,
    stepCount: blk.stepCount,
    lines: blk.lines.map(cloneLineNode),
  };
}

export interface UpdateBrickOptions {
  scope?: 'INSTANCE_ONLY' | 'SHARED_DEFINITION';
  lockedInstanceIds?: string[];
}

/**
 * Update a leaf brick's world-space LDraw pose and/or color inside an `.mpd` string:
 *   - Enforces `lockedInstanceIds` on both the target brick and any affected world bricks.
 *   - When `scope === 'INSTANCE_ONLY'` (default) and an ancestor submodel definition is shared across
 *     multiple instances (`F06`), copy-on-write clones that `.ldr` definition chain so sibling instances
 *     stay untouched at their original world poses!
 */
export function updateBrickInMPDText(
  mpdText: string,
  brickInstanceId: string,
  updates: {
    worldPosLDraw?: Vec3Tuple;
    worldRotLDraw?: Mat3;
    colorId?: number;
  },
  options: UpdateBrickOptions = {}
): string {
  const scope = options.scope ?? 'INSTANCE_ONLY';
  const lockedSet = new Set(options.lockedInstanceIds ?? []);

  let doc = parseMPDDocument(mpdText);
  let leaf = doc.leaves.find((l) => l.brickInstanceId === brickInstanceId);
  if (!leaf) return mpdText;

  // Reject immediately if target leaf or any of its ancestor submodel instances is locked
  if (lockedSet.has(brickInstanceId) || leaf.submodelInstancePath.some((anc) => lockedSet.has(anc))) {
    return mpdText;
  }

  const beforeLockedMap = new Map(
    doc.leaves
      .filter((l) => lockedSet.has(l.brickInstanceId) || l.submodelInstancePath.some((a) => lockedSet.has(a)))
      .map((l) => [l.brickInstanceId, l])
  );

  // Copy-on-write unshare any repeated `.ldr` definition blocks along `leaf.submodelInstancePath` (`F06`)
  if (scope === 'INSTANCE_ONLY' && leaf.submodelInstancePath.length > 1) {
    let didCowClone = false;
    // Walk top-down from `path[1]` (first submodel under `'root'`) to deepest submodel
    for (let pIdx = 1; pIdx < leaf.submodelInstancePath.length; pIdx++) {
      const subInstId = leaf.submodelInstancePath[pIdx];
      const subSummary = doc.submodelInstances.find((s) => s.submodelInstanceId === subInstId);
      if (!subSummary) continue;

      const refCount = doc.submodelInstances.filter(
        (s) => s.definitionName === subSummary.definitionName
      ).length;
      if (refCount <= 1) continue;

      const origBlk = doc.blocks.get(subSummary.definitionName);
      const parentBlk = doc.blocks.get(subSummary.parentBlockName);
      if (!origBlk || !parentBlk) continue;

      const baseStem = origBlk.displayName.replace(/\.ldr$/i, '');
      let cowSeq = 1;
      while (doc.blocks.has(`${baseStem.toLowerCase()}__cow_${cowSeq}.ldr`)) {
        cowSeq += 1;
      }
      const newDisplay = `${baseStem}__cow_${cowSeq}.ldr`;
      const newKey = newDisplay.toLowerCase();

      const clonedBlk = cloneSubmodelBlock(origBlk, newKey, newDisplay);
      doc.blocks.set(newKey, clonedBlk);
      doc.blockOrder.push(newKey);

      const parentNode = parentBlk.lines[subSummary.lineIndexInParentBlock];
      if (parentNode && parentNode.lineType === 'TYPE_1') {
        parentNode.targetRef = newDisplay;
        didCowClone = true;
      }
      // Re-parse after unsharing this level so child parentBlockName pointers reflect `newKey`
      if (didCowClone) {
        doc = parseMPDDocument(serializeMPDDocument(doc));
      }
    }
    if (didCowClone) {
      leaf = doc.leaves.find((l) => l.brickInstanceId === brickInstanceId);
      if (!leaf) return mpdText;
    }
  }

  let rParent: Mat3 = mat3Identity();
  let tParent: Vec3Tuple = [0, 0, 0];
  if (leaf.ownerSubmodelInstanceId) {
    const sub = doc.submodelInstances.find((s) => s.submodelInstanceId === leaf!.ownerSubmodelInstanceId);
    if (sub) {
      rParent = sub.worldRotationLDraw;
      tParent = sub.worldPositionLDraw;
    }
  }
  const rParentInv = mat3Transpose(rParent);

  const blk = doc.blocks.get(leaf.definitionBlock);
  if (!blk) return mpdText;
  const node = blk.lines[leaf.lineIndexInBlock];
  if (!node || node.lineType !== 'TYPE_1') return mpdText;

  if (updates.worldPosLDraw) {
    node.positionLDraw = mat3MulVec(rParentInv, vec3Sub(updates.worldPosLDraw, tParent));
  }
  if (updates.worldRotLDraw) {
    node.rotationLDraw = mat3Mul(rParentInv, updates.worldRotLDraw);
  }
  if (updates.colorId !== undefined) {
    node.colorCode = updates.colorId;
  }

  const candidateMpd = serializeMPDDocument(doc);

  // Final safety check: verify zero world-pose or color drift on any locked sibling (`F06`)
  if (beforeLockedMap.size > 0) {
    const afterDoc = parseMPDDocument(candidateMpd);
    const afterById = new Map(afterDoc.leaves.map((l) => [l.brickInstanceId, l]));
    for (const [lid, bf] of beforeLockedMap.entries()) {
      const af = afterById.get(lid);
      if (!af || af.partId !== bf.partId || af.resolvedColorId !== bf.resolvedColorId) {
        return mpdText;
      }
      const posErr = Math.max(
        Math.abs(af.worldPosLDraw[0] - bf.worldPosLDraw[0]),
        Math.abs(af.worldPosLDraw[1] - bf.worldPosLDraw[1]),
        Math.abs(af.worldPosLDraw[2] - bf.worldPosLDraw[2])
      );
      let rotErr = 0;
      for (let k = 0; k < 9; k++) {
        rotErr = Math.max(rotErr, Math.abs(af.worldRotLDraw[k] - bf.worldRotLDraw[k]));
      }
      if (posErr > 1e-3 || rotErr > 1e-4) {
        return mpdText;
      }
    }
  }

  return candidateMpd;
}
