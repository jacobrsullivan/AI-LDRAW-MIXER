/**
 * Instance-Exact Viewport Reconciliation & Four-Clock Tracker (`Phase Y4`, `ARCH-04`, `App. A Y4`).
 *
 * Separates the four distinct 3D viewport lifecycle events per `(sceneRevision, reconcileEpoch)`:
 *   1. Asset fetched (`PartGeometryLoader` cache / network)
 *   2. Per-instance `addPiece()` promise settled (`!superseded`)
 *   3. Brick instance drawable (`userData.isLoadedDatPiece === true`) vs. failed (`false` -> `missingPartIds`)
 *   4. Actual WebGL frame rendered (`SceneManager` post-render hook after `renderer.render(scene, camera)`)
 *
 * Only the rendered WebGL frame (`notifyFrameRendered`) sets `firstDrawableFrameMs` and transitions
 * status from `"Loading parts (0 of Y)"` to `"First pieces visible — loaded X of Y"` (or `"Loaded X of Y"`).
 */

export type ViewportAssetClockState =
  | 'IDLE'
  | 'LOADING_INITIAL'
  | 'FIRST_PIECES_VISIBLE'
  | 'STALLED_PARTIAL'
  | 'LOADED_COMPLETE'
  | 'LOADED_PARTIAL'
  | 'ZERO_DRAWABLE'
  | 'SIMPLIFIED_NO_WEBGL';

export type WorkerBuildClockState =
  | 'IDLE'
  | 'RUNNING'
  | 'SUCCEEDED'
  | 'CERTIFIED_PARTIAL'
  | 'WALL_CLOCK_TIMEOUT'
  | 'CANDIDATE_BUDGET_EXHAUSTED'
  | 'STALE_REVISION_CONFLICT'
  | 'FAILED';

export type JobStatusPollClockState = 'IDLE' | 'POLLING' | 'DISCONNECTED' | 'COMPLETE';

export type SessionSyncClockState =
  | 'PENDING'
  | 'SYNCING'
  | 'SYNCED'
  | 'DELAYED'
  | 'CONFLICT'
  | 'UNREACHABLE';

export interface ViewportEpochDiagnostics {
  sceneRevision: string;
  reconcileEpoch: number;
  expectedInstances: number;
  reusedDrawableInstances: number;
  newlyDrawableInstances: number;
  drawableInstances: number;
  failedInstances: number;
  missingPartIds: string[];
  inFlightInstances: number;
  inFlightPartIds: string[];
  stalledPartIds: string[];
  firstDrawableFrameRendered: boolean;
  firstDrawableFrameMs: number | null;
  fitCompletedMs: number | null;
  elapsedAssetLoadMs: number;
  cameraTouchedByUser: boolean;
  statusPhase: ViewportAssetClockState;
  statusPillText: string;
}

export interface FourClockSnapshot {
  workerBuildClock: WorkerBuildClockState;
  jobStatusPollClock: JobStatusPollClockState;
  sessionSyncClock: SessionSyncClockState;
  viewportAssetClock: ViewportAssetClockState;
}

export function normalizePartAssetId(partId: string): string {
  const trimmed = (partId || '').trim().toLowerCase();
  if (!trimmed) return 'unknown.dat';
  return trimmed.endsWith('.dat') ? trimmed : `${trimmed}.dat`;
}

export function createInitialViewportDiagnostics(
  sceneRevision: string,
  expectedInstances: number
): ViewportEpochDiagnostics {
  return {
    sceneRevision,
    reconcileEpoch: 0,
    expectedInstances,
    reusedDrawableInstances: 0,
    newlyDrawableInstances: 0,
    drawableInstances: 0,
    failedInstances: 0,
    missingPartIds: [],
    inFlightInstances: expectedInstances,
    inFlightPartIds: [],
    stalledPartIds: [],
    firstDrawableFrameRendered: false,
    firstDrawableFrameMs: null,
    fitCompletedMs: null,
    elapsedAssetLoadMs: 0,
    cameraTouchedByUser: false,
    statusPhase: expectedInstances > 0 ? 'LOADING_INITIAL' : 'LOADED_COMPLETE',
    statusPillText: expectedInstances > 0 ? `Loading parts (0 of ${expectedInstances})` : 'Loaded 0 of 0',
  };
}

export function computeViewportAssetClockState(d: {
  simplifiedNoWebgl?: boolean;
  expectedInstances: number;
  drawableInstances: number;
  failedInstances: number;
  inFlightInstances: number;
  stalledPartIds: string[];
  firstDrawableFrameRendered: boolean;
}): ViewportAssetClockState {
  if (d.simplifiedNoWebgl) return 'SIMPLIFIED_NO_WEBGL';
  if (d.expectedInstances === 0) return 'LOADED_COMPLETE';
  if (d.inFlightInstances > 0) {
    if (!d.firstDrawableFrameRendered || d.drawableInstances === 0) {
      return d.stalledPartIds.length > 0 ? 'STALLED_PARTIAL' : 'LOADING_INITIAL';
    }
    return d.stalledPartIds.length > 0 ? 'STALLED_PARTIAL' : 'FIRST_PIECES_VISIBLE';
  }
  if (d.drawableInstances === 0) {
    return d.firstDrawableFrameRendered || d.failedInstances >= d.expectedInstances
      ? 'ZERO_DRAWABLE'
      : 'LOADING_INITIAL';
  }
  if (!d.firstDrawableFrameRendered) {
    return 'LOADING_INITIAL';
  }
  return d.failedInstances > 0 || d.drawableInstances < d.expectedInstances
    ? 'LOADED_PARTIAL'
    : 'LOADED_COMPLETE';
}

export function computeViewportStatusPillText(d: {
  statusPhase: ViewportAssetClockState;
  expectedInstances: number;
  drawableInstances: number;
  inFlightInstances: number;
  firstDrawableFrameRendered: boolean;
}): string {
  if (d.statusPhase === 'SIMPLIFIED_NO_WEBGL') {
    return 'Simplified preview';
  }
  if (d.expectedInstances === 0) {
    return 'Loaded 0 of 0';
  }
  if (!d.firstDrawableFrameRendered) {
    if (d.inFlightInstances === 0 && d.drawableInstances === 0) {
      return `Loaded 0 of ${d.expectedInstances}`;
    }
    return `Loading parts (0 of ${d.expectedInstances})`;
  }
  if (d.inFlightInstances > 0) {
    return `First pieces visible — loaded ${d.drawableInstances} of ${d.expectedInstances}`;
  }
  return `Loaded ${d.drawableInstances} of ${d.expectedInstances}`;
}

export function deriveFourClockSnapshot(inputs: {
  activeJobId: string | null;
  statusDisconnectedJobId: string | null;
  lastTerminalJob: { terminalStatus: string; budgetExhaustionKind: string | null } | null;
  sessionSyncState: SessionSyncClockState;
  viewportDiagnostics: ViewportEpochDiagnostics;
}): FourClockSnapshot {
  let workerBuildClock: WorkerBuildClockState = 'IDLE';
  if (inputs.activeJobId) {
    workerBuildClock = 'RUNNING';
  } else if (inputs.statusDisconnectedJobId) {
    // Poll disconnect NEVER misclassifies the backend worker clock as TIMED_OUT or FAILED
    workerBuildClock = 'RUNNING';
  } else if (inputs.lastTerminalJob) {
    const ts = inputs.lastTerminalJob.terminalStatus;
    if (ts === 'SUCCEEDED') {
      workerBuildClock = 'SUCCEEDED';
    } else if (ts === 'CERTIFIED_PARTIAL') {
      workerBuildClock = 'CERTIFIED_PARTIAL';
    } else if (ts === 'NO_CERTIFIED_RESULT_WITHIN_BUDGET') {
      workerBuildClock =
        inputs.lastTerminalJob.budgetExhaustionKind === 'WALL_CLOCK_TIMEOUT'
          ? 'WALL_CLOCK_TIMEOUT'
          : 'CANDIDATE_BUDGET_EXHAUSTED';
    } else if (ts === 'STALE_REVISION_CONFLICT') {
      workerBuildClock = 'STALE_REVISION_CONFLICT';
    } else {
      workerBuildClock = 'FAILED';
    }
  }

  let jobStatusPollClock: JobStatusPollClockState = 'IDLE';
  if (inputs.statusDisconnectedJobId) {
    jobStatusPollClock = 'DISCONNECTED';
  } else if (inputs.activeJobId) {
    jobStatusPollClock = 'POLLING';
  } else if (inputs.lastTerminalJob) {
    jobStatusPollClock = 'COMPLETE';
  }

  return {
    workerBuildClock,
    jobStatusPollClock,
    sessionSyncClock: inputs.sessionSyncState,
    viewportAssetClock: inputs.viewportDiagnostics.statusPhase,
  };
}

export interface ViewportEpochTrackerOptions {
  sceneRevision: string;
  reconcileEpoch: number;
  expectedInstances: number;
  isEpochCurrent: () => boolean;
  onChange?: (snapshot: ViewportEpochDiagnostics) => void;
  stallThresholdMs?: number;
  nowPerfMs?: () => number;
}

/**
 * Epoch-scoped instance load & frame tracker with deterministic stall-timer cancellation on supersede.
 */
export class ViewportEpochTracker {
  private _sceneRevision: string;
  public readonly reconcileEpoch: number;
  private readonly expectedInstances: number;
  private readonly isEpochCurrent: () => boolean;
  private readonly onChange?: (snapshot: ViewportEpochDiagnostics) => void;
  private readonly stallThresholdMs: number;
  private readonly nowFn: () => number;
  private readonly startedAtMs: number;

  private reusedDrawableInstances = 0;
  private newlyDrawableInstances = 0;
  private failedInstances = 0;
  private readonly missingPartSet = new Set<string>();
  private readonly inFlightByInstanceKey = new Map<string, string>();
  private stallTriggered = false;
  private stallTimerId: ReturnType<typeof setTimeout> | null = null;
  private firstDrawableFrameRendered = false;
  private firstDrawableFrameMs: number | null = null;
  private fitCompletedMs: number | null = null;
  private latestLoadElapsedMs = 0;
  private cameraTouched = false;
  private simplifiedNoWebgl = false;
  private disposed = false;

  constructor(opts: ViewportEpochTrackerOptions) {
    this._sceneRevision = opts.sceneRevision;
    this.reconcileEpoch = opts.reconcileEpoch;
    this.expectedInstances = Math.max(0, opts.expectedInstances);
    this.isEpochCurrent = opts.isEpochCurrent;
    this.onChange = opts.onChange;
    this.stallThresholdMs = opts.stallThresholdMs ?? 1500;
    this.nowFn = opts.nowPerfMs ?? (() => performance.now());
    this.startedAtMs = this.nowFn();
  }

  public get sceneRevision(): string {
    return this._sceneRevision;
  }

  public updateSceneRevision(nextRevision: string): void {
    if (this.disposed || !nextRevision || nextRevision === this._sceneRevision) return;
    this._sceneRevision = nextRevision;
    this.emit();
  }

  private isActive(): boolean {
    return !this.disposed && this.isEpochCurrent();
  }

  private elapsedMs(): number {
    return Math.max(0, Math.round((this.nowFn() - this.startedAtMs) * 100) / 100);
  }

  public beginInventoryPass(reusedDrawableCount: number, inFlightEntries: Array<{ key: string; partId: string }>): void {
    if (!this.isActive()) return;
    this.reusedDrawableInstances = Math.max(0, reusedDrawableCount);
    this.inFlightByInstanceKey.clear();
    for (const entry of inFlightEntries) {
      this.inFlightByInstanceKey.set(entry.key, normalizePartAssetId(entry.partId));
    }
    this.latestLoadElapsedMs = this.elapsedMs();

    this.clearStallTimer();
    if (this.inFlightByInstanceKey.size > 0 && this.stallThresholdMs > 0) {
      this.stallTimerId = setTimeout(() => {
        this.stallTimerId = null;
        if (!this.isActive() || this.inFlightByInstanceKey.size === 0) return;
        this.stallTriggered = true;
        this.emit();
      }, this.stallThresholdMs);
    }
    this.emit();
  }

  public recordInstanceSettled(
    instanceKey: string,
    partId: string,
    outcome: { superseded: boolean; isLoadedDatPiece: boolean }
  ): void {
    if (!this.isActive() || outcome.superseded) {
      return;
    }
    this.inFlightByInstanceKey.delete(instanceKey);
    const normPart = normalizePartAssetId(partId);
    if (outcome.isLoadedDatPiece) {
      this.newlyDrawableInstances += 1;
    } else {
      this.failedInstances += 1;
      this.missingPartSet.add(normPart);
    }
    this.latestLoadElapsedMs = this.elapsedMs();
    if (this.inFlightByInstanceKey.size === 0) {
      this.stallTriggered = false;
      this.clearStallTimer();
    }
    this.emit();
  }

  public notifyFrameRendered(): boolean {
    if (!this.isActive()) return false;
    const drawable = this.reusedDrawableInstances + this.newlyDrawableInstances;
    if (this.expectedInstances > 0 && drawable < 1) {
      return false;
    }
    if (!this.firstDrawableFrameRendered) {
      this.firstDrawableFrameRendered = true;
      this.firstDrawableFrameMs = this.elapsedMs();
      this.emit();
      return true;
    }
    return false;
  }

  public recordFitCompleted(): void {
    if (!this.isActive()) return;
    this.fitCompletedMs = this.elapsedMs();
    this.emit();
  }

  public markCameraTouched(): void {
    if (this.disposed) return;
    if (!this.cameraTouched) {
      this.cameraTouched = true;
      if (this.isEpochCurrent()) {
        this.emit();
      }
    }
  }

  public get cameraTouchedByUser(): boolean {
    return this.cameraTouched;
  }

  public markSimplifiedNoWebgl(): void {
    this.simplifiedNoWebgl = true;
    this.clearStallTimer();
    this.emit();
  }

  public getSnapshot(): ViewportEpochDiagnostics {
    const drawableInstances = this.reusedDrawableInstances + this.newlyDrawableInstances;
    const inFlightInstances = Math.max(
      0,
      this.expectedInstances - drawableInstances - this.failedInstances
    );
    const inFlightPartIds = Array.from(new Set(this.inFlightByInstanceKey.values())).sort();
    const stalledPartIds = this.stallTriggered && inFlightInstances > 0 ? inFlightPartIds : [];
    const missingPartIds = Array.from(this.missingPartSet).sort();

    const statusPhase = computeViewportAssetClockState({
      simplifiedNoWebgl: this.simplifiedNoWebgl,
      expectedInstances: this.expectedInstances,
      drawableInstances,
      failedInstances: this.failedInstances,
      inFlightInstances,
      stalledPartIds,
      firstDrawableFrameRendered: this.firstDrawableFrameRendered,
    });

    const statusPillText = computeViewportStatusPillText({
      statusPhase,
      expectedInstances: this.expectedInstances,
      drawableInstances,
      inFlightInstances,
      firstDrawableFrameRendered: this.firstDrawableFrameRendered,
    });

    return {
      sceneRevision: this.sceneRevision,
      reconcileEpoch: this.reconcileEpoch,
      expectedInstances: this.expectedInstances,
      reusedDrawableInstances: this.reusedDrawableInstances,
      newlyDrawableInstances: this.newlyDrawableInstances,
      drawableInstances,
      failedInstances: this.failedInstances,
      missingPartIds,
      inFlightInstances,
      inFlightPartIds,
      stalledPartIds,
      firstDrawableFrameRendered: this.firstDrawableFrameRendered,
      firstDrawableFrameMs: this.firstDrawableFrameMs,
      fitCompletedMs: this.fitCompletedMs,
      elapsedAssetLoadMs: this.latestLoadElapsedMs,
      cameraTouchedByUser: this.cameraTouched,
      statusPhase,
      statusPillText,
    };
  }

  private emit(): void {
    if (!this.isActive()) return;
    this.onChange?.(this.getSnapshot());
  }

  private clearStallTimer(): void {
    if (this.stallTimerId !== null) {
      clearTimeout(this.stallTimerId);
      this.stallTimerId = null;
    }
  }

  public dispose(): void {
    this.disposed = true;
    this.clearStallTimer();
  }
}
