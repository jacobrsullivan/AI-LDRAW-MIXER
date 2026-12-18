import React, { useEffect, useRef, useState } from 'react';
import {
  InstructionExportOptions,
  InstructionExportProgress,
  InstructionExportResult,
  InstructionSource,
  exportInstructions,
  ownedFromStudioState,
  withInstructionSteps,
} from '../api/instructionExport';
import { useStudioStore } from '../state/useStudioStore';

interface InstructionExportDialogProps {
  title: string;
  /** The verified model, or null after the reason has been shown elsewhere. */
  loadSource: () => Promise<InstructionSource | null>;
  onDownload: (blob: Blob, filename: string) => void;
  onClose: () => void;
}

const DENSITIES: Array<{ id: InstructionExportOptions['density']; label: string; hint: string }> = [
  { id: 'beginner', label: 'Beginner', hint: 'Up to 2 parts per step' },
  { id: 'standard', label: 'Standard', hint: 'Up to 4 parts per step' },
  { id: 'expert', label: 'Expert', hint: 'Up to 8 parts per step' },
];

export function progressText(p: InstructionExportProgress): string {
  switch (p.phase) {
    case 'planning':
      return 'Working out the building order…';
    case 'loading':
      return 'Loading part shapes…';
    case 'drawing':
      return `Drawing picture ${p.done} of ${p.total}`;
    case 'layout':
      return 'Laying out the pages…';
  }
}

export const InstructionExportDialog: React.FC<InstructionExportDialogProps> = ({
  title,
  loadSource,
  onDownload,
  onClose,
}) => {
  const [options, setOptions] = useState<InstructionExportOptions>({
    density: 'standard',
    page_size: 'a4',
    theme: 'screen',
  });
  const [progress, setProgress] = useState<InstructionExportProgress | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<InstructionExportResult | null>(null);
  const running = useRef<AbortController | null>(null);
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const busy = progress !== null;

  useEffect(() => {
    dialogRef.current?.focus();
    return () => running.current?.abort();
  }, []);

  const start = async () => {
    const controller = new AbortController();
    running.current = controller;
    const before = useStudioStore.getState();
    const assertUnchanged = () => {
      const now = useStudioStore.getState();
      if (now.sceneRevision !== before.sceneRevision || now.documentEpoch !== before.documentEpoch) {
        throw new Error('The model changed while the booklet was being made. Export it again.');
      }
    };
    setError(null);
    setResult(null);
    setProgress({ phase: 'planning', done: 0, total: 1 });
    try {
      const source = await loadSource();
      if (!source) throw new Error('The verified model could not be loaded.');
      const done = await exportInstructions({
        source,
        title,
        options,
        owned: ownedFromStudioState(before),
        signal: controller.signal,
        onProgress: (p) => {
          if (!controller.signal.aborted) setProgress(p);
        },
        assertUnchanged,
      });
      onDownload(done.pdf, done.filename);
      setResult(done);
      // Any edit parses the model again, which drops these step numbers with the plan they came from.
      const parsedDoc = withInstructionSteps(useStudioStore.getState().parsedDoc, done.stepOfBrick, done.stepCount);
      useStudioStore.setState({ parsedDoc, currentBuildStep: parsedDoc.totalBuildSteps - 1 });
    } catch (err) {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (running.current === controller) running.current = null;
      if (!controller.signal.aborted) setProgress(null);
    }
  };

  const cancel = () => {
    running.current?.abort();
    running.current = null;
    setProgress(null);
  };

  const choice = <K extends keyof InstructionExportOptions>(
    key: K,
    items: Array<{ id: InstructionExportOptions[K]; label: string; hint?: string }>,
    legend: string
  ) => (
    <fieldset className="instruction-choice" disabled={busy}>
      <legend>{legend}</legend>
      <div className="hud-pill-group">
        {items.map((item) => (
          <button
            key={String(item.id)}
            type="button"
            className={`hud-btn ${options[key] === item.id ? 'active' : ''}`}
            aria-pressed={options[key] === item.id}
            title={item.hint}
            onClick={() => setOptions((o) => ({ ...o, [key]: item.id }))}
            data-testid={`instruction-${String(key)}-${String(item.id)}`}
          >
            {item.label}
          </button>
        ))}
      </div>
    </fieldset>
  );

  const share = progress && progress.phase === 'drawing' ? progress.done / Math.max(1, progress.total) : undefined;

  return (
    <div className="instruction-dialog-backdrop">
      <div
        ref={dialogRef}
        className="instruction-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="instruction-dialog-title"
        tabIndex={-1}
        onKeyDown={(e) => {
          if (e.key === 'Escape' && !busy) onClose();
        }}
        data-testid="instruction-export-dialog"
      >
        <h2 id="instruction-dialog-title">Export instructions</h2>
        <p>Makes a PDF with numbered steps and a parts list for this model.</p>
        {choice('density', DENSITIES, 'Step size')}
        <p className="instruction-hint">{DENSITIES.find((d) => d.id === options.density)?.hint}</p>
        {choice('page_size', [{ id: 'a4', label: 'A4' }, { id: 'letter', label: 'Letter' }], 'Paper')}
        {choice(
          'theme',
          [
            { id: 'screen', label: 'For screens' },
            { id: 'print', label: 'For printing' },
          ],
          'Style'
        )}

        {progress && (
          <div className="instruction-progress" role="status" data-testid="instruction-progress">
            <span>{progressText(progress)}</span>
            <progress max={1} value={share} aria-label="Export progress" />
          </div>
        )}
        {error && (
          <p className="instruction-error" role="alert" data-testid="instruction-error">
            {error}
          </p>
        )}
        {result && (
          <p role="status" data-testid="instruction-done">
            Saved as {result.filename}. The step slider now follows the booklet. To edit the steps in LPub3D or BrickLink Studio, download the{' '}
            <a href={result.steppedMpdUrl} download data-testid="instruction-stepped-mpd">
              stepped LDraw file
            </a>
            .
          </p>
        )}

        <div className="instruction-actions">
          {busy ? (
            <button type="button" className="hud-btn" onClick={cancel} data-testid="btn-instruction-cancel">
              Cancel export
            </button>
          ) : (
            <>
              <button type="button" className="hud-btn" onClick={onClose} data-testid="btn-instruction-close">
                Close
              </button>
              <button
                type="button"
                className="hud-btn active"
                onClick={() => void start()}
                data-testid="btn-instruction-start"
              >
                Export PDF
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
