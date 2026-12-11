import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, Router, convertToParamMap } from '@angular/router';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateService } from '@ngx-translate/core';
import { EMPTY, of, throwError } from 'rxjs';

import { PlanSettingsComponent } from './plan-settings.component';
import { AdminService } from '../../core/services/admin.service';
import { AuthService } from '../../core/services/auth.service';
import { ArborescenceImportReport } from '../../core/models/admin.model';

/** #770 — étape « Correspondance avec Gestref » de l'import des actions. */
describe('PlanSettingsComponent — correspondance avec Gestref (#770)', () => {
  let admin: {
    validateActionsImport: jest.Mock;
    importActions: jest.Mock;
    getNomenclaturesByType: jest.Mock;
  };

  const rapport = (appariements: any[], can_import = false): ArborescenceImportReport => ({
    can_import, n_errors: can_import ? 0 : 1, n_warnings: 0, issues: [], summary: { actions: 2 },
    appariements, organisme_appariement: { id: 3, nom: 'CEN Test' },
  });

  function creer(): PlanSettingsComponent {
    admin = {
      validateActionsImport: jest.fn(),
      importActions: jest.fn().mockReturnValue(of({ created: {}, total: 2 })),
      getNomenclaturesByType: jest.fn().mockReturnValue(of([
        { id_nomenclature: 10, mnemonique: 'IP.2', cd_nomenclature: 'IP.2', label: 'Entretien' },
        { id_nomenclature: 11, mnemonique: 'CS.8.3', cd_nomenclature: 'CS.8.3', label: 'Végétation' },
      ])),
    };
    TestBed.configureTestingModule({
      providers: [
        { provide: ActivatedRoute, useValue: { snapshot: { paramMap: convertToParamMap({}) } } },
        { provide: Router, useValue: { navigate: jest.fn() } },
        { provide: AuthService, useValue: {} },
        { provide: AdminService, useValue: admin },
        { provide: MatDialog, useValue: {} },
        { provide: MatSnackBar, useValue: { open: jest.fn() } },
        { provide: TranslateService, useValue: { instant: (k: string) => k } },
      ],
    });
    const c = TestBed.runInInjectionContext(() => new PlanSettingsComponent());
    c.plan.set({ id_pg: 7, slug: 'plan' } as any);
    c.actionsFile.set(new File(['x'], 'actions.xlsx'));
    return c;
  }

  const valider = (c: PlanSettingsComponent) => (c as any).validateActionsImport(c.actionsFile());

  it('reprend les types déjà appariés pour l\'organisme et charge les types Gestref', () => {
    const c = creer();
    admin.validateActionsImport.mockReturnValue(of(rapport([
      { valeur: 'FAU-01', lignes: [2, 3], id_type_action: 10, type_action: 'IP.2 — Entretien', origine: 'enregistre' },
      { valeur: 'SUIVI VEG', lignes: [4], id_type_action: null, type_action: '', origine: '' },
    ])));
    valider(c);
    expect(c.appariementsChoisis()).toEqual({ 'FAU-01': 10, 'SUIVI VEG': null });
    expect(c.appariementsComplets()).toBe(false);
    expect(c.typesGestrefGroupes().flatMap(g => g.options).length).toBe(2);
  });

  it('revalide puis importe avec les correspondances choisies', () => {
    const c = creer();
    admin.validateActionsImport.mockReturnValueOnce(of(rapport([
      { valeur: 'SUIVI VEG', lignes: [4], id_type_action: null, type_action: '', origine: '' },
    ])));
    valider(c);
    c.choisirAppariement('SUIVI VEG', 11);
    expect(c.appariementsComplets()).toBe(true);
    expect(c.appariementsModifies()).toBe(true);

    admin.validateActionsImport.mockReturnValueOnce(of(rapport([
      { valeur: 'SUIVI VEG', lignes: [4], id_type_action: 11, type_action: 'CS.8.3 — Végétation', origine: 'saisi' },
    ], true)));
    c.appliquerAppariements();
    expect(admin.validateActionsImport).toHaveBeenLastCalledWith(7, expect.any(File), { 'SUIVI VEG': 11 });
    expect(c.appariementsModifies()).toBe(false);

    c.runActionsImport();
    expect(admin.importActions).toHaveBeenCalledWith(7, expect.any(File), { 'SUIVI VEG': 11 });
  });

  it('un nouveau fichier repart sans correspondance', () => {
    const c = creer();
    c.choisirAppariement('FAU-01', 10);
    c.clearActionsImport();
    expect(c.appariementsChoisis()).toEqual({});
  });
});

/** #907 — « Remplacer tout le contenu » refusé quand le plan porte du suivi. */
describe('PlanSettingsComponent — remplacement refusé par le suivi (#907)', () => {
  it('ouvre la fenêtre « du suivi est saisi » sur un 409 porte_du_suivi, sans message générique', () => {
    const refus = {
      status: 409,
      error: {
        code: 'porte_du_suivi',
        detail: 'L\'arborescence de ce plan ne peut pas être remplacée',
        elements: [{ type: 'action', libelle: 'Action PC-01', suivi: 'suivi saisi en 2025', ou: 'Suivis' }],
      },
    };
    const admin = { importArborescence: jest.fn().mockReturnValue(throwError(() => refus)) };
    const dialog = { open: jest.fn() };
    const snackBar = { open: jest.fn() };
    TestBed.configureTestingModule({
      providers: [
        { provide: ActivatedRoute, useValue: { snapshot: { paramMap: convertToParamMap({}) } } },
        { provide: Router, useValue: { navigate: jest.fn() } },
        { provide: AuthService, useValue: {} },
        { provide: AdminService, useValue: admin },
        { provide: MatDialog, useValue: dialog },
        { provide: MatSnackBar, useValue: snackBar },
        { provide: TranslateService, useValue: { instant: (k: string) => k } },
      ],
    });
    const c = TestBed.runInInjectionContext(() => new PlanSettingsComponent());

    (c as any)._doImport({ id_pg: 7, slug: 'plan' }, new File(['x'], 'arbo.xlsx'));

    expect(dialog.open).toHaveBeenCalledTimes(1);
    expect(dialog.open.mock.calls[0][1].data.elements).toHaveLength(1);
    expect(snackBar.open).not.toHaveBeenCalled();
    expect(c.importing()).toBe(false);
  });
});

/** #940 — Supprimer une version qui porte du suivi se confirme (intercepteur) ;
 *  annulée, la requête se termine sans valeur : la page ne reste pas bloquée. */
describe('PlanSettingsComponent — suppression annulée (#940)', () => {
  it('rend la main quand la confirmation de l\'effacement du suivi est annulée', () => {
    const navigate = jest.fn();
    TestBed.configureTestingModule({
      providers: [
        { provide: ActivatedRoute, useValue: { snapshot: { paramMap: convertToParamMap({}) } } },
        { provide: Router, useValue: { navigate } },
        { provide: AuthService, useValue: {} },
        { provide: AdminService, useValue: { deletePlanVersion: jest.fn().mockReturnValue(EMPTY) } },
        { provide: MatDialog, useValue: {} },
        { provide: MatSnackBar, useValue: { open: jest.fn() } },
        { provide: TranslateService, useValue: { instant: (k: string) => k } },
      ],
    });
    const c = TestBed.runInInjectionContext(() => new PlanSettingsComponent());
    c.plan.set({ id_pg: 7, slug: 'plan' } as any);

    (c as any).deleteCurrent();

    expect(c.deleting()).toBe(false);
    expect(navigate).not.toHaveBeenCalled();
  });
});
