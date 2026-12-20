/**
 * Public-host-only GA4 (`G-K4FJV9YXPR`) + Vercel Web Analytics telemetry helper.
 * On `127.0.0.1` / `localhost` / offline CLI Studio launches, `window.mixerTrack` is a strict no-op.
 */

export interface MixerTelemetryParams {
  scene_name?: string;
  build_route?: string;
  action_label?: string;
  piece_count?: string;
}

declare global {
  interface Window {
    mixerTrack?: (eventName: string, payload?: Record<string, string>) => void;
  }
}

export function trackMixerEvent(eventName: string, params: MixerTelemetryParams = {}): void {
  try {
    if (typeof window !== 'undefined' && typeof window.mixerTrack === 'function') {
      const clean: Record<string, string> = {};
      for (const [k, v] of Object.entries(params)) {
        if (v !== undefined && v !== null) {
          clean[k] = String(v);
        }
      }
      window.mixerTrack(eventName, clean);
    }
  } catch {
    // Ignore telemetry errors
  }
}
