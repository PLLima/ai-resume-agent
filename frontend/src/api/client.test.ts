import { describe, expect, it, vi } from 'vitest';
import { ApiError, StudioApiClient, extractSseFrames } from './client';
import type { StreamEvent } from './types';

describe('extractSseFrames', () => {
  it('parses complete multi-event SSE chunks and keeps trailing partial frames', () => {
    const chunk1 =
      'event: status\ndata: {"stage":"reasoner","message":"Starting..."}\n\n' +
      'event: latex\ndata: {"latex_code":"\\\\documentclass{art';

    const first = extractSseFrames(chunk1);
    expect(first.events).toEqual([
      { event: 'status', data: { stage: 'reasoner', message: 'Starting...' } },
    ]);
    expect(first.remainder).toContain('event: latex');

    const chunk2 = `${first.remainder}icle}"}\n\n`;
    const second = extractSseFrames(chunk2);
    expect(second.events).toEqual([
      { event: 'latex', data: { latex_code: '\\documentclass{article}' } },
    ]);
    expect(second.remainder).toBe('');
  });
});

describe('StudioApiClient', () => {
  it('builds safe artifact PDF URLs and handles non-OK JSON errors', async () => {
    const client = new StudioApiClient('http://127.0.0.1:8000/');
    expect(client.getArtifactPdfUrl('abc123')).toBe(
      'http://127.0.0.1:8000/api/artifacts/abc123/pdf',
    );

    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Profile missing' }), {
        status: 404,
        headers: { 'Content-Type': 'application/json' },
      }),
    );
    vi.stubGlobal('fetch', fetchMock);

    await expect(
      client.generateBlueprint({
        document_type: 'resume',
        language: 'en',
        strategy: 'targeted_resume',
        company: 'acme',
        country: 'france',
        job_description: 'Embedded role',
      }),
    ).rejects.toMatchObject({
      name: ApiError.name,
      status: 404,
      message: 'Profile missing',
    });

    vi.unstubAllGlobals();
  });

  it('streams SSE events incrementally through streamPipeline', async () => {
    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          encoder.encode(
            'event: status\ndata: {"stage":"reasoner","message":"Running"}\n\n',
          ),
        );
        controller.enqueue(
          encoder.encode('event: done\ndata: {"success":true}\n\n'),
        );
        controller.close();
      },
    });

    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(
        new Response(stream, {
          status: 200,
          headers: { 'Content-Type': 'text/event-stream' },
        }),
      ),
    );

    const client = new StudioApiClient('http://127.0.0.1:8000');
    const received: StreamEvent[] = [];
    await client.streamPipeline(
      {
        document_type: 'resume',
        language: 'fr',
        strategy: 'generalist_online_resume',
        company: 'none',
        country: 'france',
        job_description: 'Generalist engineer',
      },
      (evt) => received.push(evt),
    );

    expect(received).toEqual([
      { event: 'status', data: { stage: 'reasoner', message: 'Running' } },
      { event: 'done', data: { success: true } },
    ]);

    vi.unstubAllGlobals();
  });
});
