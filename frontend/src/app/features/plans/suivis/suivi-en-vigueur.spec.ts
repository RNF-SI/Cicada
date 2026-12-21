/**
 * #803 — Le brouillon d'une nouvelle version affiche, en lecture, le suivi de
 * la version en vigueur : celui-ci n'y passe qu'à la validation.
 */
import { firstValueFrom, of, throwError } from 'rxjs';
import { AdminPlan } from '../../../core/models/admin.model';
import { AdminService } from '../../../core/services/admin.service';
import { chargerPlansDuSuivi } from './suivi-en-vigueur';

const enVigueur = { id_pg: 1, slug: 'pg-v1', nom: 'PG', version: '1', statut: 'valide' };
const v1 = { id_pg: 1, slug: 'pg-v1', nom: 'PG', statut: 'valide' } as unknown as AdminPlan;
const brouillon = {
  id_pg: 2, slug: 'pg-v2', nom: 'PG (v2)', statut: 'draft', suivi_en_vigueur_dans: enVigueur,
} as unknown as AdminPlan;

function service(plans: Record<string, AdminPlan | 'erreur'>): AdminService {
  return {
    getPlanBySlug: jest.fn((slug: string) =>
      plans[slug] === 'erreur' ? throwError(() => new Error('403')) : of(plans[slug] as AdminPlan)),
  } as unknown as AdminService;
}

describe('chargerPlansDuSuivi', () => {
  it('hors brouillon, le plan de la page fournit son suivi', async () => {
    const r = await firstValueFrom(chargerPlansDuSuivi(service({ 'pg-v1': v1 }), 'pg-v1'));
    expect(r).toEqual({ page: v1, plan: v1, enVigueur: null });
  });

  it("brouillon : le suivi affiché est celui de la version en vigueur", async () => {
    const admin = service({ 'pg-v1': v1, 'pg-v2': brouillon });
    const r = await firstValueFrom(chargerPlansDuSuivi(admin, 'pg-v2'));
    expect(r.page).toBe(brouillon);
    expect(r.plan).toBe(v1);
    expect(r.enVigueur).toEqual(enVigueur);
  });

  it('version en vigueur illisible : la page garde le brouillon, et le renvoi', async () => {
    const admin = service({ 'pg-v1': 'erreur', 'pg-v2': brouillon });
    const r = await firstValueFrom(chargerPlansDuSuivi(admin, 'pg-v2'));
    expect(r.plan).toBe(brouillon);
    expect(r.enVigueur).toEqual(enVigueur);
  });
});
