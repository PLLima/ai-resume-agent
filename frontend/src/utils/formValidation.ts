import type { LanguageCode } from '../api/types';

export type WorkflowMode = 'application' | 'baseline';
export type BaselineStrategyType = 'generalist_online_resume' | 'master_cv';

export const ALL_BASELINE_LANGUAGES: readonly LanguageCode[] = [
  'en',
  'fr',
  'pt-br',
];

export interface StudioFormState {
  workflowMode: WorkflowMode;
  includeResume: boolean;
  includeCoverLetter: boolean;
  networkingHandout: boolean;
  baselineStrategy: BaselineStrategyType;
  baselineLanguages: LanguageCode[];
  role: string;
  company: string;
  country: string;
  jobDescription: string;
}

export function isContextOptional(form: StudioFormState): boolean {
  return (
    form.workflowMode === 'application' &&
    form.includeResume &&
    form.networkingHandout &&
    !form.includeCoverLetter
  );
}

/**
 * Return the list of required fields missing before generation or Stage 1
 * blueprint drafting can start. Baseline CVs require at least one language;
 * Networking-only handouts treat Event/Focus Notes as optional.
 */
export function getMissingRequiredFields(form: StudioFormState): string[] {
  if (form.workflowMode === 'baseline') {
    return form.baselineLanguages.length === 0 ? ['Target Languages'] : [];
  }

  const missing: string[] = [];
  if (!form.role.trim()) {
    missing.push('Job Title');
  }
  if (!form.company.trim()) {
    missing.push('Company');
  }
  if (!form.country.trim()) {
    missing.push('Country');
  }
  if (!isContextOptional(form) && !form.jobDescription.trim()) {
    missing.push('Job Description & Context');
  }
  return missing;
}
