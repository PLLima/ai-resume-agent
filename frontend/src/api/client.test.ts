import { describe, expect, it, vi } from 'vitest';
import { ApiError, StudioApiClient, extractSseFrames } from './client';
import type { StreamEvent } from './types';

describe('extractSseFrames', () => {
  it('parses complete multi-event SSE chunks and keeps trailing partial frames', () => {
    const chunk1 =
      'event: status\ndata: {"stage":"reasoner","document_type":"resume","message":"Starting..."}\n\n' +
      'event: latex\ndata: {"document_type":"resume","latex_code":"\\\\documentclass{art';

    const first = extractSseFrames(chunk1);
    expect(first.events).toEqual([
      {
        event: 'status',
        data: {
          stage: 'reasoner',
          document_type: 'resume',
          message: 'Starting...',
        },
      },
    ]);
    expect(first.remainder).toContain('event: latex');

    const chunk2 = `${first.remainder}icle}"}\n\n`;
    const second = extractSseFrames(chunk2);
    expect(second.events).toEqual([
      {
        event: 'latex',
        data: {
          document_type: 'resume',
          latex_code: '\\documentclass{article}',
        },
      },
    ]);
    expect(second.remainder).toBe('');
  });

  it('ignores SSE comment keepalive frames cleanly', () => {
    const parsed = extractSseFrames(
      ': keepalive\n\nevent: status\ndata: {"stage":"coder","message":"Generating..."}\n\n: keepalive\n\n',
    );
    expect(parsed.events).toEqual([
      {
        event: 'status',
        data: { stage: 'coder', message: 'Generating...' },
      },
    ]);
    expect(parsed.remainder).toBe('');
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
        document_mode: 'resume',
        language: 'en',
        strategy: 'auto',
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

  it('calls POST /api/strategy/resolve and parses strategy resolution response', async () => {
    const mockResolution = {
      strategy: 'targeted_resume',
      cultural_standard: 'anglo_saxon',
      resolved_language: 'en',
      company_type: 'multinational',
      origin_country: 'US',
      rationale: 'Stripe follows the Anglo-Saxon standard.',
      company_summary: 'Stripe is an Irish-American financial services firm.',
      engineering_focus: 'Distributed payment APIs.',
      sources: ['https://en.wikipedia.org/wiki/Stripe,_Inc.'],
      corpus_precedent: '',
    };

    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(
        new Response(JSON.stringify(mockResolution), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    );

    const client = new StudioApiClient('http://127.0.0.1:8000');
    const result = await client.resolveStrategy({
      company: 'Stripe',
      role: 'Backend Engineer',
      country: 'France',
      language: 'en',
    });

    expect(result).toEqual(mockResolution);
    vi.unstubAllGlobals();
  });

  it('calls POST /api/jd/extract-image and parses screenshot extraction response', async () => {
    const extracted = {
      job_description: 'Embedded C++ engineer in Paris.',
      role: 'Embedded C++ Engineer',
      company: 'Mistral AI',
      country: 'France',
    };

    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(
        new Response(JSON.stringify(extracted), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    );

    const client = new StudioApiClient('http://127.0.0.1:8000');
    const result = await client.extractJdFromImages({
      images: ['data:image/png;base64,iVBORw0KGgo='],
    });

    expect(result).toEqual(extracted);
    vi.unstubAllGlobals();
  });

  it('formats FastAPI 422 validation arrays into readable text instead of raw JSON', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(
        new Response(
          JSON.stringify({
            detail: [
              {
                type: 'literal_error',
                loc: ['body', 'strategy'],
                msg: 'Input should be targeted_resume',
              },
            ],
          }),
          { status: 422, headers: { 'Content-Type': 'application/json' } },
        ),
      ),
    );

    const client = new StudioApiClient('http://127.0.0.1:8000');
    await expect(
      client.generateBlueprint({
        document_type: 'resume',
        language: 'auto',
        strategy: 'auto',
        company: 'Acme',
        country: 'France',
        job_description: 'Test',
      }),
    ).rejects.toThrow(/body\.strategy: Input should be targeted_resume/);

    vi.unstubAllGlobals();
  });

  it('streams SSE strategy and dual-document events incrementally through streamPipeline', async () => {
    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          encoder.encode(
            'event: strategy\ndata: {"strategy":"targeted_resume","cultural_standard":"continental","resolved_language":"fr","company_type":"multinational","origin_country":"France","rationale":"French firm.","company_summary":"Thales Group.","engineering_focus":"","sources":[],"corpus_precedent":""}\n\n',
          ),
        );
        controller.enqueue(
          encoder.encode(
            'event: done\ndata: {"success":true,"document_types":["resume","cover_letter"]}\n\n',
          ),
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
        document_mode: 'both',
        language: 'fr',
        strategy: 'auto',
        company: 'Thales',
        country: 'France',
        job_description: 'Embedded systems role',
      },
      (evt) => received.push(evt),
    );

    expect(received).toEqual([
      {
        event: 'strategy',
        data: {
          strategy: 'targeted_resume',
          cultural_standard: 'continental',
          resolved_language: 'fr',
          company_type: 'multinational',
          origin_country: 'France',
          rationale: 'French firm.',
          company_summary: 'Thales Group.',
          engineering_focus: '',
          sources: [],
          corpus_precedent: '',
        },
      },
      {
        event: 'done',
        data: { success: true, document_types: ['resume', 'cover_letter'] },
      },
    ]);

    vi.unstubAllGlobals();
  });

  it('streams Stage 2 LaTeX generation via streamGenerateLatex and enriches opaque Load failed errors', async () => {
    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode(': keepalive\n\n'));
        controller.enqueue(
          encoder.encode(
            'event: latex\ndata: {"document_type":"resume","language":"fr","latex_code":"\\\\documentclass{article}"}\n\n',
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
    await client.streamGenerateLatex(
      {
        blueprint: '[TARGET MATCH] Data Science',
        document_type: 'resume',
        language: 'fr',
        strategy: 'targeted_resume',
        role: 'Stage - Data Scientist H/F',
        company: 'BNP Paribas',
        country: 'France',
        cultural_standard: 'continental',
        compile_pdf: true,
      },
      (evt) => received.push(evt),
    );

    expect(received).toEqual([
      {
        event: 'latex',
        data: {
          document_type: 'resume',
          language: 'fr',
          latex_code: '\\documentclass{article}',
        },
      },
      {
        event: 'done',
        data: { success: true },
      },
    ]);

    // Opaque WebKitGTK 'Load failed' TypeError gets enriched with endpoint and hint
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockRejectedValue(new TypeError('Load failed')),
    );
    await expect(
      client.generateLatex({
        blueprint: 'Test',
        document_type: 'resume',
        language: 'fr',
        strategy: 'targeted_resume',
        role: 'Role',
        company: 'BNP Paribas',
        country: 'France',
        compile_pdf: true,
      }),
    ).rejects.toThrow(/POST \/api\/pipeline\/latex.*Load failed/i);

    vi.unstubAllGlobals();
  });

  it('falls back from 404 /api/pipeline/latex/stream to POST /api/pipeline/latex', async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: 'Not Found' }), {
          status: 404,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            latex_code: '\\documentclass{article}\\begin{document}OK\\end{document}',
            compile_result: {
              artifact_id: 'art-fallback',
              success: true,
              pdf_path: 'output/cover-letters/en/cl.pdf',
              tex_path: 'output/cover-letters/en/cl.tex',
              sanitized_latex:
                '\\documentclass{article}\\begin{document}OK\\end{document}',
              log_output: 'OK',
              diagnostics: [],
              page_count: 1,
              page_overflow: false,
            },
          }),
          {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          },
        ),
      );
    vi.stubGlobal('fetch', fetchMock);

    const client = new StudioApiClient('http://127.0.0.1:8000');
    const received: StreamEvent[] = [];
    await client.streamGenerateLatex(
      {
        blueprint: 'Cover Letter Blueprint',
        document_type: 'cover_letter',
        language: 'en',
        strategy: 'targeted_resume',
        role: 'Quant Analyst',
        company: 'JPMorganChase',
        country: 'France',
        compile_pdf: true,
      },
      (evt) => received.push(evt),
    );

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(received.map((e) => e.event)).toEqual(['latex', 'compiled', 'done']);
    vi.unstubAllGlobals();
  });
});
