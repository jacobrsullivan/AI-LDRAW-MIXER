import React, { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { InventoryLedgerPanel } from '../panels/InventoryLedgerPanel';
import { INITIAL_STARTER_MPD } from '../state/verifiedDocumentSlice';
import { useStudioStore } from '../state/useStudioStore';

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

describe('BrickLink export names colors it could not match', () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    useStudioStore.getState().loadMPDScene(INITIAL_STARTER_MPD, { recordHistory: false });
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:bom');
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    host = document.createElement('div');
    document.body.appendChild(host);
    root = createRoot(host);
  });

  afterEach(async () => {
    await act(async () => root.unmount());
    host.remove();
    vi.restoreAllMocks();
  });

  async function exportWith(unmapped: unknown): Promise<string> {
    vi.spyOn(globalThis, 'fetch').mockImplementation(
      async () =>
        new Response(
          JSON.stringify({
            filename: 'bricklink_wanted_list.xml',
            mime_type: 'application/xml',
            content: '<INVENTORY></INVENTORY>',
            total_pieces: 8,
            distinct_lots: 3,
            unmapped_colors: unmapped,
          }),
          { status: 200 }
        )
    );
    await act(async () => root.render(<InventoryLedgerPanel suggestedAdditions={[]} />));
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="btn-export-bricklink-xml"]')!.click();
    });
    return host.querySelector('[data-testid="export-bom-confirmation"]')?.textContent ?? '';
  }

  it('tells the user which parts still need a color', async () => {
    const text = await exportWith([{ color_id: 10002, color_name: 'Rubber Green', quantity: 3 }]);
    expect(text).toContain('8 pcs across 3 lots');
    expect(text).toContain('Rubber Green (3 pcs)');
    expect(text).toContain('Choose a color');
  });

  it('shows no warning when every color matched', async () => {
    const text = await exportWith([]);
    expect(text).toContain('8 pcs across 3 lots');
    expect(text).not.toContain('Choose a color');
  });
});
