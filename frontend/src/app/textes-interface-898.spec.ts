import { readFileSync } from 'fs';
import { join } from 'path';

/**
 * #898 — des textes de l'interface disaient autre chose que ce que fait
 * l'application. Ils sont figés ici pour ne pas revenir.
 */
describe('Textes qui décrivent le comportement réel (#898)', () => {
  const fr = JSON.parse(readFileSync(join(__dirname, '../assets/i18n/fr.json'), 'utf8'));
  const t = (cle: string): string => cle.split('.').reduce((o, k) => o?.[k], fr) as string;

  it('duplication : les actions sont copiées avec les sous-éléments, mesures et réalisations jamais', () => {
    expect(t('plans.duplicate.dialog.options.subElementsDescription')).toMatch(/actions/);
    expect(t('plans.duplicate.dialog.hints.excludedData')).toMatch(/mesures.*réalisations/);
    expect(t('plans.duplicate.dialog.hints.excludedData')).not.toMatch(/opérations/);
  });

  it('« Sur la base d\'un PG existant » crée une nouvelle version rattachée', () => {
    expect(t('plans.list.duplicatePlanDesc')).toMatch(/nouvelle version/);
  });

  it('supprimer un indicateur ne promet pas d\'emporter ses mesures (refusé, #829)', () => {
    expect(t('enjeux.indicateurs.deleteConfirm')).not.toMatch(/mesures seront/);
    expect(t('enjeux.indicateurs.deleteConfirm')).toMatch(/refusée/);
  });

  it('plus de « module à venir » ni de numéro de version qui périme', () => {
    expect(t('enjeux.operations.aucunSuiviDisponible')).not.toMatch(/à venir/);
    expect(t('admin.update.check.noHost')).not.toMatch(/\d+\.\d+\.\d+/);
  });
});
