import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { App } from './App';
import { StudioApiClient } from './api/client';
import type { HealthResponse, StreamEvent } from './api/types';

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

describe('App Studio Shell', () => {
  it('displays backend health pills and streams full pipeline into LaTeX workspace', async () => {
    const user = userEvent.setup();
    const api = createMockApi();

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
            artifact_id: 'art-1',
            success: true,
            pdf_path: 'output/resumes/en/doc.pdf',
            tex_path: 'output/resumes/en/doc.tex',
            sanitized_latex: '\\documentclass{article}\\begin{document}CV\\end{document}',
            log_output: '',
            diagnostics: [],
            page_count: 1,
            page_overflow: false,
          },
        },
        { event: 'done', data: { success: true } },
      ];
      for (const evt of sequence) {
        onEvent(evt);
      }
    });

    vi.spyOn(api, 'saveDocument').mockResolvedValue({
      record_id: 'res-99',
      pdf_url: 'https://res.cloudinary.com/xyq78jfk/raw/upload/portfolio/resumes/en/doc.pdf',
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
      expect(screen.getByLabelText(/LaTeX source editor/i)).toHaveValue(
        '\\documentclass{article}\\begin{document}CV\\end{document}',
      );
    });
    expect(screen.getByText(/1 page/i)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Save & Publish/i }));
    await waitFor(() => {
      expect(screen.getByText(/Saved to MongoDB \(res-99\)/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/pllima\.com deploy triggered/i)).toBeInTheDocument();
  });
});
