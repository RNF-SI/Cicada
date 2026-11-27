import { readFileSync } from 'fs';
import { join } from 'path';

import { AdminPlansComponent } from './admin-plans.component';
import { AdminService } from '../../core/services/admin.service';

/**
 * #894 — Administration › Plans ne change plus le statut d'un plan.
 *
 * Les boutons « Valider le plan », « Terminer » et « Restaurer en brouillon »
 * envoyaient `PATCH /plans/{id}/ {statut}` : le champ est en lecture seule, le
 * serveur répondait 200 sans rien changer, et l'écran annonçait un succès. Le
 * cycle de vie se gère sur la page du plan (`change-status` et ses règles).
 */
describe('AdminPlansComponent — pas de changement de statut depuis la liste (#894)', () => {
  const gabarit = readFileSync(join(__dirname, 'admin-plans.component.html'), 'utf8');

  it('ne propose plus de bouton de changement de statut', () => {
    expect(gabarit).not.toMatch(/validerPlan|archiverPlan|restaurerPlan/);
    expect(gabarit).not.toMatch(/admin\.plans\.actions\.(validate|archive|restore)/);
    // L'œil mène toujours à la page du plan, où le statut se change.
    expect(gabarit).toContain('viewPlan(plan)');
  });

  it('n\'a plus de geste de statut dans le composant', () => {
    const proto = AdminPlansComponent.prototype as unknown as Record<string, unknown>;
    for (const geste of ['validerPlan', 'archiverPlan', 'restaurerPlan']) {
      expect(proto[geste]).toBeUndefined();
    }
  });

  it('le service n\'envoie plus de PATCH du statut, ignoré par le serveur', () => {
    const proto = AdminService.prototype as unknown as Record<string, unknown>;
    expect(proto['updatePlanStatus']).toBeUndefined();
    expect(typeof proto['changePlanStatus']).toBe('function');
  });
});
