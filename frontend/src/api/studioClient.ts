/**
 * Centralized Studio Browser Transport & Session Auth Client (`studioClient.ts`).
 *
 * Implements Milestone V3.2 (`N09` & `§6.4`) + Public Vercel Demo Runtime Detection:
 *   - Routes HTTP `fetch`, `EventSource`, and `WebSocket` through a single module with
 *     same-origin `HttpOnly; SameSite=Strict` session cookie credentials.
 *   - Automatically flips store auth state to unauthenticated (`401`) when `--auth-token`
 *     is enabled so `StudioApp` displays the unlock prompt cleanly without leaking tokens into URLs.
 *   - Detects `public_demo: true` from `/api/auth/status` so generative jobs stream over a single
 *     long-lived SSE HTTP response (`POST /api/architect/jobs/stream`) on serverless containers.
 */

import { useStudioStore } from '../state/useStudioStore';

export interface AuthStatusPayload {
  auth_required: boolean;
  authenticated: boolean;
  public_demo?: boolean;
}

let publicDemoRuntime = false;

export function isPublicDemoRuntime(): boolean {
  return publicDemoRuntime;
}

export function setPublicDemoRuntimeForTests(enabled: boolean): void {
  publicDemoRuntime = enabled;
}

export async function studioFetch(input: string, init: RequestInit = {}): Promise<Response> {
  const mergedInit: RequestInit = {
    credentials: 'same-origin',
    ...init,
  };
  const resp = await fetch(input, mergedInit);
  if (resp.status === 401 && !input.startsWith('/api/auth/')) {
    useStudioStore.getState().setAuthStatus(true, false);
  }
  return resp;
}

export async function fetchStudioAuthStatus(): Promise<AuthStatusPayload> {
  try {
    const resp = await fetch('/api/auth/status', { credentials: 'same-origin' });
    if (!resp.ok) {
      useStudioStore.getState().setAuthStatus(false, true);
      return { auth_required: false, authenticated: true, public_demo: publicDemoRuntime };
    }
    const data = (await resp.json()) as Partial<AuthStatusPayload>;
    const required = Boolean(data.auth_required);
    const authed = required ? Boolean(data.authenticated) : true;
    publicDemoRuntime = Boolean(data.public_demo);
    useStudioStore.getState().setAuthStatus(required, authed);
    return { auth_required: required, authenticated: authed, public_demo: publicDemoRuntime };
  } catch {
    useStudioStore.getState().setAuthStatus(false, true);
    return { auth_required: false, authenticated: true, public_demo: publicDemoRuntime };
  }
}

export async function loginStudioSession(token: string): Promise<{ ok: boolean; error?: string }> {
  try {
    const resp = await fetch('/api/auth/session', {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token: token.trim() }),
    });
    if (!resp.ok) {
      const body = await resp.json().catch(() => ({}));
      useStudioStore.getState().setAuthStatus(true, false);
      return { ok: false, error: body.detail || 'Invalid Studio authentication token.' };
    }
    useStudioStore.getState().setAuthStatus(true, true);
    return { ok: true };
  } catch (err) {
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
}

export function openStudioEventSource(path: string): EventSource | null {
  if (typeof EventSource === 'undefined') return null;
  return new EventSource(path, { withCredentials: true });
}

export function openStudioWebSocket(path: string): WebSocket | null {
  if (typeof WebSocket === 'undefined' || typeof window === 'undefined') return null;
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const url = `${proto}//${window.location.host}${path}`;
  return new WebSocket(url);
}
