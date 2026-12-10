import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { App } from './App';
import { StudioApiClient } from './api/client';
import type { HealthResponse, StreamEvent } from './api/types';

vi.mock('pdfjs-dist', () => ({
  GlobalWorkerOptions: { workerSrc: '' },
  getDocument: vi.fn(() => ({
    destroy: vi.fn(async () => undefined),
    promise: Promise.resolve({
      numPages: 1,
      getPage: vi.fn(async () => ({
        getViewport: () => ({ width: 595, height: 842 }),
        render: () => ({ promise: Promise.resolve() }),
      })),
    }),
  })),
}));

function createMockApi(): StudioApiClient {
  const api = new StudioApiClient('http://127.0.0.1:8000');
  const health: HealthResponse = {
    status: 'ok',
    reasoner_model: 'qwen3.5:9b',
    coder_model: 'qwen3.5:9b',
    reasoner_think: true,
    coder_think: false,
    ollama_num_ctx: 8192,
    pdflatex_available: true,
    cloudinary_configured: true,
    github_deploy_configured: true,
  };
  vi.spyOn(api, 'fetchHealth').mockResolvedValue(health);
  return api;
}

describe('App Studio Workspace', () => {
  it('streams full pipeline, surfaces overflow + AI fix loop, and publishes to Cloudinary/GitHub', async () => {
    const user = userEvent.setup();
    const api = createMockApi();

    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(
        new Response(new Uint8Array([0x25, 0x50, 0x44, 0x46]), {
          status: 200,
          headers: { 'Content-Type': 'application/pdf' },
        }),
      ),
    );

    vi.spyOn(api, 'streamPipeline').mockImplementation(async (_payload, onEvent) => {
      const sequence: StreamEvent[] = [
        { event: 'status', data: { stage: 'reasoner', message: 'Running Reasoner...' } },
        {
          event: 'blueprint',
          data: {
            professional_id: 'prof-1',
            blueprint: '[TARGET MATCH] Embedded Linux Project',
            resolved_role: 'embedded-engineer',
            job_description_used: 'Embedded Linux JD',
            language: 'en',
            strategy: 'targeted_resume',
            document_type: 'resume',
          },
        },
        {
          event: 'compiled',
          data: {
            artifact_id: 'art-overflow',
            success: true,
            pdf_path: 'output/resumes/en/doc.pdf',
            tex_path: 'output/resumes/en/doc.tex',
            sanitized_latex: '\\documentclass{article}\\begin{document}Page1\\newpage Page2\\end{document}',
            log_output: 'Compiled 2 pages',
            diagnostics: [],
            page_count: 2,
            page_overflow: true,
          },
        },
        { event: 'done', data: { success: true } },
      ];
      for (const evt of sequence) {
        onEvent(evt);
      }
    });

    vi.spyOn(api, 'fixLatex').mockResolvedValue({
      latex_code: '\\documentclass{article}\\begin{document}Tight 1 page\\end{document}',
      compile_result: {
        artifact_id: 'art-fixed',
        success: true,
        pdf_path: 'output/resumes/en/fixed.pdf',
        tex_path: 'output/resumes/en/fixed.tex',
        sanitized_latex:
          '\\documentclass{article}\\begin{document}Tight 1 page\\end{document}',
        log_output: 'Compiled 1 page',
        diagnostics: [],
        page_count: 1,
        page_overflow: false,
      },
    });

    vi.spyOn(api, 'saveDocument').mockResolvedValue({
      record_id: 'res-99',
      pdf_url: 'https://res.cloudinary.com/xyq78jfk/raw/upload/portfolio/resumes/en/fixed.pdf',
      uploaded_to_cloudinary: true,
      portfolio_deploy_triggered: true,
    });

    render(<App api={api} />);

    await waitFor(() => {
      expect(screen.getByText(/qwen3\.5:9b \(8192 ctx\)/i)).toBeInTheDocument();
    });

    await user.type(
      screen.getByLabelText(/^Job Description$/i),
      'Seeking embedded Linux systems engineer.',
    );
    await user.click(screen.getByRole('button', { name: /Generate Full Document/i }));

    await waitFor(() => {
      expect(screen.getByTestId('latex-codemirror')).toBeInTheDocument();
    });
    expect(screen.getByTestId('page-count-badge')).toHaveTextContent(
      /2 pages • Overflow!/i,
    );

    // Pre-filled overflow feedback enables Fix with AI right away
    await user.click(screen.getByRole('button', { name: /Fix with AI & Recompile/i }));
    await waitFor(() => {
      expect(screen.getByTestId('page-count-badge')).toHaveTextContent(/1 page \/ 1 max/i);
    });

    await user.click(screen.getByRole('button', { name: /Save & Publish/i }));
    await waitFor(() => {
      expect(screen.getByText(/Saved to MongoDB \(res-99\)/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/pllima\.com deploy triggered/i)).toBeInTheDocument();

    vi.unstubAllGlobals();
  });
});
