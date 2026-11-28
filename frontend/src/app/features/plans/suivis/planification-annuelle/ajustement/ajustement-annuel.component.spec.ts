import { CUSTOM_ELEMENTS_SCHEMA } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { ActivatedRoute, ParamMap, Router, convertToParamMap } from '@angular/router';
import { MatDialog, MatDialogRef, MAT_DIALOG_DATA } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateLoader, TranslateModule, TranslateService } from '@ngx-translate/core';
import { readFileSync } from 'fs';
import { join } from 'path';
import { BehaviorSubject, Observable, Subject, firstValueFrom, of, throwError } from 'rxjs';
// Format des nombres en français (« 1 500 € ») sans module ESM.
import '@angular/common/locales/global/fr';

import { AjustementAnnuelComponent } from './ajustement-annuel.component';
import { ReportAjustementDialogComponent } from '../report-dialog/report-ajustement-dialog.component';
import { HeaderComponent } from '../../../../../shared/components/header/header.component';
import { PlanSidebarComponent } from '../../../shared/plan-sidebar/plan-sidebar.component';
import { AdminService } from '../../../../../core/services/admin.service';
import { PlanificationAnnuelleService } from '../../../../../core/services/planification-annuelle.service';
import { DetailAnnuel, ResumeAnnuel } from '../../../../../core/models/planification-annuelle.model';

class FrLoader implements TranslateLoader {
  getTranslation(): Observable<any> {
    return of(JSON.parse(readFileSync(
      join(__dirname, '../../../../../../assets/i18n/fr.json'), 'utf8')));
  }
}

function resume(partiel: Partial<ResumeAnnuel> = {}): ResumeAnnuel {
  return {
    statut: 'planifiee', annee_report: null, report_de: null, mois: [],
    budget: '0.00', budget_fonctionnement: '0.00', budget_investissement: '0.00',
    jours: '0.00', jours_benevole: '0.00', financeurs: '0.00', ...partiel,
  };
}

/** Action « aucune ventilation » : 1 000 € et 5 j en avril-mai au plan de gestion. */
function detail(partiel: Partial<DetailAnnuel> = {}): DetailAnnuel {
  const pg = {
    statut: 'planifiee' as const, budget: '1000.00', periodicite_mensuelle: { '4': true, '5': true },
    organismes: [], rh_lignes: [{ id_poste: null, id_organisme: null, jours: '5.00', finance: true,
      categorie_depense: 'fonctionnement' as const }], financeurs: [], commentaire: '',
  };
  return {
    id_operation: 12, code: 'CS1', libelle: 'Suivi des prairies', annee: 2026, annees: [2025, 2026, 2027],
    reglages: {
      ventilation_mode: 'none', declinaison_par_poste: false, declinaison_par_type_cout: false,
      cout_salarial_auto: true, programmation_globale: false, temps_par_poste: false,
    },
    pg, pg_resume: resume({ budget: '1000.00', jours: '5.00', mois: [4, 5] }),
    pg_global: null, pg_global_resume: null,
    financeurs_pg: [{ id_financeur: 3, nom: 'Région', montant: '6000.00' }],
    ajustement: null, effectif: pg, effectif_resume: resume({ budget: '1000.00', jours: '5.00', mois: [4, 5] }),
    effectif_reglages: { declinaison_par_type_cout: false, cout_salarial_auto: true, declinaison_par_poste: false },
    diverge: false, reports_entrants: [], realise: { saisi: false, niveau: null }, fixe: false,
    peut_saisir: true,
    choix: { organismes: [], postes: [], financeurs: [{ id_financeur: 3, nom: 'Région' }] },
    ...partiel,
  };
}

describe('AjustementAnnuelComponent (#794)', () => {
  let fixture: ComponentFixture<AjustementAnnuelComponent>;
  let service: {
    detail: jest.Mock; tableau: jest.Mock; enregistrer: jest.Mock; revenirAuPlan: jest.Mock;
    convertir: jest.Mock;
  };
  let router: { navigate: jest.Mock };
  let dialog: { open: jest.Mock };

  async function rendre(d: DetailAnnuel) {
    service = {
      detail: jest.fn().mockReturnValue(of(d)),
      tableau: jest.fn().mockReturnValue(of({ actions: [{ id_operation: 12 }, { id_operation: 13 }] })),
      enregistrer: jest.fn().mockReturnValue(of(d)),
      revenirAuPlan: jest.fn().mockReturnValue(of(undefined)),
      convertir: jest.fn(),
    };
    router = { navigate: jest.fn() };
    dialog = { open: jest.fn().mockReturnValue({ afterClosed: () => of(true) }) };
    const params = convertToParamMap({ slug: 'plan-test', operation_id: '12', annee: '2026' });
    await TestBed.configureTestingModule({
      imports: [
        AjustementAnnuelComponent, NoopAnimationsModule,
        TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FrLoader } }),
      ],
      providers: [
        { provide: ActivatedRoute, useValue: { snapshot: { paramMap: params }, paramMap: of(params) } },
        { provide: Router, useValue: router },
        { provide: AdminService, useValue: { getPlanBySlug: () => of({ id_pg: 10, nom: 'Plan', statut: 'valide' }) } },
        { provide: PlanificationAnnuelleService, useValue: service },
        { provide: MatSnackBar, useValue: { open: jest.fn() } },
        { provide: MatDialog, useValue: dialog },
      ],
    })
      .overrideComponent(AjustementAnnuelComponent, {
        remove: { imports: [HeaderComponent, PlanSidebarComponent] },
        add: { schemas: [CUSTOM_ELEMENTS_SCHEMA] },
      })
      .compileComponents();
    await firstValueFrom(TestBed.inject(TranslateService).use('fr'));
    fixture = TestBed.createComponent(AjustementAnnuelComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  const texte = (el: Element | null) => (el?.textContent ?? '').replace(/\s+/g, ' ').trim();

  afterEach(() => TestBed.resetTestingModule());

  it('rappelle le plan de gestion et propose de saisir l\'ajusté', async () => {
    const el = await rendre(detail());
    expect(texte(el.querySelector('[data-testid="ajustement-synthese"]'))).toContain('1 000 € · 5 j');
    const budget = el.querySelector<HTMLInputElement>('[data-testid="champ-budget"]')!;
    expect(budget).not.toBeNull();
    expect(texte(el.querySelector('[data-testid="ajustement-temps"]'))).toContain('Temps de travail total');
  });

  it('le total ajusté suit la saisie', async () => {
    const el = await rendre(detail());
    fixture.componentInstance.contenu.budget = '1500';
    fixture.detectChanges();
    expect(texte(el.querySelector('[data-testid="ajustement-total"]'))).toContain('1 500 € · 5 j');
  });

  it('une année non prévue n\'a ni mois ni moyens à saisir', async () => {
    const el = await rendre(detail());
    fixture.componentInstance.choisirStatut('non_prevue');
    fixture.detectChanges();
    expect(el.querySelector('[data-testid="ajustement-mois"]')).toBeNull();
    expect(el.querySelector('[data-testid="ajustement-budget"]')).toBeNull();
  });

  it('enregistre sans les lignes vides et passe à l\'action suivante', async () => {
    await rendre(detail());
    const c = fixture.componentInstance;
    c.contenu.rh_lignes!.push({ id_poste: null, id_organisme: null, jours: null });
    c.ajouterFinanceur(3);
    c.contenu.financeurs![0].montant = '2500';
    c.enregistrer(true);
    const [op, annee, envoye] = service.enregistrer.mock.calls[0];
    expect([op, annee]).toEqual([12, 2026]);
    expect(envoye.rh_lignes).toHaveLength(1);
    expect(envoye.financeurs).toEqual([{ id_financeur: 3, montant: '2500' }]);
    expect(router.navigate).toHaveBeenCalledWith(['/plans', 'plan-test', 'planification-annuelle', 13, 2026]);
  });

  it('#855 — signale une saisie modifiée, et plus après son enregistrement', async () => {
    await rendre(detail());
    const c = fixture.componentInstance;
    expect(c.aDesModificationsNonEnregistrees()).toBe(false);
    c.contenu.budget = '1200';
    expect(c.aDesModificationsNonEnregistrees()).toBe(true);
    // « Enregistrer et passer à la suivante » : la garde de sortie ne doit rien demander.
    let modifieeAuDepart: boolean | undefined;
    router.navigate.mockImplementation(() => { modifieeAuDepart = c.aDesModificationsNonEnregistrees(); return Promise.resolve(true); });
    c.enregistrer(true);
    expect(router.navigate).toHaveBeenCalled();
    expect(modifieeAuDepart).toBe(false);
  });

  it('le report attend que la saisie soit enregistrée', async () => {
    const el = await rendre(detail());
    const bouton = () => el.querySelector<HTMLButtonElement>('[data-testid="ajustement-reporter"]')!;
    expect(bouton().disabled).toBe(false);
    fixture.componentInstance.contenu.budget = '1200';
    fixture.detectChanges();
    expect(bouton().disabled).toBe(true);
  });

  it('la synthèse date la programmation du plan de gestion (retour 13/11)', async () => {
    const el = await rendre(detail());
    expect(texte(el.querySelector('[data-testid="ajustement-synthese"]'))).toContain('Plan de gestion pour 2026');
  });

  it('le budget a sa ligne de total, plan de gestion et ajusté (retour 13/11)', async () => {
    const el = await rendre(detail());
    fixture.componentInstance.contenu.budget = '1500';
    fixture.detectChanges();
    const total = texte(el.querySelector('[data-testid="budget-total"]'));
    expect(total).toContain('1 000 €');
    expect(total).toContain('1 500 €');
  });

  it('une action revue s\'ouvre en lecture ; « Modifier » rouvre la saisie (retour 13/11)', async () => {
    const revue = {
      ...detail().effectif, id_ajustement_annuel: 5, date_revue: '2026-11-13T10:00:00Z',
      revue_par: 'Sophie', date_maj: '2026-11-13T10:00:00Z',
    };
    const el = await rendre(detail({ ajustement: revue }));
    const champ = () => el.querySelector<HTMLInputElement>('[data-testid="champ-budget"]')!;
    expect(champ().disabled).toBe(true);
    expect(el.querySelector('[data-testid="ajustement-enregistrer"]')).toBeNull();
    el.querySelector<HTMLButtonElement>('[data-testid="ajustement-modifier"]')!.click();
    fixture.detectChanges();
    await fixture.whenStable();
    expect(champ().disabled).toBe(false);
    expect(el.querySelector('[data-testid="ajustement-enregistrer"]')).not.toBeNull();
  });

  it('« Annuler les modifications » revient au plan de gestion (retour 13/11)', async () => {
    const revue = {
      ...detail().effectif, id_ajustement_annuel: 5, date_revue: '2026-11-13T10:00:00Z',
      revue_par: 'Sophie', date_maj: '2026-11-13T10:00:00Z',
    };
    const el = await rendre(detail({ ajustement: revue }));
    el.querySelector<HTMLButtonElement>('[data-testid="ajustement-revenir"]')!.click();
    expect(service.revenirAuPlan).toHaveBeenCalledWith(12, 2026);
  });

  it('cocher la déclinaison par type de coût réécrit la saisie (retour 13/11)', async () => {
    const el = await rendre(detail());
    service.convertir.mockReturnValue(of({
      contenu: { ...detail().effectif, budget: null, autre_cout: '1000.00', declinaison_par_type_cout: true },
      reglages: { declinaison_par_type_cout: true, cout_salarial_auto: true, declinaison_par_poste: false },
      resume: resume({ budget: '1000.00' }),
    }));
    fixture.componentInstance.changerReglage('declinaison_par_type_cout', true);
    fixture.detectChanges();
    const [op, annee, contenu, reglages] = service.convertir.mock.calls[0];
    expect([op, annee, contenu.budget, reglages]).toEqual([12, 2026, '1000.00', { declinaison_par_type_cout: true }]);
    expect(el.querySelector<HTMLInputElement>('[data-testid="champ-autre_cout"]')).not.toBeNull();
    expect(el.querySelector('[data-testid="champ-budget"]')).toBeNull();
  });

  describe('retour 17/11', () => {
    /** Action à coûts détaillés et temps par poste, coût salarial calculé :
     *  2 j × 200 € = 400 € de coût salarial au plan de gestion. */
    function detailParPoste(effectif: Record<string, unknown> = {}): DetailAnnuel {
      const pg = {
        statut: 'planifiee' as const, cout_stage: '300.00', periodicite_mensuelle: {},
        organismes: [], rh_lignes: [{ id_poste: 7, id_organisme: null, jours: '2.00', finance: true,
          categorie_depense: 'fonctionnement' as const }], financeurs: [], commentaire: '',
      };
      return detail({
        reglages: {
          ventilation_mode: 'none', declinaison_par_poste: true, declinaison_par_type_cout: true,
          cout_salarial_auto: true, programmation_globale: false, temps_par_poste: true,
        },
        pg, effectif: { ...pg, ...effectif },
        choix: {
          organismes: [], financeurs: [],
          postes: [{ id_poste: 7, libelle: 'Garde', id_organisme: null, cout_jour: '200.00', finance_par_defaut: true }],
        },
      });
    }

    const lignePg = (el: HTMLElement, libelle: string) => {
      const ligne = Array.from(el.querySelectorAll('[data-testid="ajustement-budget"] tbody tr'))
        .find(tr => texte(tr.querySelector('.col-libelle')) === libelle);
      return texte(ligne?.querySelector('.col-pg') ?? null);
    };

    it('décocher le coût salarial automatique ne change pas le coût salarial du plan de gestion', async () => {
      const el = await rendre(detailParPoste({ cout_salarial_auto: false, cout_salarial: '450.00' }));
      expect(el.querySelector('[data-testid="champ-cout_salarial"]')).not.toBeNull();
      // Le plan, lui, calcule toujours son coût salarial : 2 j × 200 €.
      expect(lignePg(el, 'Coût salarial')).toBe('400 €');
      expect(lignePg(el, 'Coût stage')).toBe('300 €');
    });

    it('budget par organisme : le rappel du plan de gestion garde son coût salarial calculé', async () => {
      const base = detailParPoste();
      const organismes = [{ id_organisme: 4, cout_stage: '300.00' }];
      const pg = { ...base.pg, cout_stage: null, organismes };
      const el = await rendre({
        ...base,
        reglages: { ...base.reglages, ventilation_mode: 'by_org_type_poste' },
        pg,
        effectif: { ...pg, cout_salarial_auto: false, organismes: [{ id_organisme: 4, cout_stage: '300.00', cout_salarial: '450.00' }] },
        choix: {
          organismes: [{ id_organisme: 4, nom: 'RNF' }], financeurs: [],
          postes: [{ id_poste: 7, libelle: 'Garde', id_organisme: 4, cout_jour: '200.00', finance_par_defaut: true }],
        },
      } as DetailAnnuel);
      const ligne = Array.from(el.querySelectorAll('[data-testid="ajustement-budget"] tbody tr'))
        .find(tr => texte(tr.querySelector('.col-libelle')) === 'Coût salarial')!;
      expect(ligne.querySelector('input')).not.toBeNull();
      expect(texte(ligne.querySelector('.pg'))).toBe('Plan : 400 €');
    });

    it('un coût détaillé pour la seule année n\'a pas de montant au plan de gestion', async () => {
      const el = await rendre(detail({
        effectif: { ...detail().pg, budget: null, autre_cout: '1000.00', declinaison_par_type_cout: true },
      }));
      expect(lignePg(el, 'Autres coûts')).toBe('—');
      expect(texte(el.querySelector('[data-testid="budget-total"] .col-pg'))).toBe('1 000 €');
    });

    it('cocher la déclinaison par poste retire le temps total ; la décocher aussitôt le rend', async () => {
      const el = await rendre(detail());
      const c = fixture.componentInstance;
      service.convertir.mockReturnValue(of({
        contenu: { ...detail().effectif, rh_lignes: [], declinaison_par_poste: true },
        reglages: { declinaison_par_type_cout: false, cout_salarial_auto: true, declinaison_par_poste: true },
        resume: resume({ budget: '1000.00' }),
      }));
      c.changerReglage('declinaison_par_poste', true);
      fixture.detectChanges();
      expect(texte(el.querySelector('[data-testid="ajustement-temps"] tbody'))).toBe('');
      expect(texte(el.querySelector('[data-testid="temps-total"]'))).toBe('Total5 j0 j');

      service.convertir.mockReturnValue(of({
        contenu: { ...detail().effectif, rh_lignes: [], declinaison_par_poste: null },
        reglages: { declinaison_par_type_cout: false, cout_salarial_auto: true, declinaison_par_poste: false },
        resume: resume({ budget: '1000.00' }),
      }));
      c.changerReglage('declinaison_par_poste', false);
      fixture.detectChanges();
      expect(c.contenu.rh_lignes).toEqual([expect.objectContaining({ id_poste: null, jours: '5.00' })]);
    });
  });

  it('consultation seule : rien ne se saisit', async () => {
    const el = await rendre(detail({ peut_saisir: false }));
    expect(el.querySelector('[data-testid="ajustement-lecture-seule"]')).not.toBeNull();
    expect(el.querySelector('[data-testid="ajustement-enregistrer"]')).toBeNull();
    expect(el.querySelector<HTMLInputElement>('[data-testid="champ-budget"]')!.disabled).toBe(true);
  });
});

describe('AjustementAnnuelComponent — navigation sur réseau lent (#857)', () => {
  let fixture: ComponentFixture<AjustementAnnuelComponent>;
  let reponses: Record<number, Subject<DetailAnnuel>>;
  let service: { detail: jest.Mock; tableau: jest.Mock; enregistrer: jest.Mock };
  let params: BehaviorSubject<ParamMap>;

  const route = (op: number) => convertToParamMap({ slug: 'plan-test', operation_id: String(op), annee: '2026' });

  beforeEach(async () => {
    reponses = {};
    service = {
      detail: jest.fn((op: number) => (reponses[op] = new Subject<DetailAnnuel>())),
      tableau: jest.fn().mockReturnValue(of({ actions: [{ id_operation: 12 }, { id_operation: 13 }, { id_operation: 14 }] })),
      enregistrer: jest.fn((op: number) => of(detail({ id_operation: op }))),
    };
    params = new BehaviorSubject<ParamMap>(route(12));
    await TestBed.configureTestingModule({
      imports: [
        AjustementAnnuelComponent, NoopAnimationsModule,
        TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FrLoader } }),
      ],
      providers: [
        { provide: ActivatedRoute, useValue: { snapshot: { paramMap: route(12) }, paramMap: params } },
        { provide: Router, useValue: { navigate: jest.fn() } },
        { provide: AdminService, useValue: { getPlanBySlug: () => of({ id_pg: 10, nom: 'Plan', statut: 'valide' }) } },
        { provide: PlanificationAnnuelleService, useValue: service },
        { provide: MatSnackBar, useValue: { open: jest.fn() } },
        { provide: MatDialog, useValue: { open: jest.fn() } },
      ],
    })
      .overrideComponent(AjustementAnnuelComponent, {
        remove: { imports: [HeaderComponent, PlanSidebarComponent] },
        add: { schemas: [CUSTOM_ELEMENTS_SCHEMA] },
      })
      .compileComponents();
    await firstValueFrom(TestBed.inject(TranslateService).use('fr'));
    fixture = TestBed.createComponent(AjustementAnnuelComponent);
    fixture.detectChanges();
    reponses[12].next(detail({ id_operation: 12 }));
    fixture.detectChanges();
  });

  afterEach(() => TestBed.resetTestingModule());

  it("pendant le chargement de l'action suivante, rien de l'action précédente ne s'enregistre", () => {
    const c = fixture.componentInstance;
    c.contenu.budget = '9999';
    params.next(route(13));            // « suivante » : l'adresse change avant la réponse
    fixture.detectChanges();

    c.enregistrer();

    expect(service.enregistrer).not.toHaveBeenCalled();
    expect(c.detail()).toBeNull();
  });

  it("des réponses reçues dans le désordre n'affichent pas une autre action que celle de l'adresse", () => {
    const c = fixture.componentInstance;
    params.next(route(13));
    params.next(route(14));
    reponses[14].next(detail({ id_operation: 14 }));
    reponses[13].next(detail({ id_operation: 13 }));   // arrive en dernier
    fixture.detectChanges();

    expect(c.detail()!.id_operation).toBe(14);
  });

  it("l'action enregistrée est celle affichée", () => {
    const c = fixture.componentInstance;
    c.enregistrer();
    expect(service.enregistrer.mock.calls[0][0]).toBe(12);
  });

  it('précédente / suivante sont grisées pendant un enregistrement', () => {
    const c = fixture.componentInstance;
    c.enregistrement.set(true);
    fixture.detectChanges();
    const boutons = Array.from(
      (fixture.nativeElement as HTMLElement).querySelectorAll<HTMLButtonElement>('.nav-voisines button'));
    expect(boutons.length).toBe(2);
    expect(boutons.every(b => b.disabled)).toBe(true);
  });
});

describe('ReportAjustementDialogComponent (#794)', () => {
  let component: ReportAjustementDialogComponent;
  let service: { reporter: jest.Mock };
  let ref: { close: jest.Mock };
  const apercu = {
    annee: 2026, annee_report: 2027, partiel: false, applique: false,
    annees: [], deplacements: [{ de: 2026, vers: 2027 }], abandonnees: [{ annee: 2028, resume: resume() }],
  };

  beforeEach(() => {
    service = { reporter: jest.fn().mockReturnValue(of(apercu)) };
    ref = { close: jest.fn() };
    TestBed.configureTestingModule({
      providers: [
        { provide: MAT_DIALOG_DATA, useValue: { operationId: 12, annee: 2026, annees: [2027, 2028], libelle: 'CS1' } },
        { provide: MatDialogRef, useValue: ref },
        { provide: PlanificationAnnuelleService, useValue: service },
        { provide: TranslateService, useValue: { instant: (k: string) => k } },
      ],
    });
    component = TestBed.runInInjectionContext(() => new ReportAjustementDialogComponent());
  });

  it('montre l\'aperçu sans rien écrire, puis confirme', () => {
    component.voirApercu();
    expect(service.reporter).toHaveBeenCalledWith(12, 2026, { annee_report: 2027, partiel: false, apercu: true });
    expect(component.apercu()).toBe(apercu);
    expect(component.anneesAbandonnees(apercu)).toBe('2028');
    component.confirmer();
    expect(service.reporter).toHaveBeenLastCalledWith(12, 2026, { annee_report: 2027, partiel: false, apercu: false });
    expect(ref.close).toHaveBeenCalledWith(apercu);
  });

  it('changer d\'année ou de type rend l\'aperçu périmé', () => {
    component.voirApercu();
    component.choixModifie();
    expect(component.apercu()).toBeNull();
  });

  it('affiche le refus du serveur', () => {
    service.reporter.mockReturnValue(throwError(() => ({ error: { detail: 'Déjà reportée', code: 'deja_reportee' } })));
    component.voirApercu();
    expect(component.erreur()).toBe('Déjà reportée');
    expect(ref.close).not.toHaveBeenCalled();
  });
});
