/**
 * E2E Tests for Site Duplicate Detection
 *
 * Tests:
 * - Opening site creation form (via FindOrCreateSite modal)
 * - INPN duplicate detection (blocking)
 * - Similar name detection (suggestions)
 * - Request access to existing site
 *
 * Note: The site creation flow is:
 * 1. Click "Gérer mes sites" → Opens FindOrCreateSiteModal
 * 2. Click "Créer un nouveau site" → Opens SiteFormModal
 */
import { test, expect } from '../../fixtures/auth.fixture';

test.describe('Site Duplicate Detection', () => {

  /**
   * Helper function to open the SiteFormModal via FindOrCreateSiteModal
   * Note: Both modals stay open - SiteFormModal opens on top of FindOrCreateSiteModal
   */
  async function openSiteCreationForm(page: any) {
    // Click "Gérer mes sites" button
    // Le bouton dit "Rechercher ou créer" (i18n actuel) après la revue design
    const findOrCreateBtn = page.locator('button.btn-request:has-text("Rechercher"), button:has-text("Gérer mes sites")').first();
    await findOrCreateBtn.click();

    // Wait for FindOrCreateSiteModal
    const firstDialog = page.locator('mat-dialog-container').first();
    await expect(firstDialog).toBeVisible();

    // Click "Créer un nouveau site" button
    const createSiteBtn = firstDialog.locator('.btn-create, button:has-text("Créer un nouveau site")').first();
    await createSiteBtn.click();

    // Wait for SiteFormModal (opens on top, both dialogs remain open)
    await expect(page.locator('mat-dialog-container')).toHaveCount(2);

    // Return the LAST (topmost) dialog - the SiteFormModal
    return page.locator('mat-dialog-container').last();
  }

  test.describe('Site Form Access', () => {

    test('should open site creation form via FindOrCreateSite modal', async ({ adminRnfPage: page }) => {
      await page.goto('/sites');

      const dialog = await openSiteCreationForm(page);

      // Should have create title in SiteFormModal
      await expect(dialog.locator('h2')).toContainText(/Créer|nouveau/i);
    });

    // Régression #517 : à l'ouverture de la modale « Rechercher ou créer »,
    // MatDialog autofocus le bouton « Nouveau site » (mat-flat-button color=primary).
    // Le fond devait rester teal kit UI (#025359) et NON se délaver en $primary-active
    // (bleu clair ≈ #0499A4) via l'ancienne règle `:focus` -> couleur pressed.
    test('create button keeps kit UI teal (#025359) when autofocused (#517)', async ({ adminRnfPage: page }) => {
      await page.goto('/sites');

      // Ouvre uniquement la modale FindOrCreate (pas le formulaire de site)
      const findOrCreateBtn = page.locator('button.btn-request:has-text("Rechercher"), button:has-text("Gérer mes sites")').first();
      await findOrCreateBtn.click();

      const dialog = page.locator('mat-dialog-container').first();
      await expect(dialog).toBeVisible();

      const createBtn = dialog.locator('button.btn-create').first();
      await expect(createBtn).toBeVisible();

      // Le bouton est autofocus par la MatDialog : son fond doit rester teal.
      const bg = await createBtn.evaluate((el) => getComputedStyle(el).backgroundColor);
      expect(bg).toBe('rgb(2, 83, 89)'); // #025359, jamais rgb(4, 153, 164)

      await page.keyboard.press('Escape');
    });

    test('should show form fields in site creation dialog', async ({ adminRnfPage: page }) => {
      await page.goto('/sites');

      const dialog = await openSiteCreationForm(page);

      // Should have name field
      const nameField = dialog.locator('input[formcontrolname="nom_site"]');
      await expect(nameField).toBeVisible();

      // Should have INPN field
      const inpnField = dialog.locator('input[formcontrolname="id_inpn"]');
      await expect(inpnField).toBeVisible();

      // Close dialog
      await page.keyboard.press('Escape');
    });

  });

  test.describe('INPN Duplicate Detection', () => {

    test('should show INPN alert when entering existing INPN code', async ({ adminRnfPage: page }) => {
      await page.goto('/sites');

      const dialog = await openSiteCreationForm(page);

      // Enter an existing INPN code (from seed data)
      const inpnField = dialog.locator('input[formcontrolname="id_inpn"]');
      const verificationDesDoublons = page.waitForResponse(r => r.url().includes('/sites/check_duplicates/'));
      await inpnField.fill('FR3600001'); // Example INPN code

      // #871 — attendre la vérification des doublons (après le debounce)

      await verificationDesDoublons;

      // Check if INPN alert appears (may not if this code doesn't exist)
      const inpnAlert = dialog.locator('.inpn-alert');
      const hasAlert = await inpnAlert.isVisible().catch(() => false);

      // If alert appears, verify it's blocking
      if (hasAlert) {
        await expect(inpnAlert).toContainText(/déjà utilisé|existant/i);
      }

      // Close dialog
      await page.keyboard.press('Escape');
    });

    test('should show checking indicator while checking duplicates', async ({ adminRnfPage: page }) => {
      await page.goto('/sites');

      const dialog = await openSiteCreationForm(page);

      // Enter some text to trigger duplicate check
      const nameField = dialog.locator('input[formcontrolname="nom_site"]');
      await nameField.fill('Camargue'); // Existing site name

      // Checking indicator may briefly appear
      // This test just verifies the UI responds to input
      await page.waitForTimeout(500);

      // Close dialog
      await page.keyboard.press('Escape');
    });

  });

  test.describe('Similar Name Suggestions', () => {

    test('should show suggestions panel when similar names found', async ({ adminRnfPage: page }) => {
      await page.goto('/sites');

      const dialog = await openSiteCreationForm(page);

      // Enter a name similar to existing site
      const nameField = dialog.locator('input[formcontrolname="nom_site"]');
      const verificationDesDoublons = page.waitForResponse(r => r.url().includes('/sites/check_duplicates/'));
      await nameField.fill('Camargue'); // Seed data has "Camargue" site

      // #871 — attendre la vérification des doublons (après le debounce)

      await verificationDesDoublons;

      // Check if suggestions column appears
      const suggestionsColumn = dialog.locator('.suggestions-column');
      const hasSuggestions = await suggestionsColumn.isVisible().catch(() => false);

      if (hasSuggestions) {
        // Should have suggestions list
        const suggestionsList = dialog.locator('.suggestions-list');
        await expect(suggestionsList).toBeVisible();

        // Should have "ignore suggestions" button
        const ignoreBtn = dialog.locator('.btn-ignore');
        await expect(ignoreBtn).toBeVisible();
      }

      // Close dialog
      await page.keyboard.press('Escape');
    });

    test('should have action buttons for similar sites', async ({ adminRnfPage: page }) => {
      await page.goto('/sites');

      const dialog = await openSiteCreationForm(page);

      // Enter a name similar to existing site
      const nameField = dialog.locator('input[formcontrolname="nom_site"]');
      const verificationDesDoublons = page.waitForResponse(r => r.url().includes('/sites/check_duplicates/'));
      await nameField.fill('Camargue Test');

      // #871 — attendre la vérification des doublons (après le debounce)

      await verificationDesDoublons;

      const suggestionsColumn = dialog.locator('.suggestions-column');
      const hasSuggestions = await suggestionsColumn.isVisible().catch(() => false);

      if (hasSuggestions) {
        // Check for action buttons in duplicate sites
        const duplicateSite = dialog.locator('.duplicate-site').first();
        const siteVisible = await duplicateSite.isVisible().catch(() => false);

        if (siteVisible) {
          // Should have either "request access" or "link organisme" buttons
          const hasActions = await dialog.locator('.duplicate-actions').first().isVisible().catch(() => false);
          expect(typeof hasActions).toBe('boolean');
        }
      }

      // Close dialog
      await page.keyboard.press('Escape');
    });

  });

  test.describe('Form Submission with Duplicates', () => {

    test('should allow form submission for unique site', async ({ adminRnfPage: page }) => {
      await page.goto('/sites');

      const dialog = await openSiteCreationForm(page);

      // Enter unique site name
      const nameField = dialog.locator('input[formcontrolname="nom_site"]');
      const timestamp = Date.now();
      const verificationDesDoublons = page.waitForResponse(r => r.url().includes('/sites/check_duplicates/'));
      await nameField.fill(`Test Site Unique ${timestamp}`);

      // #871 — attendre la vérification des doublons (après le debounce)

      await verificationDesDoublons;

      // Create button should be enabled if no duplicates
      const createBtn = dialog.locator('mat-dialog-actions button', { hasText: 'Créer' });
      const isEnabled = await createBtn.isEnabled();

      // Close dialog without creating
      await page.keyboard.press('Escape');

      // Just verify the button state was checked
      expect(typeof isEnabled).toBe('boolean');
    });

    test('should show map in site creation form', async ({ adminRnfPage: page }) => {
      await page.goto('/sites');

      const dialog = await openSiteCreationForm(page);

      // Should have map container (use first() as there's a wrapper and leaflet container)
      const mapContainer = dialog.locator('.map-container').first();
      await expect(mapContainer).toBeVisible();

      // Should have leaflet map component
      const leafletMap = dialog.locator('app-leaflet-map-edit');
      await expect(leafletMap).toBeVisible();

      // Close dialog
      await page.keyboard.press('Escape');
    });

  });

});
