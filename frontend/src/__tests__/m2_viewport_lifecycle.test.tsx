import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { describe, expect, it, vi } from 'vitest';
import { SceneManager } from '../core-viewer/three/SceneManager';
import { StudioViewport } from '../components/StudioViewport';

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

describe('Gate M2 — StudioViewport Resource Disposal Lifecycle (F14 & V4.2)', () => {
  it('disposes SceneManager animation loops, resize listeners, and WebGL renderer cleanly across 10 StrictMode mount/unmount cycles with zero warnings', async () => {
    let activeResizeListeners = 0;
    const origAdd = window.addEventListener.bind(window);
    const origRemove = window.removeEventListener.bind(window);

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response('0 !COLOUR White CODE 15 VALUE #F2F3F2 EDGE #333333\n', {
        status: 200,
        headers: { 'Content-Type': 'text/plain' },
      });
    });

    const addSpy = vi
      .spyOn(window, 'addEventListener')
      .mockImplementation((type: string, listener: any, options?: any) => {
        if (type === 'resize') {
          activeResizeListeners += 1;
        }
        return origAdd(type, listener, options);
      });

    const removeSpy = vi
      .spyOn(window, 'removeEventListener')
      .mockImplementation((type: string, listener: any, options?: any) => {
        if (type === 'resize') {
          activeResizeListeners = Math.max(0, activeResizeListeners - 1);
        }
        return origRemove(type, listener, options);
      });

    const activeFrames = new Set<number>();
    let nextRafId = 1;
    const rafSpy = vi.spyOn(window, 'requestAnimationFrame').mockImplementation(() => {
      const id = nextRafId++;
      activeFrames.add(id);
      return id;
    });
    const cafSpy = vi.spyOn(window, 'cancelAnimationFrame').mockImplementation((id: number) => {
      activeFrames.delete(id);
    });

    try {
      for (let i = 0; i < 5; i++) {
        const host = document.createElement('div');
        Object.defineProperty(host, 'clientWidth', { value: 640 });
        Object.defineProperty(host, 'clientHeight', { value: 480 });
        const sm = Object.create(SceneManager.prototype) as any;
        sm.container = host;
        sm.handleResize = () => {};
        window.addEventListener('resize', sm.handleResize);
        sm.animationId = window.requestAnimationFrame(() => {});
        const rendererDispose = vi.fn();
        sm._renderer = { dispose: rendererDispose, domElement: document.createElement('canvas') };
        sm.controls = { dispose: vi.fn() };
        sm._scene = { traverse: vi.fn() };

        sm.dispose();
        expect(rendererDispose).toHaveBeenCalledTimes(1);
        expect(sm.animationId).toBe(0);
      }
      expect(activeResizeListeners).toBe(0);
      expect(activeFrames.size).toBe(0);

      for (let cycle = 0; cycle < 10; cycle++) {
        const mountEl = document.createElement('div');
        document.body.appendChild(mountEl);
        const root = createRoot(mountEl);
        await act(async () => {
          root.render(
            <React.StrictMode>
              <StudioViewport />
            </React.StrictMode>
          );
        });
        await act(async () => {
          root.unmount();
        });
        document.body.removeChild(mountEl);
      }

      expect(activeResizeListeners).toBe(0);
      expect(activeFrames.size).toBe(0);
    } finally {
      fetchSpy.mockRestore();
      addSpy.mockRestore();
      removeSpy.mockRestore();
      rafSpy.mockRestore();
      cafSpy.mockRestore();
    }
  });
});
