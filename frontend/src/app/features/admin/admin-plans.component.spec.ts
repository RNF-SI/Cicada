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

// ---------------------------------------------------------------------------
// #898 — textes et compteurs de la page qui disaient autre chose que l'écran.
// ---------------------------------------------------------------------------
import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';
import { of } from 'rxjs';
import { AuthService } from '../../core/services/auth.service';

describe('AdminPlansComponent — textes et compteurs (#898)', () => {
  const gabarit = readFileSync(join(__dirname, 'admin-plans.component.html'), 'utf8');
  let getPlans: jest.Mock;
  let getPlanStats: jest.Mock;
  let snackOpen: jest.Mock;
  let dialogOpen: jest.Mock;

  function creer(stats: Record<string, number> = {}) {
    getPlans = jest.fn().mockReturnValue(of({ results: [], count: 0 }));
    getPlanStats = jest.fn().mockReturnValue(of({ total: 0, par_statut: stats }));
    snackOpen = jest.fn();
    dialogOpen = jest.fn();
    TestBed.configureTestingModule({
      imports: [AdminPlansComponent, NoopAnimationsModule, TranslateModule.forRoot()],
      providers: [
        { provide: AdminService, useValue: {
          getPlans, getPlanStats, getOrganismes: jest.fn().mockReturnValue(of({ results: [] })) } },
        { provide: AuthService, useValue: {
          currentUser: signal({ id: 1 }), isSuperAdmin: signal(false),
          isAdminOrganisme: signal(true), hasGlobalAccess: signal(true) } },
        { provide: Router, useValue: { navigate: jest.fn() } },
      ],
    })
      .overrideProvider(MatSnackBar, { useValue: { open: snackOpen } })
      .overrideProvider(MatDialog, { useValue: { open: dialogOpen } });
    const fixture = TestBed.createComponent(AdminPlansComponent);
    fixture.detectChanges();
    return fixture.componentInstance;
  }

  it('le rédacteur général (accès global) a le sous-titre de tous les plans', () => {
    expect(gabarit).toMatch(/@if \(hasGlobalAccess\(\)\)\s*\{\s*\{\{ 'admin\.plans\.subtitle\.superAdmin'/);
  });

  it('le bouton qui ouvre « Gérer les utilisateurs du plan » porte ce nom', () => {
    expect(gabarit).toContain("'admin.plans.actions.manageUsers' | translate");
    expect(gabarit).not.toContain('admin.plans.actions.manageReferents');
  });

  it('le compteur « Validés » compte aussi les plans « Modifié »', () => {
    const c = creer({ valide: 3, modifie: 2, draft: 1 });
    expect(c.plansValides()).toBe(5);
  });

  it('le filtre « Validé » demande aussi les plans « Modifié »', () => {
    const c = creer();
    c.filters.statut.set(['valide']);
    c.loadPlans();
    expect(getPlans).toHaveBeenLastCalledWith(expect.objectContaining({ statuts: ['valide', 'modifie'] }));
    expect(getPlanStats).toHaveBeenLastCalledWith(expect.objectContaining({ statuts: ['valide', 'modifie'] }));
  });

  it('après « Gérer les sites », le message dit qu\'une validation a été demandée', () => {
    const c = creer();
    dialogOpen.mockReturnValue({ afterClosed: () => of({
      success: true, changed: true, hasPending: true, message: 'Demande de validation envoyée' }) });
    c.managePlanSites({ id: 1, nom: 'P', sites: [] } as never);
    expect(snackOpen).toHaveBeenCalledWith('Demande de validation envoyée', expect.anything(), expect.anything());
  });
});
