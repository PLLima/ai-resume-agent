import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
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

function stubPdfFetch() {
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>().mockResolvedValue(
      new Response(new Uint8Array([0x25, 0x50, 0x44, 0x46]), {
        status: 200,
        headers: { 'Content-Type': 'application/pdf' },
      }),
    ),
  );
}

describe('App Studio Workspace', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('omits profile photo & manual strategy controls in Job Application mode and supports overflow fix + publish', async () => {
    const user = userEvent.setup();
    const api = createMockApi();
    stubPdfFetch();

    const streamSpy = vi
      .spyOn(api, 'streamPipeline')
      .mockImplementation(async (_payload, onEvent) => {
        const sequence: StreamEvent[] = [
          {
            event: 'strategy',
            data: {
              strategy: 'targeted_resume',
              cultural_standard: 'anglo_saxon',
              rationale: 'Stripe follows the Anglo-Saxon standard.',
              company_summary: 'Stripe builds programmable financial infrastructure.',
              sources: ['https://en.wikipedia.org/wiki/Stripe,_Inc.'],
            },
          },
          {
            event: 'blueprint',
            data: {
              professional_id: 'prof-1',
              blueprint: '[TARGET MATCH] Embedded Linux Project',
              resolved_role: 'Embedded Linux Engineer',
              job_description_used: 'Embedded Linux JD',
              language: 'en',
              strategy: 'targeted_resume',
              document_type: 'resume',
            },
          },
          {
            event: 'compiled',
            data: {
              document_type: 'resume',
              artifact_id: 'art-overflow',
              success: true,
              pdf_path: 'output/resumes/en/doc.pdf',
              tex_path: 'output/resumes/en/doc.tex',
              sanitized_latex:
                '\\documentclass{article}\\begin{document}Page1\\newpage Page2\\end{document}',
              log_output: 'Compiled 2 pages',
              diagnostics: [],
              page_count: 2,
              page_overflow: true,
            },
          },
          { event: 'done', data: { success: true, document_types: ['resume'] } },
        ];
        for (const evt of sequence) {
          onEvent(evt);
        }
      });

    vi.spyOn(api, 'fixLatex').mockResolvedValue({
      latex_code:
        '\\documentclass{article}\\begin{document}Tight 1 page\\end{document}',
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
      pdf_url:
        'https://res.cloudinary.com/xyq78jfk/raw/upload/portfolio/resumes/en/fixed.pdf',
      uploaded_to_cloudinary: true,
      portfolio_deploy_triggered: true,
    });

    render(<App api={api} />);

    await waitFor(() => {
      expect(screen.getByText(/qwen3\.5:9b \(8192 ctx\)/i)).toBeInTheDocument();
    });

    // Simplified UI: no Profile Photo picker and no manual Strategy Tier picker in Job Application mode
    expect(screen.queryByLabelText(/Profile Photo Asset/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/Strategy Tier/i)).not.toBeInTheDocument();

    await user.type(screen.getByLabelText(/^Job Title$/i), 'Embedded Linux Engineer');
    await user.type(screen.getByLabelText(/^Company$/i), 'Stripe');
    await user.type(screen.getByLabelText(/^Country$/i), 'France');
    await user.type(
      screen.getByLabelText(/^Job Description$/i),
      'Seeking embedded Linux systems engineer.',
    );
    await user.click(screen.getByRole('button', { name: /^Generate Resume$/i }));

    expect(streamSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        document_mode: 'resume',
        strategy: 'auto',
        company: 'Stripe',
        country: 'France',
      }),
      expect.any(Function),
      expect.any(AbortSignal),
    );
    expect(streamSpy.mock.calls[0][0]).not.toHaveProperty('profile_photo');

    await waitFor(() => {
      expect(screen.getByTestId('strategy-resolution-banner')).toBeInTheDocument();
    });
    expect(screen.getByTestId('strategy-resolution-banner')).toHaveTextContent(
      /Anglo-Saxon \(No Photo\)/i,
    );
    expect(screen.getByTestId('page-count-badge')).toHaveTextContent(
      /2 pages • Overflow!/i,
    );

    await user.click(
      screen.getByRole('button', { name: /Fix with AI & Recompile/i }),
    );
    await waitFor(() => {
      expect(screen.getByTestId('page-count-badge')).toHaveTextContent(
        /1 page \/ 1 max/i,
      );
    });

    await user.click(screen.getByRole('button', { name: /Save & Publish/i }));
    await waitFor(() => {
      expect(
        screen.getByText(/Resume saved to MongoDB \(res-99\)/i),
      ).toBeInTheDocument();
    });
    expect(screen.getByText(/pllima\.com deploy triggered/i)).toBeInTheDocument();
  });

  it('generates Resume and Cover Letter simultaneously in Both mode, switches workspaces, and saves both', async () => {
    const user = userEvent.setup();
    const api = createMockApi();
    stubPdfFetch();

    const streamSpy = vi
      .spyOn(api, 'streamPipeline')
      .mockImplementation(async (_payload, onEvent) => {
        const sequence: StreamEvent[] = [
          {
            event: 'strategy',
            data: {
              strategy: 'targeted_resume',
              cultural_standard: 'continental',
              rationale: 'French industrial group uses Continental standard.',
              company_summary: 'Thales is a French multinational defense and aerospace company.',
              sources: ['https://en.wikipedia.org/wiki/Thales_Group'],
            },
          },
          {
            event: 'blueprint',
            data: {
              professional_id: 'prof-1',
              blueprint: '[TARGET MATCH] Real-Time Embedded RTOS',
              resolved_role: 'Embedded Engineer',
              job_description_used: 'Thales JD',
              language: 'fr',
              strategy: 'targeted_resume',
              document_type: 'resume',
            },
          },
          {
            event: 'compiled',
            data: {
              document_type: 'resume',
              artifact_id: 'art-resume',
              success: true,
              pdf_path: 'output/resumes/fr/thales.pdf',
              tex_path: 'output/resumes/fr/thales.tex',
              sanitized_latex:
                '\\documentclass{article}\\begin{document}Resume Content\\end{document}',
              log_output: 'OK',
              diagnostics: [],
              page_count: 1,
              page_overflow: false,
            },
          },
          {
            event: 'blueprint',
            data: {
              professional_id: 'prof-1',
              blueprint: 'Cover letter narrative aligned with Thales RTOS role',
              resolved_role: 'Embedded Engineer',
              job_description_used: 'Thales JD',
              language: 'fr',
              strategy: 'targeted_resume',
              document_type: 'cover_letter',
            },
          },
          {
            event: 'compiled',
            data: {
              document_type: 'cover_letter',
              artifact_id: 'art-cl',
              success: true,
              pdf_path: 'output/cover-letters/fr/thales.pdf',
              tex_path: 'output/cover-letters/fr/thales.tex',
              sanitized_latex:
                '\\documentclass{article}\\begin{document}Cover Letter Content\\end{document}',
              log_output: 'OK',
              diagnostics: [],
              page_count: 1,
              page_overflow: false,
            },
          },
          {
            event: 'done',
            data: {
              success: true,
              document_types: ['resume', 'cover_letter'],
            },
          },
        ];
        for (const evt of sequence) {
          onEvent(evt);
        }
      });

    const saveSpy = vi
      .spyOn(api, 'saveDocument')
      .mockResolvedValueOnce({
        record_id: 'res-thales',
        pdf_url: 'https://res.cloudinary.com/xyq78jfk/raw/upload/resume.pdf',
        uploaded_to_cloudinary: true,
        portfolio_deploy_triggered: false,
      })
      .mockResolvedValueOnce({
        record_id: 'cl-thales',
        pdf_url: 'https://res.cloudinary.com/xyq78jfk/raw/upload/cl.pdf',
        uploaded_to_cloudinary: true,
        portfolio_deploy_triggered: false,
      });

    render(<App api={api} />);

    await user.click(screen.getByRole('button', { name: /^Both$/i }));
    await user.click(screen.getByRole('button', { name: /^FR$/i }));
    await user.type(screen.getByLabelText(/^Company$/i), 'Thales');
    await user.type(screen.getByLabelText(/^Country$/i), 'France');
    await user.click(
      screen.getByRole('button', { name: /Generate Resume \+ Cover Letter/i }),
    );

    expect(streamSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        document_mode: 'both',
        strategy: 'auto',
        language: 'fr',
        company: 'Thales',
      }),
      expect.any(Function),
      expect.any(AbortSignal),
    );

    await waitFor(() => {
      expect(screen.getByTestId('strategy-resolution-banner')).toHaveTextContent(
        /Continental \(Photo \+ Interests\)/i,
      );
    });

    // Dual-document tabs and Save Both button appear
    const resumeTab = screen.getByRole('tab', { name: /^Resume/i });
    const clTab = screen.getByRole('tab', { name: /^Cover Letter/i });
    expect(resumeTab).toBeInTheDocument();
    expect(clTab).toBeInTheDocument();
    expect(screen.getByText(/Cover Letter LaTeX Source/i)).toBeInTheDocument();

    await user.click(resumeTab);
    expect(screen.getByText(/Resume LaTeX Source/i)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /^Save Both$/i }));
    await waitFor(() => {
      expect(saveSpy).toHaveBeenCalledTimes(2);
    });
    expect(saveSpy).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({ document_type: 'resume', artifact_id: 'art-resume' }),
      expect.any(AbortSignal),
    );
    expect(saveSpy).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({ document_type: 'cover_letter', artifact_id: 'art-cl' }),
      expect.any(AbortSignal),
    );
    expect(
      screen.getByText(/Resume saved to MongoDB \(res-thales\)/i),
    ).toBeInTheDocument();
  });

  it('switches to Baseline / CV mode for portfolio and archival tiers without photo controls', async () => {
    const user = userEvent.setup();
    const api = createMockApi();

    render(<App api={api} />);

    await user.click(screen.getByRole('button', { name: /Baseline \/ CV/i }));
    expect(screen.getByLabelText(/Baseline Tier/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/Profile Photo Asset/i)).not.toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: /Generate Baseline Resume/i }),
    ).toBeInTheDocument();
  });
});
