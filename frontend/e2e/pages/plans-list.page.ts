import { expect, type Page, type Locator } from '@playwright/test';

export class PlansListPage {
  readonly page: Page;
  readonly pageTitle: Locator;
  readonly loadingSpinner: Locator;
  readonly plansTable: Locator;
  readonly plansTableRows: Locator;
  readonly statusFilters: Locator;
  readonly statusFilterArchive: Locator;
  readonly scopeToggle: Locator;
  readonly createButton: Locator;
  readonly createMenuNewBlank: Locator;
  readonly emptyState: Locator;
  readonly pagination: Locator;
  readonly searchInput: Locator;
  readonly pendingSection: Locator;
  readonly requestAccessSection: Locator;
  readonly breadcrumb: Locator;

  constructor(page: Page) {
    this.page = page;
    this.pageTitle = page.locator('h1').first();
    this.loadingSpinner = page.locator('mat-spinner');
    this.plansTable = page.locator('[data-testid="plans-table"]');
    this.plansTableRows = page.locator('[data-testid="plans-table"] tbody tr');
    this.statusFilters = page.locator('.status-chip');
    this.statusFilterArchive = page.locator('[data-testid="status-filter-archive"]');
    this.scopeToggle = page.locator('app-view-scope-toggle');
    this.createButton = page.locator('.btn-create');
    this.createMenuNewBlank = page.locator('button', { hasText: 'Nouveau plan vierge' });
    this.emptyState = page.locator('.empty-icon').first();
    this.pagination = page.locator('.pagination');
    this.searchInput = page.locator('[data-testid="plans-search-input"] input');
    this.pendingSection = page.locator('table.plans-table-pending');
    this.requestAccessSection = page.locator('.search-field');
    this.breadcrumb = page.locator('nav.breadcrumb');
  }

  async goto() {
    await this.page.goto('/plans');
  }

  async waitForData() {
    await this.loadingSpinner.waitFor({ state: 'hidden', timeout: 15000 }).catch(() => {});
    // Wait for either table data or empty state
    await Promise.race([
      this.plansTable.waitFor({ state: 'visible', timeout: 10000 }),
      this.emptyState.waitFor({ state: 'visible', timeout: 10000 }),
    ]).catch(() => {});
  }

  async getRowCount(): Promise<number> {
    return this.plansTableRows.count();
  }

  getRowByName(name: string): Locator {
    return this.plansTableRows.filter({ hasText: name });
  }

  /** Bascule un chip de filtre par statut (draft/valide/modifie/archive). */
  async toggleStatusFilter(statut: 'draft' | 'valide' | 'modifie' | 'archive') {
    // #871 — filtre côté écran (signal) : on attend l'état du bouton.
    const puce = this.page.locator(`[data-testid="status-filter-${statut}"]`);
    const avant = await puce.getAttribute('aria-pressed');
    await puce.click();
    await expect(puce).toHaveAttribute('aria-pressed', avant === 'true' ? 'false' : 'true');
  }

  async searchPlan(query: string) {
    // Filtre côté écran : les assertions suivantes attendent d'elles-mêmes.
    await this.searchInput.fill(query);
  }

  getScopeButton(label: string): Locator {
    return this.scopeToggle.locator('button', { hasText: label });
  }
}
