import { TestBed } from '@angular/core/testing';
import { ActivatedRoute } from '@angular/router';
import { MatDialog } from '@angular/material/dialog';
import { TranslateService } from '@ngx-translate/core';
import { HttpErrorResponse } from '@angular/common/http';
import { of, throwError } from 'rxjs';

import { PlanPostesComponent } from './plan-postes.component';
import { AdminService } from '../../../core/services/admin.service';
import { AuthService } from '../../../core/services/auth.service';
import { RhService } from '../../../core/services/rh.service';

/** #870 — Page « Postes / RH / Financeurs » : totaux, libellés, suppression. */
describe('PlanPostesComponent (#870)', () => {
  let composant: PlanPostesComponent;
  let rh: { getPostesByPlan: jest.Mock; deletePoste: jest.Mock };

  const poste = (id: number, extra: Record<string, unknown> = {}) => ({
    id_poste: id, nombre: 1, organisme_nom: 'RNF', fonctions: [], ...extra,
  }) as any;

  beforeEach(() => {
    rh = {
      getPostesByPlan: jest.fn().mockReturnValue(of([poste(1, { nombre: 2 }), poste(2, { nombre: '3' })])),
      deletePoste: jest.fn().mockReturnValue(of(undefined)),
    };
    TestBed.configureTestingModule({
      providers: [
        { provide: ActivatedRoute, useValue: { paramMap: of({ get: () => 'plan-test' }) } },
        { provide: AdminService, useValue: { getPlanBySlug: () => of({ id_pg: 7, nom: 'Plan', peut_gerer: true }) } },
        { provide: AuthService, useValue: {} },
        { provide: RhService, useValue: rh },
        { provide: MatDialog, useValue: { open: jest.fn() } },
        { provide: TranslateService, useValue: { instant: (k: string, p?: any) => (p ? `${k}:${JSON.stringify(p)}` : k) } },
      ],
    });
    composant = TestBed.runInInjectionContext(() => new PlanPostesComponent());
    composant.ngOnInit();
  });

  it('charge les postes du plan et compte les personnes (décimaux DRF en chaîne)', () => {
    expect(rh.getPostesByPlan).toHaveBeenCalledWith(7);
    expect(composant.totalPostes()).toBe(2);
    expect(composant.totalPersonnes()).toBe(5);
    expect(composant.canManage()).toBe(true);
  });

  it('libellé d\'une fonction : quotité sans zéros inutiles, absente pour un poste combiné', () => {
    expect(composant.fonctionTagLabel({ fonction_libelle: 'Garde', pourcentage: '60.00' } as any)).toBe('Garde 60 %');
    expect(composant.fonctionTagLabel({ fonction_libelle: 'Garde', pourcentage: '33.50' } as any)).toBe('Garde 33.5 %');
    expect(composant.fonctionTagLabel({ fonction_libelle: 'Garde', pourcentage: null } as any)).toBe('Garde');
  });

  it('sous-titre : organisme, et nombre de personnes au-delà d\'une', () => {
    expect(composant.subtitleFor(poste(3))).toBe('RNF');
    expect(composant.subtitleFor(poste(4, { nombre: 3 }))).toBe('RNF · plans.postes.personnesCount:{"count":3}');
  });

  it('suppression confirmée : le poste disparaît de la liste', () => {
    jest.spyOn(window, 'confirm').mockReturnValue(true);
    composant.deletePoste(poste(1));
    expect(rh.deletePoste).toHaveBeenCalledWith(1);
    expect(composant.postes().map((p) => p.id_poste)).toEqual([2]);
  });

  it('suppression refusée (409, poste portant du suivi) : le motif s\'affiche, le poste reste', () => {
    jest.spyOn(window, 'confirm').mockReturnValue(true);
    rh.deletePoste.mockReturnValue(throwError(() => new HttpErrorResponse({
      status: 409, error: { detail: 'Ce poste porte du suivi.' } })));
    composant.deletePoste(poste(1));
    expect(composant.errorMessage()).toBe('Ce poste porte du suivi.');
    expect(composant.postes().length).toBe(2);
  });
});
