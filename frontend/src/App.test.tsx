import { fireEvent, render, screen, waitFor } from '@testing-library/react';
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

function createMockApi(overrides?: Partial<HealthResponse>): StudioApiClient {
  const api = new StudioApiClient('http://127.0.0.1:8000');
  const health: HealthResponse = {
    status: 'ok',
    probed: true,
    active_provider: 'gemini',
    gemini_configured: true,
    gemini_model: 'gemini-4-hydrogen',
    ollama_model: 'qwen3.5:4b',
    ollama_num_threads: 4,
    tesseract_available: true,
    reasoner_model: 'gemini-4-hydrogen',
    coder_model: 'gemini-4-hydrogen',
    reasoner_think: true,
    coder_think: false,
    ollama_num_ctx: 4096,
    pdflatex_available: true,
    cloudinary_configured: true,
    github_deploy_configured: true,
    components: [
      { id: 'mongodb', name: 'MongoDB', status: 'ok', detail: 'Connected.', required: true },
      { id: 'gemini', name: 'Gemini API', status: 'ok', detail: 'Verified.', required: false },
      { id: 'ollama', name: 'Local Ollama', status: 'ok', detail: 'Running.', required: false },
      { id: 'pdflatex', name: 'pdflatex', status: 'ok', detail: 'Found.', required: true },
      { id: 'tesseract', name: 'Tesseract OCR', status: 'ok', detail: 'Found.', required: false },
      { id: 'cloudinary', name: 'Cloudinary', status: 'ok', detail: 'Connected.', required: false },
      { id: 'github_deploy', name: 'pllima.com Auto-Deploy', status: 'ok', detail: 'Verified.', required: false },
    ],
    ...overrides,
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

  it('blocks Generate and Stage 1 buttons until required fields are filled, then streams and fixes overflow', async () => {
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
              resolved_language: 'en',
              company_type: 'multinational',
              origin_country: 'US',
              rationale: 'Stripe follows the Anglo-Saxon standard.',
              company_summary: 'Stripe builds programmable financial infrastructure.',
              engineering_focus: 'Low-latency global payment APIs.',
              sources: ['https://en.wikipedia.org/wiki/Stripe,_Inc.'],
              corpus_precedent: 'Cross-checked with 1 past doc(s) for Stripe.',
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
      expect(
        screen.getByText(/Career Document Studio • Cloud Mode/i),
      ).toBeInTheDocument();
    });
    expect(screen.getByTestId('studio-brand-icon')).toBeInTheDocument();
    // Empty Reasoner blueprint card stays hidden until actual output exists
    expect(screen.getByTestId('blueprint-empty-state')).toBeInTheDocument();
    expect(
      screen.queryByText(/Stage 1 Tagged Blueprint/i),
    ).not.toBeInTheDocument();
    // Header stays quiet when all probed components are healthy
    expect(screen.queryByTestId('system-diagnostics-trigger')).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /Recheck backend diagnostics/i }),
    ).not.toBeInTheDocument();

    const generateBtn = screen.getByRole('button', { name: /^Generate Resume$/i });
    const stage1Btn = screen.getByRole('button', {
      name: /Stage 1 Only: Draft Blueprint/i,
    });
    expect(generateBtn).toBeDisabled();
    expect(stage1Btn).toBeDisabled();
    expect(screen.getByTestId('missing-fields-hint')).toHaveTextContent(
      /Job Title, Company, Country, Job Description & Context/i,
    );

    await user.type(screen.getByLabelText(/Job Title/i), 'Embedded Linux Engineer');
    await user.type(screen.getByLabelText(/Company/i), 'Stripe');
    await user.type(screen.getByLabelText(/Country/i), 'France');
    expect(generateBtn).toBeDisabled();

    await user.type(
      screen.getByLabelText(/Job Description & Context/i),
      'Seeking embedded Linux systems engineer.',
    );
    expect(generateBtn).toBeEnabled();
    expect(stage1Btn).toBeEnabled();

    await user.click(generateBtn);

    expect(streamSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        document_mode: 'resume',
        language: 'auto',
        strategy: 'auto',
        company: 'Stripe',
        country: 'France',
      }),
      expect.any(Function),
      expect.any(AbortSignal),
    );

    await waitFor(() => {
      expect(screen.getByTestId('strategy-resolution-banner')).toBeInTheDocument();
    });
    const banner = screen.getByTestId('strategy-resolution-banner');
    expect(banner).toHaveTextContent(/Anglo-Saxon \(No Photo\)/i);
    expect(banner).toHaveTextContent(/Multinational • US/i);
    expect(banner).toHaveTextContent(/Low-latency global payment APIs/i);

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
  });

  it('allows Networking Handout without optional notes, requires JD when Cover Letter is also selected, and saves both', async () => {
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
              strategy: 'networking_resume',
              cultural_standard: 'continental',
              resolved_language: 'fr',
              company_type: 'multinational',
              origin_country: 'France',
              rationale: 'French industrial group uses Continental standard.',
              company_summary: 'Thales is a French multinational defense and aerospace company.',
              engineering_focus: '',
              sources: ['https://en.wikipedia.org/wiki/Thales_Group'],
              corpus_precedent: '',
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
              strategy: 'networking_resume',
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
              strategy: 'networking_resume',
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

    await user.click(
      screen.getByRole('button', { name: /Networking Handout \(In-Person\)/i }),
    );
    await user.type(screen.getByLabelText(/Job Title/i), 'Embedded Engineer');
    await user.type(screen.getByLabelText(/Company/i), 'Thales');
    await user.type(screen.getByLabelText(/Country/i), 'France');

    // Networking-only handout is enabled with optional focus notes left empty
    expect(
      screen.getByRole('button', { name: /^Generate Networking Handout$/i }),
    ).toBeEnabled();

    // Adding Cover Letter requires Job Description & Context
    await user.click(screen.getByRole('button', { name: /^Cover Letter$/i }));
    const bothBtn = screen.getByRole('button', {
      name: /Generate Networking Handout \+ Cover Letter/i,
    });
    expect(bothBtn).toBeDisabled();

    await user.type(
      screen.getByLabelText(/Job Description & Context/i),
      'Stage ingénieur systèmes embarqués temps réel.',
    );
    expect(bothBtn).toBeEnabled();
    await user.click(bothBtn);

    expect(streamSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        document_mode: 'both',
        language: 'auto',
        strategy: 'networking_resume',
        company: 'Thales',
      }),
      expect.any(Function),
      expect.any(AbortSignal),
    );

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /^Save Both$/i })).toBeEnabled();
    });
    await user.click(screen.getByRole('button', { name: /^Save Both$/i }));
    await waitFor(() => {
      expect(saveSpy).toHaveBeenCalledTimes(2);
    });
  });

  it('defaults Baseline CVs to all 3 languages (EN, FR, PT-BR), streams all 3 into tabs, and deploys once on Save All', async () => {
    const user = userEvent.setup();
    const api = createMockApi();
    stubPdfFetch();

    const streamSpy = vi
      .spyOn(api, 'streamPipeline')
      .mockImplementation(async (_payload, onEvent) => {
        const langs = ['en', 'fr', 'pt-br'] as const;
        for (const lang of langs) {
          onEvent({
            event: 'blueprint',
            data: {
              professional_id: 'prof-1',
              blueprint: `Blueprint ${lang}`,
              resolved_role: 'generalist-software-engineer',
              job_description_used: '',
              language: lang,
              strategy: 'generalist_online_resume',
              document_type: 'resume',
              strategy_resolution: {
                strategy: 'generalist_online_resume',
                cultural_standard: lang === 'en' ? 'anglo_saxon' : 'continental',
                resolved_language: lang,
                company_type: 'unknown',
                origin_country: '',
                rationale:
                  lang === 'en'
                    ? 'Generalist Online Resume defaults to Anglo-Saxon Standard for English.'
                    : 'Generalist Online Resume defaults to Continental Standard for French/Portuguese.',
                company_summary: '',
                engineering_focus: '',
                sources: [],
                corpus_precedent: '',
              },
            },
          });
          onEvent({
            event: 'compiled',
            data: {
              document_type: 'resume',
              language: lang,
              artifact_id: `art-${lang}`,
              success: true,
              pdf_path: `output/resumes/${lang}/gen.pdf`,
              tex_path: `output/resumes/${lang}/gen.tex`,
              sanitized_latex: `\\documentclass{article}\\begin{document}CV ${lang}\\end{document}`,
              log_output: 'OK',
              diagnostics: [],
              page_count: 1,
              page_overflow: false,
            },
          });
        }
        onEvent({
          event: 'done',
          data: {
            success: true,
            document_types: ['resume'],
            languages: ['en', 'fr', 'pt-br'],
          },
        });
      });

    const saveSpy = vi.spyOn(api, 'saveDocument').mockResolvedValue({
      record_id: 'gen-1',
      pdf_url: 'https://res.cloudinary.com/xyq78jfk/raw/upload/gen.pdf',
      uploaded_to_cloudinary: true,
      portfolio_deploy_triggered: true,
    });

    render(<App api={api} />);

    await user.click(screen.getByRole('button', { name: /Baseline CVs/i }));
    const select = screen.getByLabelText(/Baseline Document/i) as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => o.value)).toEqual([
      'generalist_online_resume',
      'master_cv',
    ]);
    expect(screen.queryByLabelText(/Job Title/i)).not.toBeInTheDocument();

    const enBtn = screen.getByRole('button', { name: /^EN$/i });
    const frBtn = screen.getByRole('button', { name: /^FR$/i });
    const ptBtn = screen.getByRole('button', { name: /^PT-BR$/i });
    expect(enBtn).toHaveAttribute('aria-pressed', 'true');
    expect(frBtn).toHaveAttribute('aria-pressed', 'true');
    expect(ptBtn).toHaveAttribute('aria-pressed', 'true');

    const generateAllBtn = screen.getByRole('button', {
      name: /Generate Generalist Resumes \(EN, FR, PT-BR\)/i,
    });
    expect(generateAllBtn).toBeEnabled();
    await user.click(generateAllBtn);

    expect(streamSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        strategy: 'generalist_online_resume',
        languages: ['en', 'fr', 'pt-br'],
      }),
      expect.any(Function),
      expect.any(AbortSignal),
    );

    await waitFor(() => {
      expect(screen.getByRole('tab', { name: /^EN/i })).toBeInTheDocument();
      expect(screen.getByRole('tab', { name: /^FR/i })).toBeInTheDocument();
      expect(screen.getByRole('tab', { name: /^PT-BR/i })).toBeInTheDocument();
    });

    // After batch completes, EN is selected first with its own Anglo-Saxon standard
    // while the batch process strip summarizes all 3 completed languages.
    expect(screen.getByTestId('batch-process-summary')).toHaveTextContent(
      /Batch \(3\/3\):.*EN.*Anglo-Saxon.*FR.*Continental.*PT-BR.*Continental/i,
    );
    expect(screen.getByTestId('strategy-resolution-banner')).toHaveTextContent(
      /Viewing EN:.*Anglo-Saxon \(No Photo\)/i,
    );
    await user.click(screen.getByRole('tab', { name: /^PT-BR/i }));
    expect(screen.getByTestId('strategy-resolution-banner')).toHaveTextContent(
      /Viewing PT-BR:.*Continental \(Photo \+ Interests\)/i,
    );

    await user.click(screen.getByRole('button', { name: /^Save All \(3\)$/i }));
    await waitFor(() => {
      expect(saveSpy).toHaveBeenCalledTimes(3);
    });
    expect(saveSpy).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({
        language: 'en',
        artifact_id: 'art-en',
        trigger_portfolio_deploy: false,
      }),
      expect.any(AbortSignal),
    );
    expect(saveSpy).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({
        language: 'fr',
        artifact_id: 'art-fr',
        trigger_portfolio_deploy: false,
      }),
      expect.any(AbortSignal),
    );
    expect(saveSpy).toHaveBeenNthCalledWith(
      3,
      expect.objectContaining({
        language: 'pt-br',
        artifact_id: 'art-pt-br',
        trigger_portfolio_deploy: true,
      }),
      expect.any(AbortSignal),
    );
  });

  it('supports drag-and-drop image import and file-explorer Ctrl+V path paste for general context', async () => {
    const api = createMockApi();
    const extractSpy = vi
      .spyOn(api, 'extractJdFromImages')
      .mockResolvedValueOnce({
        job_description: 'Build autonomous robotics software in C++ and ROS.',
        role: 'Robotics Software Intern',
        company: 'Exotec',
        country: 'France',
        content_type: 'job_posting',
      })
      .mockResolvedValueOnce({
        job_description: 'Skypod robots operate across 100+ warehouses worldwide.',
        role: '',
        company: 'Exotec',
        country: 'France',
        content_type: 'company_info',
      });

    render(<App api={api} />);

    // 1. Drag-and-drop PNG file onto the sidebar
    const sidebar = screen.getByLabelText(/Job Description & Context/i).closest('aside')!;
    const pngFile = new File(
      [new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])],
      'job-print.png',
      { type: 'image/png' },
    );
    fireEvent.drop(sidebar, {
      dataTransfer: {
        files: [pngFile],
        getData: () => '',
      },
    });

    await waitFor(() => {
      expect(extractSpy).toHaveBeenCalledTimes(1);
    });
    expect(screen.getByLabelText(/Job Title/i)).toHaveValue('Robotics Software Intern');
    expect(screen.getByLabelText(/Company/i)).toHaveValue('Exotec');

    // 2. Paste file path copied from Linux File Explorer (Ctrl+C -> Ctrl+V)
    const textarea = screen.getByLabelText(/Job Description & Context/i);
    fireEvent.paste(textarea, {
      clipboardData: {
        files: [],
        items: [],
        getData: (type: string) =>
          type === 'text/plain' ? '/home/pllima0909/Pictures/exotec_about.png' : '',
      },
    });

    await waitFor(() => {
      expect(extractSpy).toHaveBeenCalledTimes(2);
    });
    expect(extractSpy).toHaveBeenNthCalledWith(2, {
      local_paths: ['/home/pllima0909/Pictures/exotec_about.png'],
      provider: 'gemini',
    });
    expect(textarea).toHaveValue(
      'Build autonomous robotics software in C++ and ROS.\n\n[Company Info]\nSkypod robots operate across 100+ warehouses worldwide.',
    );
  });

  it('applies semantic cursor classes across interactive, locked, disabled, and zoom controls', async () => {
    const user = userEvent.setup();
    const api = createMockApi();

    render(<App api={api} />);

    // Sole active output button locks cursor-default while toggleable Cover Letter uses cursor-pointer
    const resumeBtn = screen.getByRole('button', { name: /^Resume$/i });
    const coverLetterBtn = screen.getByRole('button', { name: /^Cover Letter$/i });
    expect(resumeBtn).toHaveClass('cursor-default');
    expect(coverLetterBtn).toHaveClass('cursor-pointer');

    await user.click(coverLetterBtn);
    expect(resumeBtn).toHaveClass('cursor-pointer');
    expect(coverLetterBtn).toHaveClass('cursor-pointer');

    // Workspace tab switches to LaTeX & Preview where zoom buttons carry zoom-in / zoom-out cursors
    await user.click(screen.getByRole('button', { name: /2\. LaTeX & Preview/i }));
    expect(screen.getByRole('button', { name: /Zoom in PDF/i })).toHaveClass(
      'cursor-zoom-in',
      'disabled:cursor-not-allowed',
    );
    expect(screen.getByRole('button', { name: /Zoom out PDF/i })).toHaveClass(
      'cursor-zoom-out',
      'disabled:cursor-not-allowed',
    );

    // Field titles are copyable text and clicking them does not focus the input below
    const countryTitle = screen.getByText(/^Country$/i);
    const countryInput = screen.getByLabelText(/Country/i);
    expect(countryTitle).toHaveClass('cursor-text', 'select-text');
    await user.click(countryTitle);
    expect(countryInput).not.toHaveFocus();

    // Compact tiled-window pane switcher toggles cleanly between Configure and Workspace
    const configPaneTab = screen.getByRole('tab', { name: /^Configure$/i });
    const workspacePaneTab = screen.getByRole('tab', { name: /^Workspace$/i });
    expect(configPaneTab).toHaveAttribute('aria-selected', 'true');
    expect(workspacePaneTab).toHaveAttribute('aria-selected', 'false');
    await user.click(workspacePaneTab);
    expect(workspacePaneTab).toHaveAttribute('aria-selected', 'true');
  });

  it('switches between Cloud and Local execution modes and disables Cloud when unconfigured', async () => {
    const user = userEvent.setup();
    const api = createMockApi();
    const streamSpy = vi
      .spyOn(api, 'streamPipeline')
      .mockResolvedValue(undefined);

    const { unmount } = render(<App api={api} />);

    await waitFor(() => {
      expect(
        screen.getByText(/Career Document Studio • Cloud Mode/i),
      ).toBeInTheDocument();
    });

    const cloudBtn = screen.getByRole('button', { name: /^Cloud$/i });
    const localBtn = screen.getByRole('button', { name: /^Local$/i });
    expect(cloudBtn).toHaveAttribute('aria-pressed', 'true');
    expect(localBtn).toHaveAttribute('aria-pressed', 'false');

    // Switch to Local and confirm generic subtitle + request payload update
    await user.click(localBtn);
    expect(localBtn).toHaveAttribute('aria-pressed', 'true');
    expect(
      screen.getByText(/Career Document Studio • Local Mode/i),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Baseline CVs/i }));
    await user.click(
      screen.getByRole('button', {
        name: /Generate Generalist Resumes \(EN, FR, PT-BR\)/i,
      }),
    );
    expect(streamSpy).toHaveBeenCalledWith(
      expect.objectContaining({ provider: 'ollama' }),
      expect.any(Function),
      expect.any(AbortSignal),
    );
    unmount();

    // When GEMINI_API_KEY is absent, Cloud toggle is disabled and app falls back to Local
    const localOnlyApi = createMockApi({
      active_provider: 'ollama',
      gemini_configured: false,
      reasoner_model: 'qwen3.5:4b',
      coder_model: 'qwen3.5:4b',
    });
    render(<App api={localOnlyApi} />);
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /^Cloud$/i })).toBeDisabled();
    });
    expect(screen.getByRole('button', { name: /^Local$/i })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
  });

  it('surfaces diagnostic panel only when a backend component fails and locks workspace tabs while running', async () => {
    const user = userEvent.setup();
    const api = createMockApi({
      components: [
        {
          id: 'mongodb',
          name: 'MongoDB',
          status: 'error',
          detail: 'MongoDB ping failed (ServerSelectionTimeoutError).',
          required: true,
        },
        { id: 'gemini', name: 'Gemini API', status: 'ok', detail: 'Verified.', required: false },
        { id: 'pdflatex', name: 'pdflatex', status: 'ok', detail: 'Found.', required: true },
      ],
    });

    let resolveStream!: () => void;
    vi.spyOn(api, 'streamPipeline').mockImplementation(
      (_payload, onEvent) =>
        new Promise<void>((resolve) => {
          onEvent({
            event: 'status',
            data: {
              stage: 'reasoner',
              document_type: 'resume',
              language: 'en',
              message: 'Running Reasoner for Resume (EN)...',
            },
          });
          resolveStream = resolve;
        }),
    );

    render(<App api={api} />);

    // Diagnostic trigger appears because MongoDB failed live probe
    const diagBtn = await screen.findByTestId('system-diagnostics-trigger');
    expect(diagBtn).toHaveTextContent(/1 issue: MongoDB/i);
    await user.click(diagBtn);
    const popover = screen.getByTestId('system-diagnostics-popover');
    expect(popover).toHaveTextContent(/ServerSelectionTimeoutError/i);

    // Start a multi-language run and verify workspace tabs are hidden while in-flight
    await user.click(screen.getByRole('button', { name: /Baseline CVs/i }));
    await user.click(
      screen.getByRole('button', {
        name: /Generate Generalist Resumes \(EN, FR, PT-BR\)/i,
      }),
    );

    expect(screen.getByTestId('workspace-processing-bar')).toBeInTheDocument();
    // While running without blueprint output, show focused processing state and hide empty viewer chrome
    expect(screen.getByTestId('blueprint-processing-state')).toBeInTheDocument();
    expect(
      screen.queryByText(/Stage 1 Tagged Blueprint/i),
    ).not.toBeInTheDocument();
    // Blocked sidebar controls share consistent disabled opacity visual styling
    expect(screen.getByRole('button', { name: /^EN$/i })).toHaveClass(
      'disabled:opacity-45',
      'disabled:cursor-not-allowed',
    );
    expect(screen.getByLabelText(/Baseline Document/i)).toHaveClass(
      'disabled:opacity-45',
      'disabled:cursor-not-allowed',
    );
    expect(screen.queryByRole('tab', { name: /^FR/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /^PT-BR/i })).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /2\. LaTeX & Preview/i }),
    ).not.toBeInTheDocument();

    // Abort unlocks the UI without exposing incomplete FR/PT-BR tabs
    await user.click(screen.getByRole('button', { name: /^Abort$/i }));
    resolveStream();
    await waitFor(() => {
      expect(screen.queryByTestId('workspace-processing-bar')).not.toBeInTheDocument();
    });
    expect(screen.queryByRole('tab', { name: /^FR/i })).not.toBeInTheDocument();
  });

  it('renders Stage 1 Markdown blueprints with hoverable rationale tooltips and Edit Raw toggle', async () => {
    const user = userEvent.setup();
    const api = createMockApi();
    vi.spyOn(api, 'generateBlueprint').mockResolvedValue({
      professional_id: 'prof-1',
      blueprint: [
        '### 1. Education',
        '',
        '1. **Master of Engineering** — **[TARGET MATCH]** [Why?](#why "Ongoing Grande Ecole degree matches role scope.")',
        '   - **Location:** `France`',
      ].join('\n'),
      resolved_role: 'generalist-software-engineer',
      job_description_used: '',
      language: 'en',
      strategy: 'generalist_online_resume',
      document_type: 'resume',
    });

    render(<App api={api} />);
    await user.click(screen.getByRole('button', { name: /Baseline CVs/i }));
    // Deselect FR and PT-BR so only EN drafts
    await user.click(screen.getByRole('button', { name: /^FR$/i }));
    await user.click(screen.getByRole('button', { name: /^PT-BR$/i }));
    await user.click(
      screen.getByRole('button', { name: /Stage 1 Only: Draft Blueprint/i }),
    );

    const preview = await screen.findByTestId('blueprint-markdown-preview');
    expect(preview).toHaveTextContent(/Master of Engineering/i);
    expect(preview).toHaveTextContent(/TARGET MATCH/i);

    const whyBtn = screen.getByRole('button', { name: /Model rationale:/i });
    await user.hover(whyBtn);
    expect(screen.getByTestId('blueprint-rationale-tooltip')).toHaveTextContent(
      /Ongoing Grande Ecole degree matches role scope/i,
    );

    // Switch to Edit Raw to confirm raw Markdown remains editable
    await user.click(screen.getByRole('button', { name: /Edit Raw/i }));
    const rawEditor = screen.getByLabelText(
      /Reasoner blueprint editor/i,
    ) as HTMLTextAreaElement;
    expect(rawEditor.value).toContain('### 1. Education');
  });

  it('displays cover-letter-specific blueprint heading, subtitle, and register banner without resume photo/tag copy', async () => {
    const user = userEvent.setup();
    const api = createMockApi();
    vi.spyOn(api, 'generateBlueprint').mockResolvedValue({
      professional_id: 'prof-1',
      blueprint: [
        '### Paragraph 1 — Opening Hook',
        '',
        '- Position double-degree background for Risk & Treasury Quantitative Research [Why?](#why "Connects CentraleSupelec math rigor directly to JPMorganChase risk modeling.")',
      ].join('\n'),
      resolved_role: 'Quantitative Research Analyst',
      job_description_used: '',
      language: 'en',
      strategy: 'targeted_resume',
      document_type: 'cover_letter',
      strategy_resolution: {
        strategy: 'targeted_resume',
        cultural_standard: 'anglo_saxon',
        resolved_language: 'en',
        company_type: 'quant_ib',
        origin_country: 'US',
        rationale: 'JPMorganChase uses Anglo-Saxon business register.',
        company_summary: 'JPMorganChase is a global investment bank.',
        engineering_focus: 'Athena Python risk and derivatives platform.',
        sources: [],
        corpus_precedent: '',
      },
    });

    render(<App api={api} />);
    await user.click(screen.getByRole('button', { name: /^Cover Letter$/i }));
    await user.click(screen.getByRole('button', { name: /^Resume$/i }));
    await user.type(screen.getByLabelText(/Job Title/i), 'Quantitative Research Analyst');
    await user.type(screen.getByLabelText(/Company/i), 'JPMorganChase');
    await user.type(screen.getByLabelText(/Country/i), 'France');
    await user.type(
      screen.getByLabelText(/Job Description & Context/i),
      'Quantitative risk modeling in Python and C++.',
    );

    await user.click(
      screen.getByRole('button', { name: /Stage 1 Only: Draft Blueprint/i }),
    );

    await screen.findByText(/^Stage 1 Cover Letter Blueprint$/i);
    expect(
      screen.getByText(/planned narrative angle, employer hooks, and verified proof points/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/\[TARGET MATCH\]/i)).not.toBeInTheDocument();

    const banner = screen.getByTestId('strategy-resolution-banner');
    expect(banner).toHaveTextContent(/Cover Letter/i);
    expect(banner).toHaveTextContent(/Anglo-Saxon Register \(Signature\)/i);
    expect(banner).not.toHaveTextContent(/Anglo-Saxon \(No Photo\)/i);
    expect(banner).not.toHaveTextContent(/Targeted ATS/i);
  });

  it('clears running batch spinners and updates status text when a stream emits an error', async () => {
    const user = userEvent.setup();
    const api = createMockApi();

    vi.spyOn(api, 'streamPipeline').mockImplementation(
      async (_payload, onEvent) => {
        onEvent({
          event: 'strategy',
          data: {
            strategy: 'targeted_resume',
            cultural_standard: 'anglo_saxon',
            resolved_language: 'en',
            company_type: 'quant_ib',
            origin_country: 'US',
            rationale: 'Anglo-Saxon standard.',
            company_summary: 'Investment bank.',
            engineering_focus: '',
            sources: [],
            corpus_precedent: '',
          },
        });
        onEvent({
          event: 'status',
          data: {
            stage: 'reasoner',
            document_type: 'resume',
            language: 'en',
            message: 'Running Reasoner for Resume (EN)...',
          },
        });
        onEvent({
          event: 'error',
          data: {
            message: "ResponseError: model 'qwen3.5:4b' not found (status code: 404)",
          },
        });
      },
    );

    render(<App api={api} />);

    await user.click(screen.getByRole('button', { name: /^Cover Letter$/i }));
    await user.type(screen.getByLabelText(/Job Title/i), 'Quant Analyst');
    await user.type(screen.getByLabelText(/Company/i), 'JPMorganChase');
    await user.type(screen.getByLabelText(/Country/i), 'France');
    await user.type(
      screen.getByLabelText(/Job Description & Context/i),
      'Quantitative research internship.',
    );

    await user.click(
      screen.getByRole('button', { name: /Generate Resume \+ Cover Letter/i }),
    );

    await screen.findByText(/model 'qwen3\.5:4b' not found/i);

    // Status text must not remain frozen on the in-flight stage message
    expect(
      screen.queryByText(/Running Reasoner for Resume \(EN\)\.\.\./i),
    ).not.toBeInTheDocument();
    expect(screen.getByText(/^Pipeline failed\.$/i)).toBeInTheDocument();

    // Batch summary shows 0/2 ready with no stuck spinning loader
    const batchSummary = screen.getByTestId('batch-process-summary');
    expect(batchSummary).toHaveTextContent(/Batch \(0\/2\):/i);
    expect(batchSummary.querySelector('.animate-spin')).toBeNull();
  });

  it('converts all drafted Stage 1 blueprints to LaTeX in one batch via Generate Both / Generate All LaTeX', async () => {
    const user = userEvent.setup();
    const api = createMockApi();
    stubPdfFetch();

    vi.spyOn(api, 'generateBlueprint')
      .mockResolvedValueOnce({
        professional_id: 'prof-1',
        blueprint: '### Resume Blueprint\n- **Python** & **C++**',
        resolved_role: 'Quant Analyst',
        job_description_used: '',
        language: 'en',
        strategy: 'targeted_resume',
        document_type: 'resume',
      })
      .mockResolvedValueOnce({
        professional_id: 'prof-1',
        blueprint: '### Cover Letter Blueprint\n- Opening hook',
        resolved_role: 'Quant Analyst',
        job_description_used: '',
        language: 'en',
        strategy: 'targeted_resume',
        document_type: 'cover_letter',
      });

    const streamLatexSpy = vi
      .spyOn(api, 'streamGenerateLatex')
      .mockImplementation(async (payload, onEvent) => {
        const isCl = payload.document_type === 'cover_letter';
        onEvent({
          event: 'latex',
          data: {
            document_type: payload.document_type,
            language: payload.language,
            latex_code: isCl
              ? '\\documentclass{article}\\begin{document}CL\\end{document}'
              : '\\documentclass{article}\\begin{document}CV\\end{document}',
          },
        });
        onEvent({
          event: 'compiled',
          data: {
            document_type: payload.document_type,
            language: payload.language,
            artifact_id: isCl ? 'art-cl-batch' : 'art-res-batch',
            success: true,
            pdf_path: isCl ? 'output/cl.pdf' : 'output/res.pdf',
            tex_path: isCl ? 'output/cl.tex' : 'output/res.tex',
            sanitized_latex: isCl
              ? '\\documentclass{article}\\begin{document}CL\\end{document}'
              : '\\documentclass{article}\\begin{document}CV\\end{document}',
            log_output: 'OK',
            diagnostics: [],
            page_count: 1,
            page_overflow: false,
          },
        });
        onEvent({
          event: 'done',
          data: { success: true, document_types: [payload.document_type] },
        });
      });

    render(<App api={api} />);

    await user.click(screen.getByRole('button', { name: /^Cover Letter$/i }));
    await user.type(screen.getByLabelText(/Job Title/i), 'Quant Analyst');
    await user.type(screen.getByLabelText(/Company/i), 'JPMorganChase');
    await user.type(screen.getByLabelText(/Country/i), 'France');
    await user.type(
      screen.getByLabelText(/Job Description & Context/i),
      'Quantitative risk modeling.',
    );

    await user.click(
      screen.getByRole('button', { name: /Stage 1 Only: Draft Blueprints/i }),
    );

    const generateBothBtn = await screen.findByRole('button', {
      name: /Generate Both LaTeX/i,
    });
    expect(
      screen.getByRole('button', { name: /Generate LaTeX \(Resume\)/i }),
    ).toBeInTheDocument();

    await user.click(generateBothBtn);

    await waitFor(() => {
      expect(streamLatexSpy).toHaveBeenCalledTimes(2);
    });
    expect(streamLatexSpy).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({ document_type: 'resume' }),
      expect.any(Function),
      expect.any(AbortSignal),
    );
    expect(streamLatexSpy).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({ document_type: 'cover_letter' }),
      expect.any(Function),
      expect.any(AbortSignal),
    );

    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: /^Save Both$/i }),
      ).toBeEnabled();
    });
    expect(
      screen.getByText(/Compiled Resume, Cover Letter PDFs from blueprints\./i),
    ).toBeInTheDocument();
  });
});
