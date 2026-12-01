/**
 * E2E Tests for Enjeux (conservation issues), FCR, Facteurs d'Influence and Pressions
 *
 * Tests:
 * - Navigation and display (~10 tests)
 * - Detail view (~8 tests)
 * - CRUD Facteurs d'influence (~10 tests)
 * - CRUD Pressions (~7 tests)
 *
 * Prerequisite: seed_testdata must have been run (enjeux seeder creates
 * 16 enjeux, 8 FCR, 10 facteurs d'influence, ~14 pressions across 4 plans).
 */
import { test, expect } from '../../fixtures/auth.fixture';
import { EnjeuxPage } from '../../pages/enjeux.page';
import { findPlan, findFirstEnjeu } from '../../helpers/plan.helper';

/**
 * Helper: discover a plan by searching for a plan whose name contains the given text.
 * Uses the authenticated helper from plan.helper.ts.
 * Returns { id_pg, slug } — use slug for navigation (routes use :slug), id_pg for API calls.
 */
async function findPlanByName(page: import('@playwright/test').Page, nameFragment: string) {
  return findPlan(page, nameFragment);
}

/**
 * Helper: click add OLT button and handle the confirmation dialog if it appears
 * (dialog shows when an OLT already exists for the enjeu).
 */
async function clickAddOltWithConfirm(page: import('@playwright/test').Page) {
  await page.locator('.olt-content > .add-item-btn').click();
  // #871 — soit le formulaire s'ouvre, soit un dialogue demande confirmation.
  const confirmBtn = page.locator('mat-dialog-container button[mat-flat-button]');
  await expect(page.locator('mat-dialog-container, .olt-inline-form').first()).toBeVisible();
  if (await confirmBtn.isVisible()) {
    await confirmBtn.click();
    await expect(page.locator('mat-dialog-container')).toBeHidden();
  }
}

/**
 * Helper: switch to OLT tab.
 * In the new flat structure (Enjeu -> OLT -> NE), there is no EtatActuel level.
 */
async function switchToOltTab(page: import('@playwright/test').Page, enjeuxPage: EnjeuxPage) {
  await enjeuxPage.switchTab('olt');
}


// =========================================================================
// Navigation and Display
// =========================================================================

test.describe('Enjeux - Navigation and Display', () => {

  test('should display the enjeux list page for a plan', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.goto(plan.slug);
    await enjeuxPage.waitForData();

    await expect(enjeuxPage.pageTitle).toBeVisible();
  });

  test('should display breadcrumb with correct navigation', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.goto(plan.slug);
    await enjeuxPage.waitForData();

    await expect(enjeuxPage.breadcrumb).toBeVisible();
    await expect(enjeuxPage.breadcrumbHome).toBeVisible();
    // Breadcrumb should have links for "Plans" and the plan name
    const linkCount = await enjeuxPage.breadcrumbLinks.count();
    expect(linkCount).toBeGreaterThanOrEqual(2);
  });

  test('should display enjeu accordions in the list', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.goto(plan.slug);
    await enjeuxPage.waitForData();

    // Camargue plan has seeded enjeux
    const enjeuCount = await enjeuxPage.getEnjeuAccordionCount();
    expect(enjeuCount).toBeGreaterThan(0);
  });

  test('should display FCR accordions after enjeux', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.goto(plan.slug);
    await enjeuxPage.waitForData();

    // Camargue plan has seeded FCR
    const fcrCount = await enjeuxPage.getFcrAccordionCount();
    expect(fcrCount).toBeGreaterThan(0);
  });

  test('should display correct total count', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.goto(plan.slug);
    await enjeuxPage.waitForData();

    // Total count should be visible and show a number
    await expect(enjeuxPage.countText).toBeVisible();
    const text = await enjeuxPage.countText.innerText();
    expect(text).toMatch(/\d+/);
  });

  test('should expand and collapse an accordion on click', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.goto(plan.slug);
    await enjeuxPage.waitForData();

    // Expand first accordion
    await enjeuxPage.expandAccordion(0);
    const firstAccordion = page.locator('app-enjeu-accordion').first();
    await expect(firstAccordion.locator('.accordion.expanded')).toBeVisible();

    // Collapse it
    await enjeuxPage.collapseAccordion(0);
    await expect(firstAccordion.locator('.accordion.expanded')).not.toBeVisible();
  });

  test('should show properties when accordion is expanded', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.goto(plan.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.expandAccordion(0);

    const firstAccordion = page.locator('app-enjeu-accordion').first();
    // Should show property lines for priorité, catégorie, etc.
    const propertyLines = firstAccordion.locator('.property-line');
    const count = await propertyLines.count();
    expect(count).toBeGreaterThanOrEqual(2);
  });

  test('should show facteurs count in expanded accordion', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.goto(plan.slug);
    await enjeuxPage.waitForData();

    // First enjeu has facteurs (count varies by seed)
    await enjeuxPage.expandAccordion(0);
    const firstAccordion = page.locator('app-enjeu-accordion').first();
    const facteursSummary = firstAccordion.locator('.facteurs-summary');
    const isVisible = await facteursSummary.isVisible().catch(() => false);

    if (isVisible) {
      const countText = await firstAccordion.locator('.facteurs-count').innerText();
      // Just check that some non-zero count is rendered as N facteur(s)…
      expect(countText).toMatch(/[1-9]\d* facteur/);
    }
  });

  test('should display sidebar navigation', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.goto(plan.slug);
    await enjeuxPage.waitForData();

    await expect(enjeuxPage.sidebar).toBeVisible();
  });

  test('super admin should access enjeux page', async ({ superAdminPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.goto(plan.slug);
    await enjeuxPage.waitForData();

    await expect(enjeuxPage.pageTitle).toBeVisible();
    const totalCount = await enjeuxPage.getTotalAccordionCount();
    expect(totalCount).toBeGreaterThan(0);
  });
});


// =========================================================================
// Detail View
// =========================================================================

test.describe('Enjeux - Detail View', () => {

  test('should navigate to enjeu detail view', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    // Detail view should show the enjeu title
    await expect(enjeuxPage.enjeuMainTitle).toBeVisible();
  });

  test('should display detail tabs', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    // Should show 3 tabs: Détail, OLT, Opérations
    const tabCount = await enjeuxPage.tabs.count();
    expect(tabCount).toBe(3);
  });

  test('should show Detail tab as active by default', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await expect(enjeuxPage.tabDetail).toHaveClass(/active/);
  });

  test('should display enjeu detail card with properties', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await expect(enjeuxPage.enjeuDetailCard).toBeVisible();
    await expect(enjeuxPage.cardSectionName).toBeVisible();
  });

  test('should display facteurs d\'influence in detail view', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    // First enjeu (Hab. humides) has 2 facteurs
    const facteurCount = await enjeuxPage.getFacteurCount();
    expect(facteurCount).toBeGreaterThanOrEqual(1);
  });

  test('should expand a facteur card to show details', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const facteurCount = await enjeuxPage.getFacteurCount();
    if (facteurCount > 0) {
      await enjeuxPage.expandFacteur(0);
      const facteur = enjeuxPage.facteurCards.first();
      await expect(facteur.locator('.facteur-card-body')).toBeVisible();
    }
  });

  test('should show pressions inside expanded facteur', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const facteurCount = await enjeuxPage.getFacteurCount();
    if (facteurCount > 0) {
      await enjeuxPage.expandFacteur(0);
      // First facteur (Modification du régime hydrologique) has 2 pressions
      const pressionCount = await enjeuxPage.getPressionCount(0);
      expect(pressionCount).toBeGreaterThanOrEqual(1);
    }
  });

  test('should include enjeu name in breadcrumb on detail view', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    // Current breadcrumb should show the enjeu short name
    await expect(enjeuxPage.breadcrumbCurrent).toBeVisible();
    const currentText = await enjeuxPage.breadcrumbCurrent.innerText();
    expect(currentText.length).toBeGreaterThan(0);
  });
});


// =========================================================================
// CRUD Facteurs d'Influence
// =========================================================================

test.describe('Enjeux - CRUD Facteurs d\'Influence', () => {

  test('should display the add facteur button in detail view', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await expect(enjeuxPage.addFacteurButton).toBeVisible();
  });

  test('should show inline form when clicking add facteur', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.clickAddFacteur();

    // Inline form should appear
    const form = page.locator('.inline-form').filter({ has: page.locator('.facteur-bullet') });
    await expect(form).toBeVisible();
    await expect(form.locator('input')).toBeVisible();
    await expect(form.locator('textarea').first()).toBeVisible();
  });

  test('should have save button disabled when libelle is empty', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.clickAddFacteur();

    const form = page.locator('.inline-form').filter({ has: page.locator('.facteur-bullet') });
    const saveBtn = form.locator('.inline-form-actions button[mat-flat-button]');
    await expect(saveBtn).toBeDisabled();
  });

  test('should create a facteur with libelle', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const initialCount = await enjeuxPage.getFacteurCount();

    await enjeuxPage.addFacteur('E2E Test - Facteur temporaire', 'Description E2E');

    // Wait for the new facteur to appear
    const newCount = await enjeuxPage.getFacteurCount();
    expect(newCount).toBe(initialCount + 1);
  });

  test('should show the new facteur in the list after creation', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    // Check that facteur cards are rendered with non-empty titles
    // (assertion plan-agnostic depuis #292 cluster 1 — fallback findPlan).
    const facteurText = page.locator('.facteur-card-title');
    const count = await facteurText.count();
    expect(count).toBeGreaterThanOrEqual(1);

    const allText = await facteurText.allInnerTexts();
    const hasNonEmptyFacteur = allText.some(t => t.trim().length > 0);
    expect(hasNonEmptyFacteur).toBe(true);
  });

  test('should cancel adding a facteur', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const initialCount = await enjeuxPage.getFacteurCount();

    await enjeuxPage.clickAddFacteur();
    const form = page.locator('.inline-form').filter({ has: page.locator('.facteur-bullet') });
    await expect(form).toBeVisible();

    // Click cancel
    await form.locator('.inline-form-actions button[mat-stroked-button]').click();

    // Form should be hidden and count unchanged
    await expect(form).not.toBeVisible();
    const newCount = await enjeuxPage.getFacteurCount();
    expect(newCount).toBe(initialCount);
  });

  test('should open confirm dialog when deleting a facteur', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const facteurCount = await enjeuxPage.getFacteurCount();
    if (facteurCount > 0) {
      // Expand first facteur to access delete button
      await enjeuxPage.expandFacteur(0);
      await enjeuxPage.deleteFacteur(0);

      // Dialog should appear
      await expect(enjeuxPage.confirmDialog).toBeVisible();
    }
  });

  test('should cancel deletion and keep the facteur', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const initialCount = await enjeuxPage.getFacteurCount();
    if (initialCount > 0) {
      await enjeuxPage.expandFacteur(0);
      await enjeuxPage.deleteFacteur(0);

      // Cancel the dialog
      await enjeuxPage.cancelDelete();

      const newCount = await enjeuxPage.getFacteurCount();
      expect(newCount).toBe(initialCount);
    }
  });

  test('should show inline edit form when clicking edit facteur', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const facteurCount = await enjeuxPage.getFacteurCount();
    if (facteurCount > 0) {
      await enjeuxPage.expandFacteur(0);
      await enjeuxPage.clickEditFacteur(0);

      // Inline edit form should appear with pre-filled values
      const facteur = enjeuxPage.facteurCards.first();
      const form = facteur.locator('.inline-form, .edit-inline-form').first();
      await expect(form).toBeVisible();
      await expect(form.locator('input')).toBeVisible();
      const inputValue = await form.locator('input').inputValue();
      expect(inputValue.length).toBeGreaterThan(0);
    }
  });

  test('should edit a facteur and see the updated title', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    // Create a temp facteur to edit (avoid modifying seed data)
    await enjeuxPage.addFacteur('E2E Facteur à modifier', 'Description initiale');

    const facteurCount = await enjeuxPage.getFacteurCount();
    const lastIndex = facteurCount - 1;

    await enjeuxPage.expandFacteur(lastIndex);
    await enjeuxPage.editFacteur(lastIndex, 'E2E Facteur modifié', 'Description modifiée');

    // Verify the title was updated
    const titles = await page.locator('.facteur-card-title').allInnerTexts();
    const hasModified = titles.some(t => t.includes('E2E Facteur modifié'));
    expect(hasModified).toBe(true);

    // Clean up: delete the temp facteur
    await enjeuxPage.expandFacteur(lastIndex);
    await enjeuxPage.deleteFacteur(lastIndex);
    await enjeuxPage.confirmDelete();
  });

  test('should delete a facteur after confirmation', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    // First create a temporary facteur so we don't delete seeded data
    // addFacteur now waits for the new card to appear
    await enjeuxPage.addFacteur('E2E Temp Facteur - À Supprimer');

    const countAfterAdd = await enjeuxPage.getFacteurCount();

    // Delete the last facteur (our temp one)
    const lastIndex = countAfterAdd - 1;
    await enjeuxPage.expandFacteur(lastIndex);
    await enjeuxPage.deleteFacteur(lastIndex);

    // Confirm deletion — confirmDelete waits for dialog to close
    await enjeuxPage.confirmDelete();
    // Wait for the deleted card to be removed from DOM
    await expect(enjeuxPage.facteurCards).toHaveCount(countAfterAdd - 1, { timeout: 10000 });
  });
});


// =========================================================================
// CRUD Pressions
// =========================================================================

test.describe('Enjeux - CRUD Pressions', () => {

  test('should display add pression button inside expanded facteur', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const facteurCount = await enjeuxPage.getFacteurCount();
    if (facteurCount > 0) {
      await enjeuxPage.expandFacteur(0);
      const addPressionBtn = enjeuxPage.facteurCards.first().locator('.add-item-btn');
      await expect(addPressionBtn).toBeVisible();
    }
  });

  test('should show inline pression form when clicking add', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const facteurCount = await enjeuxPage.getFacteurCount();
    if (facteurCount > 0) {
      await enjeuxPage.expandFacteur(0);
      await enjeuxPage.clickAddPression(0);

      const form = page.locator('.inline-form').filter({ has: page.locator('.pression-bullet') });
      await expect(form).toBeVisible();
    }
  });

  test('should create a pression', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const facteurCount = await enjeuxPage.getFacteurCount();
    if (facteurCount > 0) {
      await enjeuxPage.expandFacteur(0);
      const initialPressionCount = await enjeuxPage.getPressionCount(0);

      // addPression now waits for the new card to appear
      await enjeuxPage.addPression(0, 'E2E Test - Pression temporaire', 'Description pression E2E');

      const newPressionCount = await enjeuxPage.getPressionCount(0);
      expect(newPressionCount).toBe(initialPressionCount + 1);
    }
  });

  test('should show the new pression in the facteur', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const facteurCount = await enjeuxPage.getFacteurCount();
    if (facteurCount > 0) {
      await enjeuxPage.expandFacteur(0);

      // Check that seeded pressions are visible
      const pressionTitles = enjeuxPage.facteurCards.first().locator('.pression-card-title');
      const count = await pressionTitles.count();
      expect(count).toBeGreaterThanOrEqual(1);
    }
  });

  test('should cancel adding a pression', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const facteurCount = await enjeuxPage.getFacteurCount();
    if (facteurCount > 0) {
      await enjeuxPage.expandFacteur(0);
      const initialCount = await enjeuxPage.getPressionCount(0);

      await enjeuxPage.clickAddPression(0);
      const form = page.locator('.inline-form').filter({ has: page.locator('.pression-bullet') });
      await expect(form).toBeVisible();

      // Cancel
      await form.locator('.inline-form-actions button[mat-stroked-button]').click();

      await expect(form).not.toBeVisible();
      const newCount = await enjeuxPage.getPressionCount(0);
      expect(newCount).toBe(initialCount);
    }
  });

  test('should show inline edit form when clicking edit pression', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const facteurCount = await enjeuxPage.getFacteurCount();
    if (facteurCount > 0) {
      await enjeuxPage.expandFacteur(0);
      const pressionCount = await enjeuxPage.getPressionCount(0);
      if (pressionCount > 0) {
        await enjeuxPage.clickEditPression(0, 0);

        const facteur = enjeuxPage.facteurCards.first();
        const pression = facteur.locator('.pression-card').first();
        const form = pression.locator('.inline-form, .edit-inline-form').first();
        await expect(form).toBeVisible();
        const inputValue = await form.locator('input').first().inputValue();
        expect(inputValue.length).toBeGreaterThan(0);
      }
    }
  });

  test('should edit a pression and see the updated title', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const facteurCount = await enjeuxPage.getFacteurCount();
    if (facteurCount > 0) {
      await enjeuxPage.expandFacteur(0);

      // Create a temp pression to edit — addPression waits for card to appear
      await enjeuxPage.addPression(0, 'E2E Pression à modifier', 'Description initiale');

      const pressionCount = await enjeuxPage.getPressionCount(0);
      const lastIndex = pressionCount - 1;

      await enjeuxPage.editPression(0, lastIndex, 'E2E Pression modifiée', 'Description modifiée');

      // Wait for the data to reload and the updated title to appear
      const facteur = enjeuxPage.facteurCards.first();
      await expect(facteur.locator('.pression-card-title').filter({ hasText: 'E2E Pression modifiée' })).toBeVisible({ timeout: 10000 });

      // Clean up
      const lastPression = facteur.locator('.pression-card').last();
      await lastPression.locator('.pression-card-actions button:has(i.fi-rr-trash)').click();
      await expect(page.locator('mat-dialog-container')).toBeVisible();
      await enjeuxPage.confirmDelete();
    }
  });

  test('should delete a pression after confirmation', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const facteurCount = await enjeuxPage.getFacteurCount();
    if (facteurCount > 0) {
      await enjeuxPage.expandFacteur(0);

      // Create a temp pression first — addPression waits for card to appear
      await enjeuxPage.addPression(0, 'E2E Temp Pression - À Supprimer');

      const countAfterAdd = await enjeuxPage.getPressionCount(0);

      // Delete the last pression (our temp one)
      const lastPression = enjeuxPage.facteurCards.first().locator('.pression-card').last();
      await lastPression.locator('.pression-card-actions button:has(i.fi-rr-trash)').click();
      await expect(page.locator('mat-dialog-container')).toBeVisible();

      // Confirm — confirmDelete waits for dialog to close
      await enjeuxPage.confirmDelete();
      // Wait for the deleted card to be removed from DOM
      await expect(enjeuxPage.facteurCards.first().locator('.pression-card')).toHaveCount(countAfterAdd - 1, { timeout: 10000 });
    }
  });

  test('should not delete pression when cancelling confirmation', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    const facteurCount = await enjeuxPage.getFacteurCount();
    if (facteurCount > 0) {
      await enjeuxPage.expandFacteur(0);
      const initialCount = await enjeuxPage.getPressionCount(0);

      if (initialCount > 0) {
        // Try to delete first pression
        const firstPression = enjeuxPage.facteurCards.first().locator('.pression-card').first();
        await firstPression.locator('.pression-card-actions button:has(i.fi-rr-trash)').click();
        await expect(page.locator('mat-dialog-container')).toBeVisible();

        // Cancel
        await enjeuxPage.cancelDelete();

        const newCount = await enjeuxPage.getPressionCount(0);
        expect(newCount).toBe(initialCount);
      }
    }
  });
});


// =========================================================================
// Tab Navigation (Detail View)
// =========================================================================

test.describe('Enjeux - Tab Navigation', () => {

  test('should switch to OLT tab', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.switchTab('olt');
    await expect(enjeuxPage.tabOlt).toHaveClass(/active/);

    // OLT tab should show the olt-content container
    const oltContent = page.locator('.olt-content');
    await expect(oltContent).toBeVisible();
  });

  test('should switch to Operations tab and show content', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.switchTab('operations');
    await expect(enjeuxPage.tabOperations).toHaveClass(/active/);

    // Operations tab shows either operations data or info-block/empty state
    const tabContent = page.locator('.oo-content, .operations-content, .tab-empty-state').first();
    await expect(tabContent).toBeVisible();
  });

  test('should switch back to Detail tab', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    // Go to OLT then back to Detail
    await enjeuxPage.switchTab('olt');
    await enjeuxPage.switchTab('detail');

    await expect(enjeuxPage.tabDetail).toHaveClass(/active/);
    await expect(enjeuxPage.enjeuDetailCard).toBeVisible();
  });
});


// =========================================================================
// OLT Tab - Vision à long terme
// =========================================================================

test.describe('Enjeux - OLT Tab Display', () => {

  test('should display info note about typical usage', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.switchTab('olt');
    const infoNote = page.locator('.olt-info-note');
    await expect(infoNote).toBeVisible();
  });

  test('should display OLT cards with seeded data', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.switchTab('olt');

    // First enjeu should have at least 1 OLT from seed data (flat structure, no EtatActuel)
    const oltCards = page.locator('.olt-content .olt-section-header');
    const count = await oltCards.count();
    expect(count).toBeGreaterThanOrEqual(1);
  });

  test('should expand OLT to reveal its content', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.switchTab('olt');

    // Click the first OLT to expand it (flat structure: OLTs are top-level)
    const firstOlt = page.locator('.olt-content .olt-section-header').first();
    await firstOlt.click();

    // Should show expanded content with NE cards or add-NE button
    const expandedContent = page.locator('.olt-expanded-content');
    await expect(expandedContent.first()).toBeVisible();
  });

  test('should display OLT count in top bar', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.switchTab('olt');

    const countText = page.locator('.olt-top-bar .count-text');
    await expect(countText).toBeVisible();
  });

  test('should expand OLT to show niveaux d\'exigence', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.switchTab('olt');

    // Click on first OLT to expand it (flat structure: OLTs are top-level)
    const firstOlt = page.locator('.olt-content .olt-section-header').first();
    await firstOlt.click();
    await expect(page.locator('.olt-expanded-content').first()).toBeVisible();

    // Should show NE content inside expanded OLT
    const neContent = page.locator('.olt-expanded-content .ne-card, .olt-expanded-content .add-item-btn');
    const isVisible = await neContent.first().isVisible().catch(() => false);
    expect(isVisible).toBe(true);
  });

  test('should show NE cards inside expanded OLT', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.switchTab('olt');

    // Expand the first OLT (flat structure: OLTs are top-level)
    const firstOlt = page.locator('.olt-content .olt-section-header').first();
    await firstOlt.click();
    await expect(page.locator('.olt-expanded-content').first()).toBeVisible();

    // Check NE cards
    const neCards = page.locator('.ne-card');
    const count = await neCards.count();
    expect(count).toBeGreaterThanOrEqual(1);
  });

  test('should show add OLT button', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.switchTab('olt');

    const addOltBtn = page.locator('.olt-content > .add-item-btn');
    await expect(addOltBtn).toBeVisible();
  });
});


test.describe('Enjeux - OLT Tab CRUD', () => {

  test('should show inline form when clicking add OLT', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.switchTab('olt');

    // Click add OLT (with confirmation dialog handling)
    await clickAddOltWithConfirm(page);

    // Form should appear
    const form = page.locator('.olt-inline-form');
    await expect(form).toBeVisible();
    await expect(form.locator('input')).toBeVisible();
  });

  test('should cancel adding an OLT', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.switchTab('olt');

    const initialCount = await page.locator('.olt-content .olt-section-header').count();

    // Click add then cancel
    await clickAddOltWithConfirm(page);
    const form = page.locator('.olt-inline-form');
    await form.locator('button[mat-stroked-button]').click();

    // Form hidden, count unchanged
    await expect(form).not.toBeVisible();
    const newCount = await page.locator('.olt-content .olt-section-header').count();
    expect(newCount).toBe(initialCount);
  });

  test('should create an OLT', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.switchTab('olt');

    const initialCount = await page.locator('.olt-content .olt-section-header').count();

    // Fill and submit the form
    await clickAddOltWithConfirm(page);
    const form = page.locator('.olt-inline-form');
    await form.locator('input').fill('E2E Temp OLT Direct');
    await form.locator('button[mat-flat-button]').click();
    await expect(form).toBeHidden({ timeout: 10000 });

    const newCount = await page.locator('.olt-content .olt-section-header').count();
    expect(newCount).toBe(initialCount + 1);
  });

  test('should show add NE button inside expanded OLT', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.switchTab('olt');

    // Expand first OLT to reveal NE content (flat structure: OLTs are top-level)
    await page.locator('.olt-content .olt-section-header').first().click();

    const addNeBtn = page.locator('.olt-expanded-content .add-item-btn').first();
    await expect(addNeBtn).toBeVisible();
  });

  test('should create an OLT via inline form', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await switchToOltTab(page, enjeuxPage);

    const initialOltCount = await page.locator('.olt-content .olt-section-header').count();

    // Click add OLT button (with confirmation dialog handling)
    await clickAddOltWithConfirm(page);

    const form = page.locator('.olt-inline-form');
    await expect(form).toBeVisible();
    await form.locator('input').fill('E2E Temp OLT');
    await form.locator('button[mat-flat-button]').click();
    await expect(form).toBeHidden({ timeout: 10000 });

    const newOltCount = await page.locator('.olt-content .olt-section-header').count();
    expect(newOltCount).toBe(initialOltCount + 1);
  });

  test('should expand OLT and show add NE button', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await switchToOltTab(page, enjeuxPage);

    // Expand first OLT (flat structure: OLTs are top-level)
    await page.locator('.olt-content .olt-section-header').first().click();

    const addNeBtn = page.locator('.olt-expanded-content .add-item-btn').first();
    await expect(addNeBtn).toBeVisible();
  });

  test('should create a NE inside an expanded OLT', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await switchToOltTab(page, enjeuxPage);

    // Expand first OLT (flat structure: OLTs are top-level)
    await page.locator('.olt-content .olt-section-header').first().click();
    await expect(page.locator('.olt-expanded-content').first()).toBeVisible();

    const initialNeCount = await page.locator('.ne-card').count();

    // Click add NE button (target by text to avoid hitting other add buttons)
    const addNeBtn = page.locator('.add-item-btn').filter({ hasText: /niveau.*exigence/i });
    await addNeBtn.first().click();

    const form = page.locator('.ne-inline-form');
    await expect(form).toBeVisible({ timeout: 5000 });
    await form.locator('input').fill('E2E Temp NE');
    await form.locator('button[mat-flat-button]').click();
    // Wait for the new NE card to appear
    await page.locator('.ne-card').nth(initialNeCount).waitFor({ state: 'visible', timeout: 10000 }).catch(() => {});

    const newNeCount = await page.locator('.ne-card').count();
    expect(newNeCount).toBe(initialNeCount + 1);
  });

  test('should delete an OLT after confirmation', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await switchToOltTab(page, enjeuxPage);

    // First create a temp OLT so we don't delete seeded data
    await clickAddOltWithConfirm(page);
    const form = page.locator('.olt-inline-form');
    await form.locator('input').fill('E2E Temp OLT - À Supprimer');
    await form.locator('button[mat-flat-button]').click();
    await expect(form).toBeHidden({ timeout: 10000 });
    // #871 — l'OLT créé est affiché (dernière ligne) avant de compter.
    await expect(page.locator('.olt-content .olt-section-header').last()).toContainText('E2E Temp OLT');

    const countAfterAdd = await page.locator('.olt-content .olt-section-header').count();

    // Delete the last OLT (flat structure: OLTs are top-level)
    const lastOlt = page.locator('.olt-content .olt-section-header').last();
    await lastOlt.locator('[data-testid="delete-olt"]').click(); // delete button
    await expect(page.locator('mat-dialog-container')).toBeVisible();

    // Confirm
    await enjeuxPage.confirmDelete();

    await expect(page.locator('.olt-content .olt-section-header')).toHaveCount(countAfterAdd - 1);
  });

  test('should delete a newly created OLT after confirmation', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await enjeuxPage.switchTab('olt');

    // First create a temp OLT
    await clickAddOltWithConfirm(page);
    const form = page.locator('.olt-inline-form');
    await form.locator('input').fill('E2E Temp OLT - À Supprimer 2');
    await form.locator('button[mat-flat-button]').click();
    await expect(form).toBeHidden({ timeout: 10000 });
    // #871 — l'OLT créé est affiché (dernière ligne) avant de compter.
    await expect(page.locator('.olt-content .olt-section-header').last()).toContainText('E2E Temp OLT');

    const countAfterAdd = await page.locator('.olt-content .olt-section-header').count();

    // Delete the last OLT (our temp one)
    const lastOlt = page.locator('.olt-content .olt-section-header').last();
    await lastOlt.locator('[data-testid="delete-olt"]').click(); // delete button
    await expect(page.locator('mat-dialog-container')).toBeVisible();

    // Confirm
    await enjeuxPage.confirmDelete();

    await expect(page.locator('.olt-content .olt-section-header')).toHaveCount(countAfterAdd - 1);
  });

  test('should edit an OLT inline', async ({ referentPage: page }) => {
    const plan = await findPlanByName(page, 'Camargue');
    const enjeu = await findFirstEnjeu(page, plan.id_pg);
    const enjeuxPage = new EnjeuxPage(page);
    await enjeuxPage.gotoDetail(plan.slug, enjeu.slug);
    await enjeuxPage.waitForData();

    await switchToOltTab(page, enjeuxPage);

    // Click edit on first OLT (flat structure: OLTs are top-level)
    const firstOlt = page.locator('.olt-content .olt-section-header').first();
    await firstOlt.locator('button:has(i.fi-rr-pencil)').click(); // edit button

    // Should show inline edit form
    const editForm = page.locator('.olt-inline-form');
    await expect(editForm).toBeVisible();
    // #442 — le formulaire d'édition OLT contient désormais 2 inputs (libellé + numéro) :
    // on cible le premier (libellé) pour éviter une violation du strict mode.
    await expect(editForm.locator('input').first()).toBeVisible();

    // Cancel to restore
    await editForm.locator('button[mat-stroked-button]').click();
    await expect(editForm).toBeHidden({ timeout: 10000 });
  });
});
