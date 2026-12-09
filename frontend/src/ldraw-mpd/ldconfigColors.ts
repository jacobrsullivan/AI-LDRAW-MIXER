/**
 * Official LDraw `LDConfig.ldr` Color & Translucency Engine (`ldconfigColors.ts`).
 *
 * Pre-seeded with all 322 official `LDConfig.ldr` colors (including modern `CIEDE2000` palette codes
 * `28` Dark Tan, `70` Reddish Brown, `71` Light Bluish Gray, `72` Dark Bluish Gray, `85` Dark Purple,
 * `191` Bright Light Orange, `320` Dark Red, and translucent `ALPHA` colors) and dynamically updatable
 * from `0 !COLOUR` lines in `/api/parts/ldconfig`.
 */

import seedData from './ldconfigSeed.json';
import { studioFetch } from '../api/studioClient';

export interface LDrawColorEntry {
  code: number;
  name: string;
  value: string; // '#RRGGBB'
  edge: string;  // '#RRGGBB'
  alpha: number; // 0..255
}

const COLOR_REGISTRY: Map<number, LDrawColorEntry> = new Map();

function initSeedRegistry(): void {
  const raw = seedData as Record<string, LDrawColorEntry>;
  for (const entry of Object.values(raw)) {
    COLOR_REGISTRY.set(entry.code, {
      code: entry.code,
      name: entry.name,
      value: entry.value.startsWith('#') ? entry.value.toUpperCase() : `#${entry.value.toUpperCase()}`,
      edge: entry.edge.startsWith('#') ? entry.edge.toUpperCase() : `#${entry.edge.toUpperCase()}`,
      alpha: typeof entry.alpha === 'number' ? entry.alpha : 255,
    });
  }
  if (!COLOR_REGISTRY.has(16)) {
    COLOR_REGISTRY.set(16, { code: 16, name: 'Main_Colour', value: '#F2F3F2', edge: '#333333', alpha: 255 });
  }
  if (!COLOR_REGISTRY.has(24)) {
    COLOR_REGISTRY.set(24, { code: 24, name: 'Edge_Colour', value: '#333333', edge: '#111111', alpha: 255 });
  }
}

initSeedRegistry();

/**
 * Parse official LDraw `0 !COLOUR` lines from `LDConfig.ldr` text and merge into the active registry.
 */
export function parseLDConfigText(ldconfigText: string): number {
  let count = 0;
  const lines = ldconfigText.split(/\r?\n/);
  const re =
    /^\s*0\s+!COLOUR\s+(\S+)\s+CODE\s+(\d+)\s+VALUE\s+#([0-9A-Fa-f]{6})\s+EDGE\s+#([0-9A-Fa-f]{6})(?:.*?ALPHA\s+(\d+))?/i;

  for (const line of lines) {
    const m = line.match(re);
    if (!m) continue;
    const name = m[1];
    const code = parseInt(m[2], 10);
    const value = `#${m[3].toUpperCase()}`;
    const edge = `#${m[4].toUpperCase()}`;
    const alpha = m[5] !== undefined ? parseInt(m[5], 10) : 255;
    COLOR_REGISTRY.set(code, { code, name, value, edge, alpha });
    count += 1;
  }
  return count;
}

export async function loadLDConfigFromServer(endpoint = '/api/parts/ldconfig'): Promise<number> {
  try {
    const resp = await studioFetch(endpoint);
    if (!resp.ok) return 0;
    const text = await resp.text();
    return parseLDConfigText(text);
  } catch {
    return 0;
  }
}

export function getColorEntry(code: number): LDrawColorEntry {
  return (
    COLOR_REGISTRY.get(code) ?? {
      code,
      name: `Color_${code}`,
      value: '#9BA19D',
      edge: '#333333',
      alpha: 255,
    }
  );
}

export function getColorHexNumber(code: number): number {
  const entry = getColorEntry(code);
  return parseInt(entry.value.slice(1), 16);
}

export function getEdgeHexNumber(code: number): number {
  const entry = getColorEntry(code);
  return parseInt(entry.edge.slice(1), 16);
}

export function isColorTranslucent(code: number): boolean {
  const entry = getColorEntry(code);
  return entry.alpha < 255;
}

export function getColorOpacity(code: number): number {
  const entry = getColorEntry(code);
  return Math.max(0.05, Math.min(1.0, entry.alpha / 255.0));
}

export function getAllLDConfigColors(): LDrawColorEntry[] {
  return Array.from(COLOR_REGISTRY.values()).sort((a, b) => a.code - b.code);
}
