/**
 * Shared API helpers for plan/enjeux E2E tests.
 *
 * These helpers extract the JWT access token from the page's localStorage
 * and include it in API calls to the Django backend.
 *
 * IMPORTANT: The page must have navigated to a page on the Angular app
 * before calling any of these functions, so that localStorage is populated
 * with auth tokens (set during login via the auth fixture's storageState).
 */
import { expect, type Page } from '@playwright/test';

// Override via E2E_API_BASE (e.g. `http://web:8000/api`) for runs that
// reach the backend through Docker service names instead of localhost.
const API_BASE = process.env['E2E_API_BASE'] || 'http://localhost:8000/api';

/**
 * Extract the JWT access token from the page's localStorage.
 * The Angular app stores tokens as JSON under the key 'auth_tokens'.
 */
async function getAuthToken(page: Page): Promise<string> {
  // Ensure the page is on the app origin so localStorage is accessible.
  // If we're still on about:blank, navigate to a static asset to set the origin
  // without triggering Angular (which might clear tokens via auth guards).
  const currentUrl = page.url();
  if (currentUrl === 'about:blank' || !currentUrl.startsWith('http://localhost')) {
    await page.goto('/favicon.ico', { waitUntil: 'commit' });
  }

  // Wait for localStorage to be accessible (storageState is loaded for this origin)
  const tokensStr = await page.evaluate(() => localStorage.getItem('auth_tokens'));
  if (!tokensStr) {
    // #871 — storageState peut mettre un instant à s'appliquer : on attend
    // les jetons plutôt qu'une durée fixe.
    await expect.poll(() => page.evaluate(() => localStorage.getItem('auth_tokens')), { timeout: 5000 })
      .not.toBeNull().catch(() => undefined);
    const retry = await page.evaluate(() => localStorage.getItem('auth_tokens'));
    if (!retry) throw new Error('No auth tokens in localStorage — make sure auth setup has run');
    const tokens = JSON.parse(retry);
    return tokens.access;
  }
  const tokens = JSON.parse(tokensStr);
  return tokens.access;
}

// ── Generic API helpers ─────────────────────────────────────────

/**
 * Perform an authenticated GET request.
 * @param page - Playwright Page (must have localStorage with auth tokens)
 * @param path - API path WITHOUT '/api/' prefix (e.g. 'plans/plans/')
 * @param params - Optional query parameters
 */
export async function apiGet(
  page: Page,
  path: string,
  params?: Record<string, string>,
): Promise<{ ok: boolean; status: number; data: any }> {
  const token = await getAuthToken(page);
  const url = new URL(`${API_BASE}/${path}`);
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      url.searchParams.set(key, value);
    }
  }
  const response = await page.request.get(url.toString(), {
    headers: { Authorization: `Bearer ${token}` },
  });
  const status = response.status();
  let data: any;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  return { ok: response.ok(), status, data };
}

/**
 * Perform an authenticated POST request.
 * @param page - Playwright Page
 * @param path - API path WITHOUT '/api/' prefix
 * @param body - Request body
 */
export async function apiPost(
  page: Page,
  path: string,
  body?: Record<string, unknown>,
): Promise<{ ok: boolean; status: number; data: any }> {
  const token = await getAuthToken(page);
  const response = await page.request.post(`${API_BASE}/${path}`, {
    headers: { Authorization: `Bearer ${token}` },
    data: body,
  });
  const status = response.status();
  let data: any;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  return { ok: response.ok(), status, data };
}

/**
 * Perform an authenticated PATCH request.
 * @param page - Playwright Page
 * @param path - API path WITHOUT '/api/' prefix
 * @param body - Request body
 */
export async function apiPatch(
  page: Page,
  path: string,
  body?: Record<string, unknown>,
): Promise<{ ok: boolean; status: number; data: any }> {
  const token = await getAuthToken(page);
  const response = await page.request.patch(`${API_BASE}/${path}`, {
    headers: { Authorization: `Bearer ${token}` },
    data: body,
  });
  const status = response.status();
  let data: any;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  return { ok: response.ok(), status, data };
}

/**
 * Perform an authenticated DELETE request.
 * @param page - Playwright Page
 * @param path - API path WITHOUT '/api/' prefix
 */
export async function apiDelete(
  page: Page,
  path: string,
): Promise<{ ok: boolean; status: number; data: any }> {
  const token = await getAuthToken(page);
  const response = await page.request.delete(`${API_BASE}/${path}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  const status = response.status();
  let data: any;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  return { ok: response.ok(), status, data };
}

/**
 * Authenticated GET of a binary resource (e.g. an Excel export).
 * @param path - API path WITHOUT '/api/' prefix
 */
export async function apiGetBuffer(
  page: Page,
  path: string,
): Promise<{ ok: boolean; status: number; body: Buffer }> {
  const token = await getAuthToken(page);
  const response = await page.request.get(`${API_BASE}/${path}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  return { ok: response.ok(), status: response.status(), body: await response.body() };
}

/**
 * Authenticated multipart POST of a file (field « file »).
 * @param path - API path WITHOUT '/api/' prefix
 */
export async function apiPostFile(
  page: Page,
  path: string,
  fileName: string,
  buffer: Buffer,
  mimeType = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
): Promise<{ ok: boolean; status: number; data: any }> {
  const token = await getAuthToken(page);
  const response = await page.request.post(`${API_BASE}/${path}`, {
    headers: { Authorization: `Bearer ${token}` },
    multipart: { file: { name: fileName, mimeType, buffer } },
  });
  let data: any;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  return { ok: response.ok(), status: response.status(), data };
}

// ── Domain-specific helpers ─────────────────────────────────────

/**
 * Find a plan by name fragment. Selection priority (draft FIRST):
 * 1. Draft plan whose name contains the fragment (best for CRUD tests)
 * 2. Draft plan related to the fragment (matches via search but not name)
 * 3. Non-archive plan whose name contains the fragment
 * 4. Valide plan with referents
 * 5. Valide plan (from search results — may match via sites/description)
 * 6. First search result
 *
 * Drafts are preferred because most tests calling `findPlan('Camargue')` go on
 * to do CRUD on the plan, which requires it to be in `draft` state (verrou
 * #248). Tests needing a specific statut should use `findValidatedPlan()` etc.
 */
export async function findPlan(page: Page, nameFragment: string) {
  const { data } = await apiGet(page, 'plans/plans/', { search: nameFragment, page_size: '50' });
  const results: any[] = data.results || data;
  if (!Array.isArray(results) || results.length === 0) {
    throw new Error(`Plan "${nameFragment}" not found`);
  }
  const nameMatch = (p: any) => p.nom?.toLowerCase().includes(nameFragment.toLowerCase());
  const isDraft = (p: any) => p.statut === 'draft';
  const notArchive = (p: any) => p.statut !== 'archive';
  const hasReferents = (p: any) => (p.referents?.length > 0) || (p.nb_referents > 0);
  const hasContent = (p: any) => (p.enjeux_count ?? 0) > 0;
  let best = results.find((p: any) => isDraft(p) && nameMatch(p) && hasContent(p))
    || results.find((p: any) => isDraft(p) && nameMatch(p))
    || results.find((p: any) => isDraft(p) && hasContent(p))
    || results.find((p: any) => isDraft(p))
    || results.find((p: any) => notArchive(p) && nameMatch(p) && hasContent(p))
    || results.find((p: any) => notArchive(p) && nameMatch(p))
    || results.find((p: any) => p.statut === 'valide' && hasReferents(p))
    || results.find((p: any) => p.statut === 'valide')
    || results.find((p: any) => nameMatch(p))
    || results[0];
  // Fallback: if the best match has no content, look broader for ANY draft with content
  // (handles seed drift where the name-matched draft is an empty evaluation).
  if (best && !hasContent(best)) {
    const { data: allDrafts } = await apiGet(page, 'plans/plans/', { statut: 'draft', page_size: '50' });
    const draftResults: any[] = allDrafts.results || allDrafts;
    const fallback = draftResults.find(hasContent);
    if (fallback) best = fallback;
  }
  return { id_pg: best.id_pg as number, slug: best.slug as string };
}

/**
 * Find any validated plan in the seed (used by tests that exercise the
 * read-only / lock behaviour on a non-draft plan).
 */
export async function findValidatedPlan(page: Page) {
  const { data } = await apiGet(page, 'plans/plans/', { statut: 'valide', page_size: '5' });
  const results: any[] = data.results || data;
  if (!Array.isArray(results) || results.length === 0) {
    throw new Error('No validated plan in seed');
  }
  const best = results[0];
  return { id_pg: best.id_pg as number, slug: best.slug as string };
}

/** Find the first enjeu for a plan. Prefers seeded enjeux (non-E2E) that have data. */
export async function findFirstEnjeu(page: Page, planId: number) {
  const { data } = await apiGet(page, `plans/enjeux/by-plan/${planId}/`);
  const enjeux = data.enjeux || [];
  if (enjeux.length === 0) throw new Error(`No enjeux for plan ${planId}`);
  // Prefer enjeux with objectifs_long_terme (seeded data) over E2E-created ones
  const withData = enjeux.find((e: any) =>
    (e.objectifs_long_terme?.length > 0 || e.facteurs_influence?.length > 0) && !e.libelle?.startsWith('E2E')
  );
  const picked = withData || enjeux.find((e: any) => !e.libelle?.startsWith('E2E')) || enjeux[0];
  return { id_enjeu: picked.id_enjeu as number, slug: (picked.slug || picked.id_enjeu) as string };
}

/** Find the first enjeu ID for a plan (convenience). */
export async function findFirstEnjeuId(page: Page, planId: number): Promise<number> {
  const enjeu = await findFirstEnjeu(page, planId);
  return enjeu.id_enjeu;
}

/** Find the first operation for a plan (flattens grouped response). */
export async function findFirstOperation(page: Page, planId: number) {
  const { data } = await apiGet(page, `plans/operations/by-plan/${planId}/`);
  const allOps: any[] = [];
  // Response structure: { groups: [{ type_action, operations: [...], count }] }
  const groups = data.groups || [];
  for (const group of groups) {
    if (Array.isArray(group.operations)) allOps.push(...group.operations);
  }
  // Fallback: try flat array values
  if (allOps.length === 0) {
    for (const val of Object.values(data) as any[]) {
      if (Array.isArray(val)) {
        for (const item of val) {
          if (item.id_operation) allOps.push(item);
          else if (Array.isArray(item.operations)) allOps.push(...item.operations);
        }
      }
    }
  }
  if (allOps.length === 0) throw new Error(`No operations found for plan ${planId}`);
  return allOps[0];
}

/** Find the first metrique for a plan by walking the enjeux hierarchy. */
export async function findFirstMetrique(page: Page, planId: number) {
  const { data } = await apiGet(page, `plans/enjeux/by-plan/${planId}/`);
  const allEnjeux = [...(data.enjeux || []), ...(data.fcr || [])];
  for (const enjeu of allEnjeux) {
    for (const olt of enjeu.objectifs_long_terme || []) {
      for (const ne of olt.niveaux_exigence || []) {
        for (const ind of ne.indicateurs || []) {
          for (const met of ind.metriques || []) {
            return { id_metrique: met.id_metrique as number, nom: met.nom_metrique as string };
          }
        }
      }
    }
  }
  throw new Error(`No metriques found for plan ${planId}`);
}

/** Get the id_categorie for creating enjeux (fetches from an existing enjeu). */
export async function getEnjeuCategorieId(page: Page): Promise<number> {
  const { ok, data } = await apiGet(page, 'plans/enjeux/', { page_size: '1' });
  if (ok && data.results?.length > 0) {
    return data.results[0].id_categorie;
  }
  // Fallback: try nomenclature API
  const { data: nomData } = await apiGet(page, 'nomenclatures/', { type: 'CATEGORIE_ENJEU' });
  const noms = nomData?.results || nomData || [];
  if (noms.length > 0) return noms[0].id_nomenclature;
  throw new Error('Cannot find id_categorie for enjeu creation');
}

/** Find the first FCR (Facteur Clef de Reussite) for a plan. */
export async function findFirstFcr(page: Page, planId: number) {
  const { data } = await apiGet(page, `plans/enjeux/by-plan/${planId}/`);
  const fcrs = data.fcr || [];
  if (fcrs.length === 0) throw new Error(`No FCR for plan ${planId}`);
  return fcrs[0];
}
