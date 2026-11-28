/**
 * #855 — Quitter une saisie modifiée demande confirmation ; une saisie intacte
 * se quitte sans question. La confirmation est celle du navigateur
 * (`window.confirm`) : Playwright la reçoit comme une boîte de dialogue.
 */
import { test, expect } from '../../fixtures/auth.fixture';
import { apiDelete, apiGet, apiPost, findFirstMetrique, findPlan } from '../../helpers/plan.helper';

const TEXTE = /pas enregistrées/;

async function actionDeTest(page: any, planId: number) {
  const met = await findFirstMetrique(page, planId);
  const { ok, data } = await apiPost(page, 'plans/operations/', {
    libelle: `E2E saisie non enregistrée ${Date.now()}`,
    annee_min: 2025, annee_max: 2026, ventilation_mode: 'none',
    metrique_ids: [met.id_metrique],
    operation_annees: [2025, 2026].map(annee => ({ annee, periodicite: true, budget: 1000 })),
  });
  expect(ok).toBeTruthy();
  return data;
}

async function planValideAvecSuivi(page: any) {
  const nom = 'Ventilation validée — aucune ventilation';
  const { data } = await apiGet(page, 'plans/plans/', { search: 'Ventilation validée', page_size: '50' });
  const plan = (data.results || data).find((p: any) => p.nom === nom);
  expect(plan, `plan « ${nom} » absent : relancer seed_testdata`).toBeTruthy();
  const { data: parPlan } = await apiGet(page, `plans/operations/by-plan/${plan.id_pg}/`);
  const op = (parPlan.groups || []).flatMap((g: any) => g.operations || [])
    .find((o: any) => o.code_operation?.endsWith('-CS1'));
  return { plan, op };
}

test.describe('Saisie non enregistrée (#855)', () => {
  test('fiche action : « Annuler » sur une fiche modifiée demande confirmation', async ({ referentPage: page }) => {
    const plan = await findPlan(page, 'Camargue');
    const op = await actionDeTest(page, plan.id_pg);
    try {
      const adresse = `/plans/${plan.slug}/enjeux/operations/${op.id_operation}/modifier`;
      await page.goto(adresse);
      const libelle = page.locator('input[formControlName="libelle"]');
      await expect(libelle).toHaveValue(op.libelle);

      // Intacte : on quitte sans question.
      let questions = 0;
      page.on('dialog', d => { questions += 1; d.dismiss(); });
      await page.locator('.btn-action-cancel').first().click();
      await expect(page).not.toHaveURL(/\/modifier$/);
      expect(questions).toBe(0);

      // Modifiée, navigation dans l'application (logo de l'en-tête) : la garde
      // de sortie pose la question de CICADA ; refuser garde la fiche et la saisie.
      await page.goto(adresse);
      await expect(libelle).toHaveValue(op.libelle);
      await libelle.fill(`${op.libelle} (modifié)`);
      page.removeAllListeners('dialog');
      let message = '';
      page.once('dialog', d => { message = d.message(); d.dismiss(); });
      await page.locator('a.header-logo').click();
      await expect.poll(() => message).toMatch(TEXTE);
      await expect(page).toHaveURL(/\/modifier$/);
      await expect(libelle).toHaveValue(`${op.libelle} (modifié)`);

      // « Annuler » (retour arrière) qui quitterait la page : le navigateur
      // avertit à son tour (texte non personnalisable), la saisie reste.
      let type = '';
      page.once('dialog', d => { type = d.type(); d.dismiss(); });
      await page.locator('.btn-action-cancel').first().click();
      await expect.poll(() => type).not.toBe('');
      await expect(libelle).toHaveValue(`${op.libelle} (modifié)`);
    } finally {
      page.removeAllListeners('dialog');
      await apiDelete(page, `plans/operations/${op.id_operation}/`);
    }
  });

  test('saisie du suivi : changer d\'année avec une saisie en cours demande confirmation', async ({ superAdminPage: page }) => {
    const { plan, op } = await planValideAvecSuivi(page);
    await page.goto(`/plans/${plan.slug}/suivi-actions/saisie/${op.id_operation}/2025`);
    const active = page.locator('.year-tab.active');
    await expect(active).toBeVisible();
    const depart = (await active.textContent())!.trim();
    const autre = page.locator('.year-tab:not(.active)').first();

    // Passer en saisie si l'année est affichée en lecture.
    const modifier = page.getByRole('button', { name: /Modifier/ }).first();
    if (await modifier.isVisible().catch(() => false)) await modifier.click();
    const commentaires = page.locator('[formControlName="commentaires"]');
    await commentaires.fill(`Saisie en cours ${Date.now()}`);

    let message = '';
    page.once('dialog', d => { message = d.message(); d.dismiss(); });
    await autre.click();
    await expect.poll(() => message).toMatch(TEXTE);
    await expect(page.locator('.year-tab.active')).toHaveText(depart);
  });
});
