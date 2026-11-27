import { PlanVersionChainItem } from '../../../../core/models/admin.model';
import { findPreviousValidatedPlan } from './archive-previous-plan-dialog.component';

/** Version d'une chaîne, réduite à ce que lit la recherche du précédent. */
const version = (id_pg: number, rang: number, v: number, statut: string): PlanVersionChainItem =>
  ({ id_pg, rang, version: v, statut, nom: `Plan r${rang} v${v}` }) as unknown as PlanVersionChainItem;

describe('findPreviousValidatedPlan — version précédente à terminer (#246)', () => {
  it('propose la version précédente validée', () => {
    const chaine = [version(1, 1, 1, 'valide'), version(2, 1, 2, 'draft')];
    expect(findPreviousValidatedPlan(2, chaine)?.id_pg).toBe(1);
  });

  it('propose une version précédente « Modifié » : validée au même rang, elle est active (#891)', () => {
    // v1 terminée, v2 validée au même rang (statut « modifie », #275), v3 en cours de validation.
    const chaine = [version(1, 1, 1, 'archive'), version(2, 1, 2, 'modifie'), version(3, 1, 3, 'draft')];
    expect(findPreviousValidatedPlan(3, chaine)?.id_pg).toBe(2);
  });

  it('retient le prédécesseur immédiat quand plusieurs versions sont encore actives', () => {
    const chaine = [version(1, 1, 1, 'valide'), version(2, 1, 2, 'modifie'), version(3, 1, 3, 'draft')];
    expect(findPreviousValidatedPlan(3, chaine)?.id_pg).toBe(2);
  });

  it('ne propose ni un brouillon, ni une version terminée, ni une version plus récente (#395)', () => {
    const chaine = [
      version(1, 1, 1, 'archive'), version(2, 1, 2, 'draft'),
      version(3, 1, 3, 'draft'), version(4, 2, 1, 'modifie'),
    ];
    expect(findPreviousValidatedPlan(3, chaine)).toBeNull();
  });

  it('rend null sans chaîne ou si le plan n\'y figure pas', () => {
    expect(findPreviousValidatedPlan(1, undefined)).toBeNull();
    expect(findPreviousValidatedPlan(9, [version(1, 1, 1, 'valide')])).toBeNull();
  });
});
