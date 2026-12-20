import { trackMixerEvent } from '../api/analytics';
import React, { useMemo, useState } from 'react';
import { studioFetch } from '../api/studioClient';
import { isSceneCurrentlyVerified, useStudioStore } from '../state/useStudioStore';
import { SuggestedPartAdditionDTO } from './GenerativeArchitectPanel';

interface Props {
  suggestedAdditions: SuggestedPartAdditionDTO[];
}

function sumCounts(map?: Record<string, number>): number {
  if (!map) return 0;
  return Object.values(map).reduce((acc, v) => acc + Number(v || 0), 0);
}

export const InventoryLedgerPanel: React.FC<Props> = ({ suggestedAdditions }) => {
  const workflowMode = useStudioStore((s) => s.workflowMode);
  const activePresetId = useStudioStore((s) => s.activePresetId);
  const catalogLicensePolicy = useStudioStore((s) => s.catalogLicensePolicy);
  const setActiveInventorySource = useStudioStore((s) => s.setActiveInventorySource);
  const inventoryReport = useStudioStore((s) => s.inventoryReport);
  const isVerifiedForContext = useStudioStore((s) => isSceneCurrentlyVerified(s));
  const coreSkinExposureMap = useStudioStore((s) => s.coreSkinExposureMap);
  const xrayCoreCutawayEnabled = useStudioStore((s) => s.xrayCoreCutawayEnabled);
  const setXrayCoreCutawayEnabled = useStudioStore((s) => s.setXrayCoreCutawayEnabled);
  const mpdText = useStudioStore((s) => s.mpdText);
  const parsedDoc = useStudioStore((s) => s.parsedDoc);

  const [parseSummary, setParseSummary] = useState<string>('');
  const [lastExportInfo, setLastExportInfo] = useState<string>('');

  // F05 & §9: Honest Revision-Bound Inventory Status (never claim `0 Overruns` on unverified/edited scenes!)
  const bucketStats = useMemo(() => {
    const coreCount = Object.values(coreSkinExposureMap).filter((v) => v === 'OCCLUDED_CORE').length;
    const totalPlaced = parsedDoc.leaves.length;
    const isCurrentRevisionVerified = isVerifiedForContext;

    if (!inventoryReport) {
      return {
        badgeKind: 'UNCHECKED' as const,
        badgeLabel: 'Not Checked Yet',
        supplied: '—',
        exteriorSkin: Math.max(0, totalPlaced - coreCount),
        hiddenFiller: Math.min(totalPlaced, coreCount),
        reserved: 0,
        remaining: '—',
      };
    }

    const usedTotal = sumCounts(inventoryReport.used) || totalPlaced;
    const hiddenFiller = Math.min(usedTotal, coreCount);
    const exteriorSkin = Math.max(0, usedTotal - hiddenFiller);

    if (!isCurrentRevisionVerified) {
      return {
        badgeKind: 'STALE_EDITED' as const,
        badgeLabel: 'Unverified (Edited)',
        supplied: inventoryReport.mode === 'OPEN_CATALOG' ? '∞ (Open)' : sumCounts(inventoryReport.supplied),
        exteriorSkin: Math.max(0, totalPlaced - coreCount),
        hiddenFiller: Math.min(totalPlaced, coreCount),
        reserved: sumCounts(inventoryReport.reserved),
        remaining: '?',
      };
    }

    if (inventoryReport.mode === 'OPEN_CATALOG') {
      return {
        badgeKind: 'VERIFIED_OPEN' as const,
        badgeLabel: 'Open Catalog (Verified)',
        supplied: '∞ (Open)',
        exteriorSkin,
        hiddenFiller,
        reserved: 0,
        remaining: '∞',
      };
    }

    const hasOverrun = Object.values(inventoryReport.remaining || {}).some((v) => Number(v) < 0);
    return {
      badgeKind: hasOverrun ? ('OVERRUN' as const) : ('VERIFIED_ZERO_OVERRUNS' as const),
      badgeLabel: hasOverrun ? 'Inventory Overrun!' : '0 Inventory Overruns',
      supplied: sumCounts(inventoryReport.supplied),
      exteriorSkin,
      hiddenFiller,
      reserved: sumCounts(inventoryReport.reserved),
      remaining: sumCounts(inventoryReport.remaining),
    };
  }, [inventoryReport, isVerifiedForContext, coreSkinExposureMap, parsedDoc]);

  const handlePresetChange = async (presetId: string) => {
    setActiveInventorySource('PRESET_SET', presetId, null);
    try {
      const resp = await studioFetch('/api/inventory/parse', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          snapshot: {
            mode: 'FINITE_COLORED',
            format_kind: 'PRESET_SET',
            preset_id: presetId,
            allow_mold_alias_substitution: true,
          },
          catalog_license_policy: catalogLicensePolicy,
        }),
      });
      if (resp.ok) {
        const d = await resp.json();
        setParseSummary(`${d.total_pieces} usable pieces across ${d.distinct_molds} molds & ${d.distinct_colors} colors`);
      }
    } catch {}
  };

  const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const ext = file.name.toLowerCase();
    const fmt: 'LDR_MPD' | 'REBRICKABLE_CSV' | 'BRICKLINK_XML' = ext.endsWith('.xml')
      ? 'BRICKLINK_XML'
      : ext.endsWith('.csv')
      ? 'REBRICKABLE_CSV'
      : 'LDR_MPD';
    const reader = new FileReader();
    reader.onload = async () => {
      const rawText = String(reader.result || '');
      setActiveInventorySource(fmt, activePresetId, rawText);
      const resp = await studioFetch('/api/inventory/parse', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          snapshot: {
            mode: 'FINITE_COLORED',
            format_kind: fmt,
            raw_payload: rawText,
            allow_mold_alias_substitution: true,
          },
          catalog_license_policy: catalogLicensePolicy,
        }),
      });
      if (resp.ok) {
        const d = await resp.json();
        setParseSummary(`Imported ${file.name}: ${d.total_pieces} pcs (${d.distinct_molds} molds)`);
      }
    };
    reader.readAsText(file);
  };

  const triggerExportDownload = async (
    format: 'BRICKLINK_XML' | 'REBRICKABLE_CSV',
    exportKind: 'FULL_BOM' | 'MISSING_PARTS' = 'FULL_BOM'
  ) => {
    const body: Record<string, unknown> = {
      export_kind: exportKind,
      format,
    };
    if (exportKind === 'FULL_BOM') {
      body.mpd_text = mpdText;
    } else {
      body.suggested_additions = suggestedAdditions;
    }
    const resp = await studioFetch('/api/inventory/export-bom', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!resp.ok) return;
    const data = await resp.json();
    const unmapped: { color_name: string; quantity: number }[] = data.unmapped_colors ?? [];
    const unmappedNote =
      unmapped.length > 0
        ? ` BrickLink has no match for ${unmapped
            .map((c) => `${c.color_name} (${c.quantity} pcs)`)
            .join(', ')}. Choose a color for these parts after uploading.`
        : '';
    setLastExportInfo(
      `Exported ${data.filename} (${data.total_pieces} pcs across ${data.distinct_lots} lots).${unmappedNote}`
    );

    const blob = new Blob([data.content], { type: data.mime_type || 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = data.filename;
    trackMixerEvent('bom_export', {
      build_route: 'bricklink_xml',
      scene_name: String(data.filename || ''),
      action_label: String(format),
    });
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  return (
    <section className="studio-panel" data-testid="inventory-ledger-panel">
      <div className="panel-header">
        <h3>Inventory &amp; 5-Bucket Ledger</h3>
        {bucketStats.badgeKind === 'VERIFIED_ZERO_OVERRUNS' || bucketStats.badgeKind === 'VERIFIED_OPEN' ? (
          <span className="cert-overrun-badge" data-testid="badge-zero-overruns">
            {bucketStats.badgeLabel}
          </span>
        ) : (
          <span
            className={`cert-status-badge status-${bucketStats.badgeKind.toLowerCase()}`}
            data-testid="badge-inventory-unverified"
          >
            {bucketStats.badgeLabel}
          </span>
        )}
      </div>

      {workflowMode !== 'EXTENDED_2' && (
        <div className="inventory-source-controls">
          <label className="field-label">
            Finite Kit / Preset Bin
            <select
              value={activePresetId}
              onChange={(e) => handlePresetChange(e.target.value)}
              data-testid="select-inventory-preset"
            >
              <option value="10698-nested-400">Classic 10698 Medium Subset (400 pcs)</option>
              <option value="10698-1">LEGO Classic 10698 Full Box (790 pcs)</option>
              <option value="10698-nested-150">Classic 10698 Starter Subset (150 pcs)</option>
              <option value="adversarial-sparse-odd">Adversarial Zero-1×1 Odd-Parity Bin</option>
              <option value="adversarial-monochrome">Adversarial Monochrome Bin</option>
              <option value="adversarial-no-beams">Adversarial No-Beams Short Bin</option>
            </select>
          </label>

          <label className="field-label">
            Or Import Custom Parts List (.ldr / .csv / .xml)
            <input
              type="file"
              accept=".ldr,.mpd,.csv,.xml"
              onChange={handleFileUpload}
              data-testid="upload-inventory-file"
            />
          </label>
          {parseSummary && <div className="inventory-parse-note">{parseSummary}</div>}
        </div>
      )}

      {/* 5-Bucket Conserved Ledger */}
      <div className="ledger-buckets-grid" data-testid="ledger-5-buckets">
        <div className="bucket-cell">
          <span className="bucket-lbl">Supplied</span>
          <strong data-testid="bucket-supplied">{bucketStats.supplied}</strong>
        </div>
        <div className="bucket-cell">
          <span className="bucket-lbl">Exterior Skin</span>
          <strong data-testid="bucket-exterior-skin">{bucketStats.exteriorSkin}</strong>
        </div>
        <div className="bucket-cell">
          <span className="bucket-lbl">Hidden Core</span>
          <strong data-testid="bucket-hidden-core">{bucketStats.hiddenFiller}</strong>
        </div>
        <div className="bucket-cell">
          <span className="bucket-lbl">Reserved</span>
          <strong data-testid="bucket-reserved">{bucketStats.reserved}</strong>
        </div>
        <div className="bucket-cell">
          <span className="bucket-lbl">Remaining</span>
          <strong data-testid="bucket-remaining">{bucketStats.remaining}</strong>
        </div>
      </div>

      {/* Core-Filler Cutaway X-Ray Toggle */}
      <div className="xray-toggle-bar">
        <label>
          <input
            type="checkbox"
            checked={xrayCoreCutawayEnabled}
            onChange={(e) => setXrayCoreCutawayEnabled(e.target.checked)}
            data-testid="toggle-xray-cutaway"
          />
          <strong>Core-Filler Cutaway X-Ray</strong> (15% translucent exterior skin)
        </label>
      </div>

      {/* Minimum Missing Parts Coach */}
      {suggestedAdditions.length > 0 && (
        <div className="missing-parts-coach" data-testid="missing-parts-coach">
          <strong>Minimum Missing Parts Coach ({suggestedAdditions.length} lots)</strong>
          <ul>
            {suggestedAdditions.slice(0, 5).map((sa, idx) => (
              <li key={idx}>
                +{sa.suggested_quantity}× <code>{sa.part_id}</code> (Col {sa.color_id}) — {sa.reason}
              </li>
            ))}
          </ul>
          <button
            type="button"
            className="secondary-btn"
            onClick={() => triggerExportDownload('BRICKLINK_XML', 'MISSING_PARTS')}
            data-testid="btn-export-missing-xml"
          >
            Export Missing Parts Wanted XML
          </button>
        </div>
      )}

      {/* BOM Exporters */}
      <div className="bom-export-row">
        <button
          type="button"
          className="secondary-btn"
          onClick={() => triggerExportDownload('BRICKLINK_XML', 'FULL_BOM')}
          data-testid="btn-export-bricklink-xml"
        >
          Export BrickLink Wanted XML
        </button>
        <button
          type="button"
          className="secondary-btn"
          onClick={() => triggerExportDownload('REBRICKABLE_CSV', 'FULL_BOM')}
          data-testid="btn-export-rebrickable-csv"
        >
          Export Rebrickable CSV
        </button>
      </div>
      {lastExportInfo && (
        <div className="export-confirmation" data-testid="export-bom-confirmation">
          {lastExportInfo}
        </div>
      )}
    </section>
  );
};
