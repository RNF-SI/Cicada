import { Observable, catchError, map, of, switchMap } from 'rxjs';
import { AdminPlan, SuiviPoursuiviDans } from '../../../core/models/admin.model';
import { AdminService } from '../../../core/services/admin.service';

/** Plans d'une page de suivi. */
export interface PlansDuSuivi {
  /** Plan de l'adresse (celui que l'utilisateur a ouvert). */
  page: AdminPlan;
  /** Plan qui fournit les données de suivi affichées : la version en vigueur
   *  quand la page est celle d'un brouillon de nouvelle version, sinon `page`. */
  plan: AdminPlan;
  /** Version en vigueur qui porte le suivi pendant la rédaction (`null` hors brouillon). */
  enVigueur: SuiviPoursuiviDans | null;
}

/**
 * #803 — Le brouillon d'une nouvelle version au même rang n'a pas encore de
 * suivi : celui-ci reste sur la version en vigueur, où il se saisit, et ne
 * passe dans le brouillon qu'à sa validation. Les pages de suivi du brouillon
 * affichent donc celui de la version en vigueur (ses actions, ses indicateurs),
 * en lecture seule. Sans cela, elles montraient les actions copiées, vides,
 * comme si le suivi saisi avait été perdu.
 *
 * Si la version en vigueur ne peut pas être lue, la page garde le brouillon
 * (le bandeau renvoie toujours vers elle).
 */
export function chargerPlansDuSuivi(admin: AdminService, slug: string): Observable<PlansDuSuivi> {
  return admin.getPlanBySlug(slug).pipe(
    switchMap((page) => {
      const enVigueur = page.suivi_en_vigueur_dans ?? null;
      if (!enVigueur) return of({ page, plan: page, enVigueur });
      return admin.getPlanBySlug(enVigueur.slug).pipe(
        map((plan): PlansDuSuivi => ({ page, plan, enVigueur })),
        catchError(() => of({ page, plan: page, enVigueur })),
      );
    }),
  );
}
