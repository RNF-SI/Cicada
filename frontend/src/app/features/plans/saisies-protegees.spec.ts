import { Route } from '@angular/router';

import { PLANS_ROUTES } from './plans.routes';
import { ENJEUX_ROUTES } from './enjeux/enjeux.routes';
import { saisieNonEnregistreeGuard } from '../../shared/utils/saisie-non-enregistree';

/** #855 — les routes de saisie demandent confirmation avant d'abandonner une saisie modifiée. */
describe('Routes de saisie protégées (#855)', () => {
  const route = (routes: Route[], chemin: string) => routes.find(r => r.path === chemin);

  it.each([
    [ENJEUX_ROUTES, 'operations/nouveau'],
    [ENJEUX_ROUTES, 'operations/:operationId/modifier'],
    [PLANS_ROUTES, ':slug/suivi-actions/saisie/:operation_id/:annee'],
    [PLANS_ROUTES, ':slug/planification-annuelle/:operation_id/:annee'],
  ])('%#  %s porte la garde', (routes, chemin) => {
    expect(route(routes as Route[], chemin)?.canDeactivate).toContain(saisieNonEnregistreeGuard);
  });
});
