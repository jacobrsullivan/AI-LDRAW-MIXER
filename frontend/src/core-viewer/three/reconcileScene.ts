import { LDrawModel, LDrawPiece } from '../ldraw/LDrawDataModels';
import { SceneManager } from './SceneManager';
import { positionsEqual, transformsEqual } from './LDrawTransforms';
import { normalizePartAssetId } from './viewportLoadTracker';

/**
 * Interface for reconciliation statistics (`X2.1` + `Phase Y4.1` instance-exact accounting)
 */
export interface ReconciliationStats {
  piecesAdded: number;
  piecesRemoved: number;
  piecesUpdated: number;
  totalPieces: number;
  loadedPieces: number;
  reusedDrawableInstances: number;
  newlyDrawableInstances: number;
  failedInstances: number;
  missingPartIds: string[];
  superseded: boolean;
  reconciliationTime: number;
}

export interface ReconcileSceneOptions {
  sceneRevision?: string;
  onEpochStarted?: (ctx: {
    epoch: number;
    sceneRevision: string;
    expectedInstances: number;
    reusedDrawableInstances: number;
    inFlightEntries: Array<{ key: string; partId: string }>;
  }) => void;
  onInstanceSettled?: (ctx: {
    epoch: number;
    sceneRevision: string;
    instanceKey: string;
    partId: string;
    superseded: boolean;
    isLoadedDatPiece: boolean;
  }) => void;
}

/**
 * Smart scene reconciliation function that updates only changed objects, streams per-instance
 * `.dat` settlement events (`+K` when `K` instances share one `PartGeometryLoader` promise),
 * and guards against late async `.dat` completions from superseded revisions (`X2.1`, `Y4.1`).
 */
export async function reconcileScene(
  sceneManager: SceneManager,
  newModel: LDrawModel,
  options?: ReconcileSceneOptions
): Promise<ReconciliationStats> {
  const startTime = performance.now();
  const targetRev = options?.sceneRevision ?? '';
  const epoch = sceneManager.beginReconcileEpoch(targetRev);
  const shouldCancel = () => !sceneManager.isReconcileEpochCurrent(epoch, targetRev);

  const stats: ReconciliationStats = {
    piecesAdded: 0,
    piecesRemoved: 0,
    piecesUpdated: 0,
    totalPieces: newModel.pieces.length,
    loadedPieces: 0,
    reusedDrawableInstances: 0,
    newlyDrawableInstances: 0,
    failedInstances: 0,
    missingPartIds: [],
    superseded: false,
    reconciliationTime: 0,
  };

  const existingPieces = sceneManager.getPieces();
  const existingPieceIds = new Set(existingPieces.keys());
  const newPieceMap = new Map(newModel.pieces.map((p) => [p.id, p]));

  const pieceManager = sceneManager.getPieceManager();
  const previousPiecesById = new Map<string, LDrawPiece>();
  const previousModel = pieceManager?.getLDrawModel();
  if (previousModel) {
    for (const prevPiece of previousModel.pieces) {
      if (prevPiece.id) {
        previousPiecesById.set(prevPiece.id.toString(), prevPiece);
      }
    }
  }
  if (pieceManager) {
    pieceManager.setLDrawModel(newModel);
  }

  // Step 1: Remove deleted pieces
  for (const existingId of existingPieceIds) {
    if (!newPieceMap.has(existingId)) {
      sceneManager.removePiece(existingId);
      stats.piecesRemoved++;
    }
  }

  // Step 2: Partition kept drawable instances vs. newly added / retried instances
  const pendingPieces: Array<{ instanceKey: string; piece: LDrawPiece }> = [];

  newModel.pieces.forEach((piece, idx) => {
    const pieceId = piece.id?.toString() || `piece_${idx}`;
    const existingObj = piece.id ? existingPieces.get(piece.id.toString()) : undefined;
    const prevPiece = piece.id ? previousPiecesById.get(piece.id.toString()) : undefined;
    const renderedPartId = String(existingObj?.userData?.partId ?? prevPiece?.partId ?? '');
    const renderedColor = existingObj?.userData?.colorCode ?? prevPiece?.colorCode;
    const sameMold =
      Boolean(existingObj) &&
      normalizePartAssetId(renderedPartId) === normalizePartAssetId(piece.partId);
    const sameColor = Boolean(existingObj) && renderedColor === piece.colorCode;
    const alreadyDrawable = Boolean(existingObj?.userData?.isLoadedDatPiece === true);

    if (existingObj && prevPiece && sameMold && sameColor && alreadyDrawable) {
      const needsUpdate =
        !positionsEqual(prevPiece.position, piece.position) ||
        !transformsEqual(prevPiece.rotationMatrix, piece.rotationMatrix);

      if (needsUpdate) {
        sceneManager.updatePiece(pieceId, {
          position: piece.position,
          rotationMatrix: piece.rotationMatrix,
          partId: piece.partId,
        });
        stats.piecesUpdated++;
      }
      stats.reusedDrawableInstances++;
    } else {
      if (existingObj && piece.id) {
        sceneManager.removePiece(piece.id.toString());
      }
      pendingPieces.push({
        instanceKey: `${pieceId}#${idx}`,
        piece,
      });
    }
  });

  options?.onEpochStarted?.({
    epoch,
    sceneRevision: targetRev,
    expectedInstances: newModel.pieces.length,
    reusedDrawableInstances: stats.reusedDrawableInstances,
    inFlightEntries: pendingPieces.map((entry) => ({
      key: entry.instanceKey,
      partId: entry.piece.partId,
    })),
  });

  const missingSet = new Set<string>();
  const updatePromises: Promise<void>[] = pendingPieces.map(({ instanceKey, piece }) => {
    stats.piecesAdded++;
    return sceneManager
      .addPiece(piece, shouldCancel)
      .then((obj) => {
        const superseded = Boolean(obj?.userData?.superseded) || shouldCancel();
        const isLoadedDatPiece = !superseded && Boolean(obj?.userData?.isLoadedDatPiece === true);
        if (superseded) {
          stats.piecesAdded--;
        } else if (isLoadedDatPiece) {
          stats.newlyDrawableInstances++;
        } else {
          stats.piecesAdded--;
          stats.failedInstances++;
          missingSet.add(normalizePartAssetId(piece.partId));
        }
        options?.onInstanceSettled?.({
          epoch,
          sceneRevision: targetRev,
          instanceKey,
          partId: piece.partId,
          superseded,
          isLoadedDatPiece,
        });
      })
      .catch(() => {
        const superseded = shouldCancel();
        stats.piecesAdded--;
        if (!superseded) {
          stats.failedInstances++;
          missingSet.add(normalizePartAssetId(piece.partId));
        }
        options?.onInstanceSettled?.({
          epoch,
          sceneRevision: targetRev,
          instanceKey,
          partId: piece.partId,
          superseded,
          isLoadedDatPiece: false,
        });
      });
  });

  await Promise.all(updatePromises);

  if (shouldCancel()) {
    stats.superseded = true;
    stats.reconciliationTime = performance.now() - startTime;
    return stats;
  }

  let loadedCnt = 0;
  for (const pObj of sceneManager.getPieces().values()) {
    if (pObj.userData?.isLoadedDatPiece === true) {
      loadedCnt += 1;
    }
  }
  stats.loadedPieces = loadedCnt;
  stats.missingPartIds = Array.from(missingSet).sort();
  stats.reconciliationTime = performance.now() - startTime;

  return stats;
}

/**
 * Debounced reconciliation wrapper to prevent excessive updates
 */
export function createDebouncedReconciler(
  sceneManager: SceneManager,
  debounceMs: number = 100
): (newModel: LDrawModel) => Promise<ReconciliationStats> {
  let timeoutId: ReturnType<typeof setTimeout> | null = null;
  let pendingModel: LDrawModel | null = null;
  let resolvePromise: ((stats: ReconciliationStats) => void) | null = null;

  return (newModel: LDrawModel): Promise<ReconciliationStats> => {
    pendingModel = newModel;

    return new Promise((resolve) => {
      resolvePromise = resolve;

      if (timeoutId) {
        clearTimeout(timeoutId);
      }

      timeoutId = setTimeout(async () => {
        if (pendingModel && resolvePromise) {
          try {
            const stats = await reconcileScene(sceneManager, pendingModel);
            resolvePromise(stats);
          } catch (error) {
            console.error('Reconciliation error:', error);
            resolvePromise({
              piecesAdded: 0,
              piecesRemoved: 0,
              piecesUpdated: 0,
              totalPieces: pendingModel?.pieces.length || 0,
              loadedPieces: 0,
              reusedDrawableInstances: 0,
              newlyDrawableInstances: 0,
              failedInstances: 0,
              missingPartIds: [],
              superseded: false,
              reconciliationTime: 0,
            });
          }

          timeoutId = null;
          pendingModel = null;
          resolvePromise = null;
        }
      }, debounceMs);
    });
  };
}
