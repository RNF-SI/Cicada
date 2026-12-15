import { readFileSync } from 'fs';
import { join } from 'path';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { HttpClientTestingModule } from '@angular/common/http/testing';
import { HttpErrorResponse } from '@angular/common/http';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { ActivatedRoute, Router, convertToParamMap } from '@angular/router';
import { RouterTestingModule } from '@angular/router/testing';
import { MatDialog, MatDialogRef } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateModule, TranslateLoader, TranslateService } from '@ngx-translate/core';
import { EMPTY, Observable, of, throwError, Subject } from 'rxjs';

import { EnjeuxListComponent } from './enjeux-list.component';
import { EnjeuService } from '../../../../core/services/enjeu.service';
import { AdminService } from '../../../../core/services/admin.service';
import { ConfirmDialogComponent } from '../../../../shared/components/confirm-dialog/confirm-dialog.component';
import {
  DeleteFacteurDialogComponent, DeleteOperationDialogComponent, FacteurPorteeDialogComponent,
  PressionEnjeuxDialogComponent,
} from '../../../../shared/components/modals';
import {
  Enjeu, PlanEnjeuxResponse, FacteurInfluence, Pression,
  ObjectifLongTerme, NiveauExigence, Indicateur,
  ObjectifOperationnel, ResultatAttendu
} from '../../../../core/models/enjeu.model';

class FakeTranslateLoader implements TranslateLoader {
  getTranslation(_lang: string): Observable<any> {
    return of({
      enjeux: {
        types: { enjeu: 'Enjeu', fcr: 'FCR' },
        enjeuForm: {
          ecologique: 'Conservation du patrimoine naturel',
          socioEconomique: 'Socio-économique',
          habitat: 'Un/des habitat(s)',
          espece: 'Une/des espèce(s)',
          patrimoineGeologique: 'Du patrimoine géologique',
          fonctionnaliteEcosysteme: 'Fonctionnalité écosystème',
          autreEcologique: 'Autre',
          valeurPaysagere: 'Valeur paysagère',
          patrimoineCulturel: 'Patrimoine culturel',
          developpementDurable: 'Développement durable',
          usages: 'Usages',
          valeurAjoutee: 'Valeur ajoutée',
          autreSocioEco: 'Autre socio-éco',
        },
        accordion: {
          habitats: 'Habitats',
          especes: 'Espèces',
          processus: 'Processus',
        },
        facteurInfluence: {
          createSuccess: 'Facteur créé',
          updateSuccess: 'Facteur mis à jour',
          deleteTitle: 'Supprimer le facteur',
          deleteConfirm: 'Confirmer suppression ?',
          deleteSuccess: 'Facteur supprimé',
          fcrPressureNotMandatory: "Pour un FCR, aucune pression préalable n'est requise (sauf catégorie ancrage).",
        },
        pression: {
          createSuccess: 'Pression créée',
          updateSuccess: 'Pression mise à jour',
          deleteTitle: 'Supprimer la pression',
          deleteConfirm: 'Confirmer suppression ?',
          deleteSuccess: 'Pression supprimée',
        },
        olt: {
          createSuccess: 'OLT créé',
          updateSuccess: 'OLT mis à jour',
          deleteTitle: 'Supprimer l\'OLT',
          deleteConfirm: 'Confirmer suppression ?',
          deleteSuccess: 'OLT supprimé',
        },
        niveauExigence: {
          createSuccess: 'NE créé',
          updateSuccess: 'NE mis à jour',
          deleteTitle: 'Supprimer le NE',
          deleteConfirm: 'Confirmer suppression ?',
          deleteSuccess: 'NE supprimé',
        },
        indicateurs: {
          createSuccess: 'Indicateur créé',
          updateSuccess: 'Indicateur mis à jour',
          deleteConfirm: 'Confirmer suppression ?',
          deleteSuccess: 'Indicateur supprimé',
        },
        indicateur: {
          createSuccess: 'Indicateur créé',
        },
        metriques: {
          deleteSuccess: 'Métrique supprimée',
          partialError: 'Erreur partielle métriques',
        },
        oo: {
          createSuccess: 'OO créé',
          updateSuccess: 'OO mis à jour',
          deleteTitle: 'Supprimer l\'OO',
          deleteConfirm: 'Confirmer suppression ?',
          deleteSuccess: 'OO supprimé',
        },
        resultatAttendu: {
          createSuccess: 'RA créé',
          updateSuccess: 'RA mis à jour',
          deleteTitle: 'Supprimer le RA',
          deleteConfirm: 'Confirmer suppression ?',
          deleteSuccess: 'RA supprimé',
        },
        messages: {
          loadError: 'Erreur de chargement',
          createError: 'Erreur de création',
          updateError: 'Erreur de mise à jour',
          deleteError: 'Erreur de suppression',
        },
      },
      common: {
        actions: {
          delete: 'Supprimer',
          cancel: 'Annuler',
          close: 'Fermer',
        },
        loading: 'Chargement...',
      },
    });
  }
}

const mockEnjeu1: Enjeu = {
  id_enjeu: 1,
  id_pg: 10,
  id_categorie: 100,
  categorie_mnemonique: 'ENJEU',
  libelle: 'Protection zones humides',
  slug: 'protection-zones-humides',
  rang: 1,
  categorie_ecologique: true,
  habitat: true,
  espece: true,
  processus: false,
  patrimoine_geologique: false,
  geo_ex_situ: false,
  geo_in_situ: false,
  geo_documents: false,
  geo_autre: false,
  fonctionnalite_ecosysteme: false,
  autre_ecologique: false,
  valeur_paysagere: false,
  patrimoine_culturel: false,
  developpement_durable: false,
  usages: false,
  valeur_ajoutee: false,
  autre_socioeco: false,
  nb_facteurs_influence: 2,
  facteurs_influence: [
    {
      id_facteur_influence: 101, id_enjeu: 1, libelle: 'Urbanisation', date_ajout: '', date_maj: '',
      pressions: [
        {
          id_pression: 301, id_facteur_influence: 101, libelle: 'Pression Urbaine', date_ajout: '', date_maj: '',
          objectifs_operationnels: [
            {
              id_oo: 1001, pressions: [{id_pression: 301, libelle: 'Pression Urbaine'}], pression_ids: [301], libelle: 'OO Test', date_ajout: '', date_maj: '',
              resultats_attendus: [
                { id_ra: 1101, id_oo: 1001, libelle: 'RA Test', date_ajout: '', date_maj: '' }
              ]
            }
          ],
          nb_objectifs_operationnels: 1,
        }
      ],
      nb_pressions: 1,
    },
    {
      id_facteur_influence: 102, id_enjeu: 1, libelle: 'Agriculture', date_ajout: '', date_maj: '',
      pressions: [
        {
          id_pression: 302, id_facteur_influence: 102, libelle: 'Pression Agricole', date_ajout: '', date_maj: '',
          objectifs_operationnels: [],
          nb_objectifs_operationnels: 0,
        }
      ],
      nb_pressions: 1,
    },
  ],
  date_ajout: '2024-01-01T00:00:00Z',
  date_maj: '2024-01-15T00:00:00Z',
};

const mockEnjeu2: Enjeu = {
  id_enjeu: 3,
  id_pg: 10,
  id_categorie: 100,
  categorie_mnemonique: 'ENJEU',
  libelle: 'Biodiversité aquatique',
  slug: 'biodiversite-aquatique',
  rang: 2,
  categorie_ecologique: false,
  habitat: false,
  espece: true,
  processus: true,
  patrimoine_geologique: false,
  geo_ex_situ: false,
  geo_in_situ: false,
  geo_documents: false,
  geo_autre: false,
  fonctionnalite_ecosysteme: false,
  autre_ecologique: false,
  valeur_paysagere: false,
  patrimoine_culturel: false,
  developpement_durable: false,
  usages: false,
  valeur_ajoutee: false,
  autre_socioeco: false,
  date_ajout: '2024-02-01T00:00:00Z',
  date_maj: '2024-02-15T00:00:00Z',
};

const mockFcr: Enjeu = {
  id_enjeu: 2,
  id_pg: 10,
  id_categorie: 101,
  categorie_mnemonique: 'FCR',
  libelle: 'Connaissance scientifique',
  slug: 'connaissance-scientifique',
  categorie_fcr_label: 'Connaissance',
  habitat: false,
  espece: false,
  processus: false,
  patrimoine_geologique: false,
  geo_ex_situ: false,
  geo_in_situ: false,
  geo_documents: false,
  geo_autre: false,
  fonctionnalite_ecosysteme: false,
  autre_ecologique: false,
  valeur_paysagere: false,
  patrimoine_culturel: false,
  developpement_durable: false,
  usages: false,
  valeur_ajoutee: false,
  autre_socioeco: false,
  date_ajout: '2024-01-01T00:00:00Z',
  date_maj: '2024-01-01T00:00:00Z',
};

const mockPlanEnjeuxResponse: PlanEnjeuxResponse = {
  plan_id: 10,
  plan_nom: 'Plan Test',
  plan_slug: 'plan-test',
  enjeux: [mockEnjeu1, mockEnjeu2],
  fcr: [mockFcr],
  total_enjeux: 2,
  total_fcr: 1,
};

describe('EnjeuxListComponent', () => {
  let component: EnjeuxListComponent;
  let fixture: ComponentFixture<EnjeuxListComponent>;
  let router: Router;
  let translate: TranslateService;
  let mockSnackBarOpen: jest.SpyInstance;
  let mockDialogOpen: jest.SpyInstance;
  let mockEnjeuService: {
    [key: string]: jest.Mock;
    getPlanEnjeux: jest.Mock;
    deleteEnjeu: jest.Mock;
    createFacteurInfluence: jest.Mock;
    updateFacteurInfluence: jest.Mock;
    deleteFacteurInfluence: jest.Mock;
    createPression: jest.Mock;
    updatePression: jest.Mock;
    deletePression: jest.Mock;
    createObjectifLongTerme: jest.Mock;
    updateObjectifLongTerme: jest.Mock;
    deleteObjectifLongTerme: jest.Mock;
    createNiveauExigence: jest.Mock;
    updateNiveauExigence: jest.Mock;
    deleteNiveauExigence: jest.Mock;
    createIndicateur: jest.Mock;
    updateIndicateur: jest.Mock;
    deleteIndicateur: jest.Mock;
    createMetrique: jest.Mock;
    updateMetrique: jest.Mock;
    deleteMetrique: jest.Mock;
    createObjectifOperationnel: jest.Mock;
    updateObjectifOperationnel: jest.Mock;
    deleteObjectifOperationnel: jest.Mock;
    createResultatAttendu: jest.Mock;
    updateResultatAttendu: jest.Mock;
    deleteResultatAttendu: jest.Mock;
    deleteOperation: jest.Mock;
    removeMetriqueFromOperation: jest.Mock;
  };
  let mockAdminService: { getPlanBySlug: jest.Mock; getNomenclaturesByType: jest.Mock; getPlan: jest.Mock };
  let routeParamsSubject: Subject<any>;

  function setup(parentParams: Record<string, string> = { slug: 'plan-test' }, routeParams: Record<string, string> = {}): void {
    routeParamsSubject = new Subject<any>();

    mockEnjeuService = {
      getPlanEnjeux: jest.fn().mockReturnValue(of(mockPlanEnjeuxResponse)),
      deleteEnjeu: jest.fn().mockReturnValue(of(void 0)),
      // Facteurs
      createFacteurInfluence: jest.fn().mockReturnValue(of({ id_facteur_influence: 999, id_enjeu: 1, libelle: 'Nouveau', date_ajout: '', date_maj: '' })),
      updateFacteurInfluence: jest.fn().mockReturnValue(of({ id_facteur_influence: 101, id_enjeu: 1, libelle: 'Modifié', date_ajout: '', date_maj: '' })),
      deleteFacteurInfluence: jest.fn().mockReturnValue(of(void 0)),
      unlinkFacteurFromEnjeu: jest.fn().mockReturnValue(of(void 0)),
      unlinkPressionFromFacteur: jest.fn().mockReturnValue(of(void 0)),
      repartirPression: jest.fn().mockReturnValue(of({})),
      detacherFacteur: jest.fn().mockReturnValue(of({})),
      linkFacteurToEnjeu: jest.fn().mockReturnValue(of({})),
      copyFacteurToEnjeu: jest.fn().mockReturnValue(of({})),
      linkPressionToFacteur: jest.fn().mockReturnValue(of({})),
      linkNeToOlt: jest.fn().mockReturnValue(of({})),
      copyNeToOlt: jest.fn().mockReturnValue(of({})),
      unlinkNeFromOlt: jest.fn().mockReturnValue(of({})),
      copyPressionToFacteur: jest.fn().mockReturnValue(of({})),
      // Pressions
      createPression: jest.fn().mockReturnValue(of({ id_pression: 888, id_facteur_influence: 101, libelle: 'Nouvelle', date_ajout: '', date_maj: '' })),
      updatePression: jest.fn().mockReturnValue(of({ id_pression: 301, id_facteur_influence: 101, libelle: 'Modifiée', date_ajout: '', date_maj: '' })),
      deletePression: jest.fn().mockReturnValue(of(void 0)),
      // OLT
      createObjectifLongTerme: jest.fn().mockReturnValue(of({ id_olt: 502, id_enjeu: 1, libelle: 'Nouvel OLT', date_ajout: '', date_maj: '' })),
      updateObjectifLongTerme: jest.fn().mockReturnValue(of({ id_olt: 501, id_enjeu: 1, libelle: 'OLT modifié', date_ajout: '', date_maj: '' })),
      deleteObjectifLongTerme: jest.fn().mockReturnValue(of(void 0)),
      // Niveaux d'exigence
      createNiveauExigence: jest.fn().mockReturnValue(of({ id_ne: 702, id_olt: 501, libelle: 'Nouveau NE', date_ajout: '', date_maj: '' })),
      updateNiveauExigence: jest.fn().mockReturnValue(of({ id_ne: 701, id_olt: 501, libelle: 'NE modifié', date_ajout: '', date_maj: '' })),
      deleteNiveauExigence: jest.fn().mockReturnValue(of(void 0)),
      // Indicateurs
      createIndicateur: jest.fn().mockReturnValue(of({ id_indicateur: 802, id_ne: 701, nom_indicateur: 'Nouvel ind', est_standardise: false, date_ajout: '', date_maj: '' })),
      updateIndicateur: jest.fn().mockReturnValue(of({ id_indicateur: 801, id_ne: 701, nom_indicateur: 'Ind modifié', est_standardise: false, date_ajout: '', date_maj: '' })),
      deleteIndicateur: jest.fn().mockReturnValue(of(void 0)),
      // Métriques
      createMetrique: jest.fn().mockReturnValue(of({ id_metrique: 902, id_indicateur: 801, nom_metrique: 'Nouvelle met', date_ajout: '', date_maj: '' })),
      updateMetrique: jest.fn().mockReturnValue(of({ id_metrique: 901, id_indicateur: 801, nom_metrique: 'Met modifiée', date_ajout: '', date_maj: '' })),
      deleteMetrique: jest.fn().mockReturnValue(of(void 0)),
      // OO
      createObjectifOperationnel: jest.fn().mockReturnValue(of({ id_oo: 1002, id_pression: 301, libelle: 'Nouvel OO', date_ajout: '', date_maj: '' })),
      updateObjectifOperationnel: jest.fn().mockReturnValue(of({ id_oo: 1001, id_pression: 301, libelle: 'OO modifié', date_ajout: '', date_maj: '' })),
      deleteObjectifOperationnel: jest.fn().mockReturnValue(of(void 0)),
      // RA
      createResultatAttendu: jest.fn().mockReturnValue(of({ id_ra: 1102, id_oo: 1001, libelle: 'Nouveau RA', date_ajout: '', date_maj: '' })),
      updateResultatAttendu: jest.fn().mockReturnValue(of({ id_ra: 1101, id_oo: 1001, libelle: 'RA modifié', date_ajout: '', date_maj: '' })),
      deleteResultatAttendu: jest.fn().mockReturnValue(of(void 0)),
      // Opérations (#457)
      deleteOperation: jest.fn().mockReturnValue(of(void 0)),
      removeMetriqueFromOperation: jest.fn().mockReturnValue(of(void 0)),
      // Cache signal partagé (sidebar) — #228 retour 2026-05-12
      currentPlanEnjeux: jest.fn().mockReturnValue(null),
      updatePlanEnjeuxCache: jest.fn(),
    };
    mockAdminService = {
      getPlanBySlug: jest.fn().mockReturnValue(of({ id_pg: 10, nom: 'Plan Test', annee_debut: null, annee_fin: null })),
      getNomenclaturesByType: jest.fn().mockReturnValue(of([])),
      // #578 — la sidebar interroge getPlan pour évaluer le droit de gestion.
      getPlan: jest.fn().mockReturnValue(of({ referents: [] })),
    };

    const activatedRoute = {
      snapshot: {
        paramMap: {
          get: (key: string) => routeParams[key] || null,
        },
      },
      parent: {
        snapshot: {
          paramMap: {
            get: (key: string) => parentParams[key] || null,
          },
        },
      },
      params: routeParamsSubject.asObservable(),
      // #681 — le composant lit `?q=` (mot cherché à surligner).
      queryParamMap: of(convertToParamMap({})),
      fragment: of(null),
    };

    TestBed.configureTestingModule({
      imports: [
        EnjeuxListComponent,
        NoopAnimationsModule,
        HttpClientTestingModule,
        RouterTestingModule,
        TranslateModule.forRoot({
          loader: { provide: TranslateLoader, useClass: FakeTranslateLoader },
        }),
      ],
      providers: [
        { provide: ActivatedRoute, useValue: activatedRoute },
        { provide: EnjeuService, useValue: mockEnjeuService },
        { provide: AdminService, useValue: mockAdminService },
      ],
    }).compileComponents();

    router = TestBed.inject(Router);
    jest.spyOn(router, 'navigate').mockResolvedValue(true);
    mockSnackBarOpen = jest.spyOn(MatSnackBar.prototype, 'open').mockImplementation();
    translate = TestBed.inject(TranslateService);
    translate.use('fr');

    fixture = TestBed.createComponent(EnjeuxListComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  }

  afterEach(() => {
    mockSnackBarOpen?.mockRestore();
    mockDialogOpen?.mockRestore();
  });

  // =========================================================================
  // Initialization and signals
  // =========================================================================

  describe('initialization', () => {
    it('should create', () => {
      setup();
      expect(component).toBeTruthy();
    });

    it('should load planSlug from parent route', () => {
      setup();
      expect(component.planSlug()).toBe('plan-test');
    });

    it('should call loadPlanData on init', () => {
      setup();
      expect(mockAdminService.getPlanBySlug).toHaveBeenCalledWith('plan-test');
      expect(mockEnjeuService.getPlanEnjeux).toHaveBeenCalledWith(10, true);
    });

    it('should set isLoading false after data loaded', () => {
      setup();
      expect(component.isLoading()).toBe(false);
    });

    it('should set errorMessage if no planSlug', () => {
      setup({});
      expect(component.errorMessage()).toBe('Slug du plan non trouvé');
      expect(component.isLoading()).toBe(false);
    });

    it('should set selectedEnjeuSlug from route params', () => {
      setup();
      routeParamsSubject.next({ enjeuSlug: 'protection-zones-humides' });
      expect(component.selectedEnjeuSlug()).toBe('protection-zones-humides');
    });

    it('should clear selectedEnjeuSlug when no enjeuSlug in route', () => {
      setup();
      routeParamsSubject.next({ enjeuSlug: 'protection-zones-humides' });
      expect(component.selectedEnjeuSlug()).toBe('protection-zones-humides');
      routeParamsSubject.next({});
      expect(component.selectedEnjeuSlug()).toBeNull();
    });
  });

  // =========================================================================
  // Computed properties
  // =========================================================================

  describe('computed properties', () => {
    beforeEach(() => setup());

    it('should compute enjeux from planEnjeuxData', () => {
      expect(component.enjeux().length).toBe(2);
      expect(component.enjeux()[0].libelle).toBe('Protection zones humides');
    });

    it('should compute fcr from planEnjeuxData', () => {
      expect(component.fcr().length).toBe(1);
      expect(component.fcr()[0].libelle).toBe('Connaissance scientifique');
    });

    it('should compute totalCount', () => {
      expect(component.totalCount()).toBe(3); // 2 enjeux + 1 fcr
    });

    it('should compute hasData', () => {
      expect(component.hasData()).toBe(true);
    });

    it('should return empty arrays when no data', () => {
      component['planEnjeuxData'].set(null);
      expect(component.enjeux()).toEqual([]);
      expect(component.fcr()).toEqual([]);
      expect(component.totalCount()).toBe(0);
      expect(component.hasData()).toBe(false);
    });

    it('should find selectedEnjeu from enjeux list', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      expect(component.selectedEnjeu()?.libelle).toBe('Protection zones humides');
    });

    it('should find selectedEnjeu from fcr list', () => {
      component['selectedEnjeuSlug'].set('connaissance-scientifique');
      expect(component.selectedEnjeu()?.libelle).toBe('Connaissance scientifique');
    });

    it('should return null selectedEnjeu when no slug', () => {
      component['selectedEnjeuSlug'].set('enjeu-a');
      expect(component.selectedEnjeu()).toBeNull();
    });
  });

  // =========================================================================
  // OLT global numbering — auto + manuel (#229 / #442)
  // =========================================================================

  describe('oltGlobalRank — numérotation manuelle (#442)', () => {
    beforeEach(() => setup());

    /** Construit un plan à 2 enjeux, chacun avec des OLT donnés. */
    function setOlts(oltsEnjeu1: any[], oltsEnjeu2: any[] = []): void {
      const mk = (olts: any[]) => olts.map((o, i) => ({
        id_olt: o.id, libelle: `OLT ${o.id}`, id_enjeu: 1,
        ordre: i, numero_manuel: o.numero_manuel ?? null,
        date_ajout: '', date_maj: '',
      }));
      component.planEnjeuxData.set({
        ...mockPlanEnjeuxResponse,
        enjeux: [
          { ...mockEnjeu1, ordre: 0, objectifs_long_terme: mk(oltsEnjeu1) },
          { ...mockEnjeu2, ordre: 1, objectifs_long_terme: mk(oltsEnjeu2) },
        ],
        fcr: [],
      } as any);
    }

    it('numérote automatiquement 1..N dans l\'ordre des enjeux quand aucun numéro fixé', () => {
      setOlts([{ id: 10 }, { id: 11 }], [{ id: 20 }, { id: 21 }]);
      expect(component.getOltGlobalNumber(10)).toBe(1);
      expect(component.getOltGlobalNumber(11)).toBe(2);
      expect(component.getOltGlobalNumber(20)).toBe(3);
      expect(component.getOltGlobalNumber(21)).toBe(4);
    });

    it('respecte un numéro fixé manuellement et le maintient stable', () => {
      // OLT de l'enjeu 2 (id 20) fixé à 1 : il garde le numéro 1.
      setOlts([{ id: 10 }, { id: 11 }], [{ id: 20, numero_manuel: 1 }]);
      expect(component.getOltGlobalNumber(20)).toBe(1);
    });

    it('l\'auto-numérotation saute l\'indice occupé par un numéro fixé', () => {
      // id 20 fixé à 1 → les OLT auto (10, 11) sautent le 1 : 2 puis 3.
      setOlts([{ id: 10 }, { id: 11 }], [{ id: 20, numero_manuel: 1 }]);
      expect(component.getOltGlobalNumber(10)).toBe(2);
      expect(component.getOltGlobalNumber(11)).toBe(3);
      expect(component.getOltGlobalNumber(20)).toBe(1);
    });

    it('supporte plusieurs numéros fixés simultanément', () => {
      setOlts(
        [{ id: 10, numero_manuel: 3 }, { id: 11 }],
        [{ id: 20, numero_manuel: 1 }, { id: 21 }],
      );
      // Réservés : 1 et 3. Auto (11, 21) → 2 puis 4.
      expect(component.getOltGlobalNumber(10)).toBe(3);
      expect(component.getOltGlobalNumber(11)).toBe(2);
      expect(component.getOltGlobalNumber(20)).toBe(1);
      expect(component.getOltGlobalNumber(21)).toBe(4);
    });
  });

  // =========================================================================
  // OO numbering — auto + manuel (#526, décline #442)
  // =========================================================================

  describe('ooLocalRank — numérotation manuelle (#526)', () => {
    beforeEach(() => setup());

    /**
     * Prépare un FCR sélectionné dont les OO sont rattachés directement
     * (chemin `objectifs_operationnels`, sans pression). `selectedOos()` les
     * trie par `ordre`.
     */
    function setOos(oos: { id: number; numero_manuel?: number | null }[]): void {
      const mk = oos.map((o, i) => ({
        id_oo: o.id, libelle: `OO ${o.id}`, id_enjeu: mockFcr.id_enjeu,
        pressions: [], pression_ids: [], ordre: i,
        numero_manuel: o.numero_manuel ?? null,
        date_ajout: '', date_maj: '',
      }));
      component.planEnjeuxData.set({
        ...mockPlanEnjeuxResponse,
        fcr: [{ ...mockFcr, objectifs_operationnels: mk } as any],
      } as any);
      component['selectedEnjeuSlug'].set('connaissance-scientifique');
    }

    it('numérote automatiquement 1..N dans l\'ordre quand aucun numéro fixé', () => {
      setOos([{ id: 10 }, { id: 11 }, { id: 12 }]);
      expect(component.getOoNumber(10)).toBe(1);
      expect(component.getOoNumber(11)).toBe(2);
      expect(component.getOoNumber(12)).toBe(3);
    });

    it('respecte un numéro fixé manuellement et le maintient stable', () => {
      setOos([{ id: 10 }, { id: 11, numero_manuel: 1 }]);
      expect(component.getOoNumber(11)).toBe(1);
    });

    it('l\'auto-numérotation saute l\'indice occupé par un numéro fixé', () => {
      // id 11 fixé à 1 → les OO auto (10, 12) sautent le 1 : 2 puis 3.
      setOos([{ id: 10 }, { id: 11, numero_manuel: 1 }, { id: 12 }]);
      expect(component.getOoNumber(10)).toBe(2);
      expect(component.getOoNumber(11)).toBe(1);
      expect(component.getOoNumber(12)).toBe(3);
    });

    it('supporte plusieurs numéros fixés simultanément', () => {
      setOos([{ id: 10, numero_manuel: 3 }, { id: 11 }, { id: 12, numero_manuel: 1 }]);
      // Réservés : 1 et 3. Auto (11) → 2.
      expect(component.getOoNumber(10)).toBe(3);
      expect(component.getOoNumber(11)).toBe(2);
      expect(component.getOoNumber(12)).toBe(1);
    });
  });

  // =========================================================================
  // #731 — FCR : alerte tant qu'un OO n'est relié à aucune pression, dès que
  // le FCR a ses propres pressions.
  // =========================================================================
  describe('FCR — OO sans pression (#731)', () => {
    beforeEach(() => setup());

    const oo = (id: number, pressionIds: number[]) => ({
      id_oo: id, libelle: `OO ${id}`, id_enjeu: mockFcr.id_enjeu,
      pressions: pressionIds.map(p => ({ id_pression: p, libelle: `P ${p}` })),
      pression_ids: pressionIds, ordre: id, date_ajout: '', date_maj: '',
    });

    function fcr(avecPressions: boolean, oos: ReturnType<typeof oo>[]): void {
      const facteurs = avecPressions ? [{
        id_facteur_influence: 401, id_enjeu: mockFcr.id_enjeu, enjeu_ids: [mockFcr.id_enjeu],
        libelle: 'Facteur FCR', date_ajout: '', date_maj: '',
        pressions: [{ id_pression: 501, id_facteur_influence: 401, libelle: 'Pression FCR', date_ajout: '', date_maj: '' }],
      }] : [];
      component.planEnjeuxData.set({
        ...mockPlanEnjeuxResponse,
        fcr: [{ ...mockFcr, facteurs_influence: facteurs, objectifs_operationnels: oos } as any],
      } as any);
      component['selectedEnjeuSlug'].set('connaissance-scientifique');
      component.setActiveTab('operations');
      fixture.detectChanges();
    }

    const el = () => fixture.nativeElement as HTMLElement;

    it('nomme les OO reliés à aucune pression quand le FCR a des pressions', () => {
      fcr(true, [oo(10, []), oo(11, [501]), oo(12, [301])]);
      expect(component.fcrOosSansPression().map(o => o.id_oo)).toEqual([10]);
      const alerte = el().querySelector('[data-testid="fcr-oo-sans-pression"]');
      expect(alerte).toBeTruthy();
      expect(alerte!.textContent).toContain('OO 10');
      expect(alerte!.textContent).not.toContain('OO 11');
      // Repère sur l'OO concerné, et sur lui seul.
      expect(el().querySelectorAll('[data-testid="oo-sans-pression-badge"]').length).toBe(1);
      expect(el().querySelector('#oo-10 [data-testid="oo-sans-pression-badge"]')).toBeTruthy();
    });

    // Retour 21/10 : l'alerte reprenait l'encart d'état vide (600 px, icône en
    // pastille saumon). Elle est un bandeau pleine largeur, icône du kit.
    it('s\'affiche en bandeau d\'alerte, pas en encart d\'état vide', () => {
      fcr(true, [oo(10, [])]);
      const alerte = el().querySelector('[data-testid="fcr-oo-sans-pression"]')!;
      expect(alerte.classList).toContain('oo-alert-banner');
      expect(alerte.classList).not.toContain('info-block');
      expect(alerte.querySelector('.info-icon')).toBeNull();
      expect(alerte.querySelector('i.fi-rr-triangle-warning')).toBeTruthy();
    });

    it('un OO relié à une pression d\'un enjeu écologique (#474) compte comme relié', () => {
      fcr(true, [oo(12, [301])]);
      expect(component.fcrOosSansPression()).toEqual([]);
      expect(el().querySelector('[data-testid="fcr-oo-sans-pression"]')).toBeNull();
    });

    it('pas d\'alerte tant que le FCR n\'a aucune pression', () => {
      fcr(false, [oo(10, [])]);
      expect(component.fcrOosSansPression()).toEqual([]);
      expect(el().querySelector('[data-testid="fcr-oo-sans-pression"]')).toBeNull();
    });

    it('pas d\'alerte sur un enjeu (ses OO ont toujours une pression)', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      component.setActiveTab('operations');
      fixture.detectChanges();
      expect(component.fcrOosSansPression()).toEqual([]);
      expect(el().querySelector('[data-testid="fcr-oo-sans-pression"]')).toBeNull();
    });
  });

  // =========================================================================
  // Enjeu / FCR numbering — auto + manuel (#526, décline #442)
  // =========================================================================

  describe('getEnjeuDisplayNumber — numérotation manuelle Enjeu/FCR (#526)', () => {
    beforeEach(() => setup());

    /** Prépare des enjeux et FCR avec numéros fixés éventuels. */
    function setEnjeux(
      enjeux: { id: number; numero_manuel?: number | null }[],
      fcrs: { id: number; numero_manuel?: number | null }[] = [],
    ): void {
      const mkEnjeu = enjeux.map((e, i) => ({
        ...mockEnjeu1, id_enjeu: e.id, ordre: i,
        numero_manuel: e.numero_manuel ?? null,
      }));
      const mkFcr = fcrs.map((f, i) => ({
        ...mockFcr, id_enjeu: f.id, ordre: i,
        numero_manuel: f.numero_manuel ?? null,
      }));
      component.planEnjeuxData.set({
        ...mockPlanEnjeuxResponse,
        enjeux: mkEnjeu as any,
        fcr: mkFcr as any,
      } as any);
    }

    it('numérote automatiquement 1..N dans l\'ordre quand aucun numéro fixé', () => {
      setEnjeux([{ id: 10 }, { id: 11 }, { id: 12 }]);
      const list = component.enjeux();
      expect(component.getEnjeuDisplayNumber(list[0], false, 0)).toBe(1);
      expect(component.getEnjeuDisplayNumber(list[1], false, 1)).toBe(2);
      expect(component.getEnjeuDisplayNumber(list[2], false, 2)).toBe(3);
    });

    it('respecte un numéro fixé et fait sauter l\'indice aux autres', () => {
      setEnjeux([{ id: 10 }, { id: 11, numero_manuel: 1 }, { id: 12 }]);
      const byId = (id: number) => component.enjeux().find(e => e.id_enjeu === id)!;
      expect(component.getEnjeuDisplayNumber(byId(11), false, 1)).toBe(1);
      expect(component.getEnjeuDisplayNumber(byId(10), false, 0)).toBe(2);
      expect(component.getEnjeuDisplayNumber(byId(12), false, 2)).toBe(3);
    });

    it('numérote les FCR indépendamment des enjeux', () => {
      setEnjeux([{ id: 10 }, { id: 11 }], [{ id: 20 }, { id: 21, numero_manuel: 1 }]);
      const enjeuById = (id: number) => component.enjeux().find(e => e.id_enjeu === id)!;
      const fcrById = (id: number) => component.fcr().find(e => e.id_enjeu === id)!;
      // Enjeux : 1, 2 (liste propre)
      expect(component.getEnjeuDisplayNumber(enjeuById(10), false, 0)).toBe(1);
      expect(component.getEnjeuDisplayNumber(enjeuById(11), false, 1)).toBe(2);
      // FCR : 21 fixé à 1, 20 auto saute à 2 (liste FCR propre)
      expect(component.getEnjeuDisplayNumber(fcrById(21), true, 1)).toBe(1);
      expect(component.getEnjeuDisplayNumber(fcrById(20), true, 0)).toBe(2);
    });
  });

  // =========================================================================
  // Detail computed properties
  // =========================================================================

  describe('detail computed properties', () => {
    beforeEach(() => setup());

    it('should compute isSelectedFcr', () => {
      component['selectedEnjeuSlug'].set('connaissance-scientifique');
      expect(component.isSelectedFcr()).toBe(true);

      component['selectedEnjeuSlug'].set('protection-zones-humides');
      expect(component.isSelectedFcr()).toBe(false);
    });

    it('should compute selectedCategoryLabel for ecologique', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      const label = component.selectedCategoryLabel();
      expect(label).toBe('Conservation du patrimoine naturel');
    });

    it('should compute selectedCategoryLabel for socio-economique', () => {
      component['selectedEnjeuSlug'].set('biodiversite-aquatique');
      const label = component.selectedCategoryLabel();
      expect(label).toBe('Socio-économique');
    });

    it('should compute selectedTypeLabels', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      const labels = component.selectedTypeLabels();
      expect(labels).toContain('Un/des habitat(s)');
      expect(labels).toContain('Une/des espèce(s)');
      expect(labels).not.toContain('Processus');
    });

    it('should compute selectedHasTaxons', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      expect(component.selectedHasTaxons()).toBe(false);
    });

    it('should compute selectedDisplayIndex for enjeu', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      expect(component.selectedDisplayIndex()).toBe(1);

      component['selectedEnjeuSlug'].set('biodiversite-aquatique');
      expect(component.selectedDisplayIndex()).toBe(2);
    });

    it('should compute selectedDisplayIndex for fcr', () => {
      component['selectedEnjeuSlug'].set('connaissance-scientifique');
      expect(component.selectedDisplayIndex()).toBe(1);
    });

    it('should return 0 for selectedDisplayIndex when no selection', () => {
      component['selectedEnjeuSlug'].set(null);
      expect(component.selectedDisplayIndex()).toBe(0);
    });

    it('should compute selectedFcrCategoryLabel', () => {
      component['selectedEnjeuSlug'].set('connaissance-scientifique');
      expect(component.selectedFcrCategoryLabel()).toBe('Connaissance');
    });

    // #492 — La note « pression non obligatoire » est identique pour TOUS les FCR
    // (y compris hors ancrage) et mentionne toujours « (sauf catégorie ancrage) ».
    it('should always mention "(sauf catégorie ancrage)" in the FCR pressure note', () => {
      const translate = TestBed.inject(TranslateService);
      const note = translate.instant('enjeux.facteurInfluence.fcrPressureNotMandatory');
      expect(note).toContain('aucune pression préalable');
      expect(note).toContain('(sauf catégorie ancrage)');
      // Plus de variante conditionnelle par catégorie.
      expect((component as any).selectedFcrIsAncrage).toBeUndefined();
    });
  });

  // =========================================================================
  // #474 — pressions proposées au rattachement d'un OO de FCR
  // =========================================================================

  describe('ecologicalPressionGroups (#474)', () => {
    beforeEach(() => setup());

    it('lists ecological enjeux pressions grouped by « enjeu › facteur »', () => {
      component['selectedEnjeuSlug'].set('connaissance-scientifique'); // FCR sans pression propre
      const groups = component.ecologicalPressionGroups();
      const labels = groups.map(g => g.label);
      expect(labels).toContain('Protection zones humides › Urbanisation');
      expect(labels).toContain('Protection zones humides › Agriculture');
      // Les pressions écologiques sont bien exposées
      expect(groups.flatMap(g => g.pressions.map(p => p.id_pression))).toEqual(
        expect.arrayContaining([301, 302]),
      );
    });

    it('inclut les pressions propres au FCR sélectionné ET les met en premier', () => {
      // FCR portant sa propre pression (retour test 02/07/2026)
      const fcrWithPression: Enjeu = {
        ...mockFcr,
        facteurs_influence: [
          {
            id_facteur_influence: 201, id_enjeu: mockFcr.id_enjeu, libelle: 'Moyens humains', date_ajout: '', date_maj: '',
            pressions: [
              { id_pression: 401, id_facteur_influence: 201, libelle: 'Pression FCR', date_ajout: '', date_maj: '', objectifs_operationnels: [], nb_objectifs_operationnels: 0 },
            ],
            nb_pressions: 1,
          },
        ],
      };
      component.planEnjeuxData.set({ ...mockPlanEnjeuxResponse, fcr: [fcrWithPression] });
      component['selectedEnjeuSlug'].set('connaissance-scientifique');

      const groups = component.ecologicalPressionGroups();
      // La pression propre du FCR apparaît…
      const fcrGroup = groups.find(g => g.pressions.some(p => p.id_pression === 401));
      expect(fcrGroup).toBeDefined();
      expect(fcrGroup!.label).toBe('Connaissance scientifique › Moyens humains');
      // …et en PREMIER (avant les pressions des enjeux écologiques).
      expect(groups[0].pressions[0].id_pression).toBe(401);
      // Les pressions écologiques suivent toujours.
      expect(groups.flatMap(g => g.pressions.map(p => p.id_pression))).toEqual(
        expect.arrayContaining([401, 301, 302]),
      );
    });

    it('n\'ajoute pas les pressions du FCR quand un enjeu écologique est sélectionné', () => {
      const fcrWithPression: Enjeu = {
        ...mockFcr,
        facteurs_influence: [
          {
            id_facteur_influence: 201, id_enjeu: mockFcr.id_enjeu, libelle: 'Moyens humains', date_ajout: '', date_maj: '',
            pressions: [
              { id_pression: 401, id_facteur_influence: 201, libelle: 'Pression FCR', date_ajout: '', date_maj: '', objectifs_operationnels: [], nb_objectifs_operationnels: 0 },
            ],
            nb_pressions: 1,
          },
        ],
      };
      component.planEnjeuxData.set({ ...mockPlanEnjeuxResponse, fcr: [fcrWithPression] });
      component['selectedEnjeuSlug'].set('protection-zones-humides'); // enjeu écologique, pas FCR

      const groups = component.ecologicalPressionGroups();
      expect(groups.flatMap(g => g.pressions.map(p => p.id_pression))).not.toContain(401);
    });
  });

  // =========================================================================
  // Navigation
  // =========================================================================

  describe('navigation', () => {
    beforeEach(() => setup());

    it('should navigate to new enjeu', () => {
      component.navigateToNewEnjeu();
      expect(router.navigate).toHaveBeenCalledWith(['/plans', 'plan-test', 'enjeux', 'nouveau']);
    });

    it('should navigate to new FCR', () => {
      component.navigateToNewFcr();
      expect(router.navigate).toHaveBeenCalledWith(['/plans', 'plan-test', 'enjeux', 'fcr', 'nouveau']);
    });

    it('should navigate to edit enjeu', () => {
      component.navigateToEdit(mockEnjeu1);
      expect(router.navigate).toHaveBeenCalledWith(['/plans', 'plan-test', 'enjeux', 'protection-zones-humides', 'modifier']);
    });

    it('should navigate to edit FCR', () => {
      component.navigateToEdit(mockFcr);
      expect(router.navigate).toHaveBeenCalledWith(['/plans', 'plan-test', 'enjeux', 'fcr', 2, 'modifier']);
    });

    it('should navigate to enjeu detail', () => {
      component.navigateToEnjeuDetail(mockEnjeu1);
      expect(router.navigate).toHaveBeenCalledWith(['/plans', 'plan-test', 'enjeux', 'protection-zones-humides']);
    });

    it('should carry the current tab when editing an action so the user returns to it, not the OO tab (#576)', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      component.setActiveTab('olt');
      component.navigateToEditOperation(2445);
      expect(router.navigate).toHaveBeenCalledWith(
        ['/plans', 'plan-test', 'enjeux', 'operations', 2445, 'modifier'],
        { queryParams: { returnTab: 'olt', returnEnjeu: 'protection-zones-humides' } }
      );
    });

    it('should open the action fiche (not the form) in a new tab (#494, #455)', () => {
      const openSpy = jest.spyOn(window, 'open').mockReturnValue(null);
      component.navigateToViewOperation(2445);
      expect(openSpy).toHaveBeenCalledTimes(1);
      const [url, target] = openSpy.mock.calls[0];
      expect(url).toContain('/plans/plan-test/enjeux/operations/2445/fiche');
      expect(target).toBe('_blank');
      openSpy.mockRestore();
    });
  });

  // =========================================================================
  // Tab and expand/collapse
  // =========================================================================

  describe('tabs and expand/collapse', () => {
    beforeEach(() => setup());

    it('should set active tab', () => {
      component.setActiveTab('olt');
      expect(component.activeTab()).toBe('olt');
      component.setActiveTab('operations');
      expect(component.activeTab()).toBe('operations');
    });

    it('should toggle enjeu detail expanded', () => {
      expect(component.enjeuDetailExpanded()).toBe(true);
      component.toggleEnjeuDetail();
      expect(component.enjeuDetailExpanded()).toBe(false);
    });

    // #481 — Rappel de l'ordre de saisie fusionné dans l'unique note d'aide,
    // en haut des onglets « Vision à long terme » et « Stratégie opérationnelle »
    // (pas dans le formulaire d'action).
    it('should show the saisie-order line in a single help note on the OLT and operations tabs', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');

      component.setActiveTab('olt');
      fixture.detectChanges();
      const el = fixture.nativeElement as HTMLElement;
      // Une seule note d'aide, contenant le rappel de l'ordre de saisie.
      expect(el.querySelectorAll('.olt-content .olt-info-note').length).toBe(1);
      expect(el.querySelector('.olt-content .olt-info-note .saisie-order-line')).toBeTruthy();

      component.setActiveTab('operations');
      fixture.detectChanges();
      expect(el.querySelectorAll('.oo-content .olt-info-note').length).toBe(1);
      expect(el.querySelector('.oo-content .olt-info-note .saisie-order-line')).toBeTruthy();
    });

    // #729 — dans le détail d'un enjeu, la carte de l'enjeu n'a pas d'œil :
    // il menait à la page déjà affichée. Seul le chevron de repli reste.
    it('should not show a view (eye) button on the enjeu detail card', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      component.setActiveTab('detail');
      fixture.detectChanges();
      const el = fixture.nativeElement as HTMLElement;
      const actions = el.querySelector('.enjeu-detail-card .card-section-actions');
      expect(actions).toBeTruthy();
      expect(actions!.querySelector('.fi-rr-eye')).toBeNull();
      expect(actions!.querySelector('.fi-rr-angle-small-up, .fi-rr-angle-small-down')).toBeTruthy();
    });

    it('should toggle FCR expanded', () => {
      expect(component.isFcrExpanded(2)).toBe(false);
      component.toggleFcr(2);
      expect(component.isFcrExpanded(2)).toBe(true);
      component.toggleFcr(2);
      expect(component.isFcrExpanded(2)).toBe(false);
    });
  });

  // =========================================================================
  // #531 — retour depuis la fiche action vers la position dans l'architecture
  // =========================================================================

  describe('expandAndScrollToOperation — position de l\'action (#531)', () => {
    beforeEach(() => setup());

    /** Injecte une chaîne OO → RA → indicateur → métrique → opération(555). */
    function seedOperationUnderOo(): void {
      const enjeu = JSON.parse(JSON.stringify(mockEnjeu1));
      enjeu.facteurs_influence[0].pressions[0].objectifs_operationnels[0]
        .resultats_attendus[0].indicateurs = [
          { id_indicateur: 8801, metriques: [{ id_metrique: 9901, operations: [{ id_operation: 555 }] }] },
        ];
      component.planEnjeuxData.set({ ...mockPlanEnjeuxResponse, enjeux: [enjeu] });
      component['selectedEnjeuSlug'].set('protection-zones-humides');
    }

    it('ouvre l\'onglet operations et déplie la chaîne OO → indicateur → action', () => {
      seedOperationUnderOo();
      component['pendingScrollToOperation'].set(555);

      component['expandAndScrollToOperation']();

      // Régression #531 : l'onglet « operations » doit être forcé (sinon le nœud
      // n'est pas rendu et le scroll échoue), et toute la chaîne parente dépliée.
      expect(component.activeTab()).toBe('operations');
      expect(component.expandedOoIds().has(1001)).toBe(true);
      expect(component.expandedOoIndicateurIds().has(8801)).toBe(true);
      expect(component.expandedOoOperationIds().has(555)).toBe(true);
    });
  });

  describe('pastille « métrique associée » : aller à la métrique', () => {
    beforeEach(() => {
      setup();
      // Le défilement attend le rendu par minuterie : inutile ici.
      jest.useFakeTimers();
      (router.navigate as jest.Mock).mockClear();
    });
    afterEach(() => jest.useRealTimers());

    /** Métrique 9901 sous l'enjeu affiché (OO → RA), 9902 sous un autre enjeu (OLT → NE). */
    function semer(): void {
      const affiche = JSON.parse(JSON.stringify(mockEnjeu1));
      affiche.facteurs_influence[0].pressions[0].objectifs_operationnels[0]
        .resultats_attendus[0].indicateurs = [
          { id_indicateur: 8801, metriques: [{ id_metrique: 9901 }] },
        ];
      const autre = JSON.parse(JSON.stringify(mockEnjeu2));
      autre.objectifs_long_terme = [{
        id_olt: 601,
        niveaux_exigence: [{
          id_ne: 771,
          indicateurs: [{ id_indicateur: 8802, metriques: [{ id_metrique: 9902 }] }],
        }],
      }];
      component.planEnjeuxData.set({ ...mockPlanEnjeuxResponse, enjeux: [affiche, autre] });
      component['selectedEnjeuSlug'].set('protection-zones-humides');
    }

    it('situe chaque métrique : enjeu affiché, autre enjeu, ou introuvable', () => {
      semer();

      expect(component.emplacementMetrique(9901)).toEqual({
        slug: 'protection-zones-humides', libelle: 'Protection zones humides', ailleurs: false,
      });
      expect(component.emplacementMetrique(9902)).toEqual({
        slug: 'biodiversite-aquatique', libelle: 'Biodiversité aquatique', ailleurs: true,
      });
      expect(component.emplacementMetrique(12345)).toBeNull();
    });

    it('dans l\'enjeu affiché : déplie les parents sans changer de page', () => {
      semer();
      component.expandedRaIds.set(new Set());

      component.allerAMetrique(9901);

      expect(router.navigate).not.toHaveBeenCalled();
      expect(component.activeTab()).toBe('operations');
      expect(component.expandedOoIds().has(1001)).toBe(true);
      expect(component.expandedRaIds().has(1101)).toBe(true);
      expect(component.expandedOoIndicateurIds().has(8801)).toBe(true);
    });

    it('dans un autre enjeu : ouvre cet enjeu, puis déplie jusqu\'à la métrique', async () => {
      semer();
      component.collapsedNeIds.set(new Set([771]));
      (router.navigate as jest.Mock).mockImplementation(() => {
        // La route fait de l'enjeu visé l'enjeu affiché.
        component['selectedEnjeuSlug'].set('biodiversite-aquatique');
        return Promise.resolve(true);
      });

      component.allerAMetrique(9902);
      // Rien n'est déplié avant que la page de l'enjeu soit ouverte.
      expect(component.expandedOltIds().has(601)).toBe(false);
      await Promise.resolve();

      expect(router.navigate).toHaveBeenCalledWith(['/plans', 'plan-test', 'enjeux', 'biodiversite-aquatique']);
      expect(component.activeTab()).toBe('olt');
      expect(component.expandedOltIds().has(601)).toBe(true);
      expect(component.collapsedNeIds().has(771)).toBe(false);
      expect(component.expandedIndicateurIds().has(8802)).toBe(true);
    });

    it('navigation refusée : aucune ancre ne reste en attente', async () => {
      semer();
      (router.navigate as jest.Mock).mockResolvedValue(false);

      component.allerAMetrique(9902);
      await Promise.resolve();

      expect(component.pendingScrollToAnchor()).toBeNull();
      expect(component.expandedOltIds().has(601)).toBe(false);
    });
  });

  describe('enregistrement des métriques : suppression qui efface du suivi (#919)', () => {
    beforeEach(() => setup());

    const metrique = (id: number, extra: object = {}): any => ({
      id_metrique: id, nom_metrique: `Métrique ${id}`, type_metrique: null, unite: '',
      etat_reference: '', scores: {}, ...extra,
    });

    it('suppression non confirmée : la métrique est gardée, le reste est enregistré, sans message de refus', (done) => {
      // La fenêtre de confirmation, annulée, termine l'appel sans réponse ni erreur.
      mockEnjeuService.deleteMetrique = jest.fn().mockReturnValue(EMPTY);
      mockEnjeuService.updateMetrique = jest.fn().mockReturnValue(of({ id_metrique: 2 }));
      const gardee = metrique(1, { _deleted: true });
      const modifiee = metrique(2);

      component['enregistrerMetriques'](800, [gardee, modifiee]).subscribe((bilan: any) => {
        expect(mockEnjeuService.updateMetrique).toHaveBeenCalled();
        expect(gardee._deleted).toBe(false);
        expect(bilan.supprimees.size).toBe(0);
        expect(bilan.echecs).toEqual([]);
        expect(bilan.refusSuppression).toBeUndefined();
        done();
      });
    });

    it('suppression confirmée : la métrique part', (done) => {
      mockEnjeuService.deleteMetrique = jest.fn().mockReturnValue(of(null));
      const supprimee = metrique(1, { _deleted: true });

      component['enregistrerMetriques'](800, [supprimee]).subscribe((bilan: any) => {
        expect(bilan.supprimees.has(supprimee)).toBe(true);
        expect(bilan.echecs).toEqual([]);
        done();
      });
    });
  });

  // =========================================================================
  // Delete enjeu
  // =========================================================================

  describe('delete enjeu', () => {
    beforeEach(() => setup());

    it('should call deleteEnjeu and reload on success', () => {
      const mockDialogRef = { afterClosed: () => of(true) } as MatDialogRef<any>;
      jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      const callsBefore = mockEnjeuService.getPlanEnjeux.mock.calls.length;
      component.onEnjeuDelete(mockEnjeu1);
      expect(mockEnjeuService.deleteEnjeu).toHaveBeenCalledWith(1);
      // loadPlanData is called again after delete
      expect(mockEnjeuService.getPlanEnjeux.mock.calls.length).toBeGreaterThan(callsBefore);
    });

    it('should navigate back to list if deleted enjeu was selected', () => {
      const mockDialogRef = { afterClosed: () => of(true) } as MatDialogRef<any>;
      jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      component.onEnjeuDelete(mockEnjeu1);
      expect(router.navigate).toHaveBeenCalledWith(['/plans', 'plan-test', 'enjeux']);
    });

    it('signale en message court delete error (#860)', () => {
      const mockDialogRef = { afterClosed: () => of(true) } as MatDialogRef<any>;
      jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      mockEnjeuService.deleteEnjeu.mockReturnValue(throwError(() => new Error('fail')));
      component.onEnjeuDelete(mockEnjeu1);
      // #860 — l'échec d'une écriture ne remplace plus l'arborescence : message court.
      expect(component.errorMessage()).toBeNull();
      expect(mockSnackBarOpen).toHaveBeenCalled();
    });
  });

  // =========================================================================
  // Suppression d'une action / retrait du lien métrique (#457)
  // =========================================================================

  describe('deleteOperation — choix suppression / retrait lien (#457)', () => {
    beforeEach(() => setup());

    const opMultiMetriques = (): any => ({
      id_operation: 42,
      libelle: 'Action multi',
      metriques: [
        { id_metrique: 11, nom_metrique: 'Métrique A', indicateur_type: 'ETAT' },
        { id_metrique: 22, nom_metrique: 'Métrique B', indicateur_type: 'PRESSION' },
      ],
    });

    const opSingleMetrique = (): any => ({
      id_operation: 43,
      libelle: 'Action simple',
      metriques: [
        { id_metrique: 11, nom_metrique: 'Métrique A', indicateur_type: 'ETAT' },
      ],
    });

    it('ouvre le dialogue de choix quand l\'action est liée à plusieurs métriques', () => {
      const mockDialogRef = { afterClosed: () => of({ action: 'cancel' }) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteOperation(opMultiMetriques());
      expect(mockDialogOpen).toHaveBeenCalledWith(DeleteOperationDialogComponent, expect.anything());
      expect(mockEnjeuService.deleteOperation).not.toHaveBeenCalled();
      expect(mockEnjeuService.removeMetriqueFromOperation).not.toHaveBeenCalled();
    });

    it('supprime l\'action entièrement quand le choix est « delete »', () => {
      const mockDialogRef = { afterClosed: () => of({ action: 'delete' }) } as MatDialogRef<any>;
      jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteOperation(opMultiMetriques());
      expect(mockEnjeuService.deleteOperation).toHaveBeenCalledWith(42);
      expect(mockEnjeuService.removeMetriqueFromOperation).not.toHaveBeenCalled();
    });

    it('retire seulement le lien quand le choix est « unlink »', () => {
      const mockDialogRef = { afterClosed: () => of({ action: 'unlink', metriqueIds: [22] }) } as MatDialogRef<any>;
      jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteOperation(opMultiMetriques());
      expect(mockEnjeuService.removeMetriqueFromOperation).toHaveBeenCalledWith(42, 22);
      expect(mockEnjeuService.deleteOperation).not.toHaveBeenCalled();
    });

    it('#538 — retire plusieurs liens en une passe quand plusieurs métriques sont cochées', () => {
      const mockDialogRef = { afterClosed: () => of({ action: 'unlink', metriqueIds: [22, 11] }) } as MatDialogRef<any>;
      jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteOperation(opMultiMetriques());
      expect(mockEnjeuService.removeMetriqueFromOperation).toHaveBeenCalledWith(42, 22);
      expect(mockEnjeuService.removeMetriqueFromOperation).toHaveBeenCalledWith(42, 11);
      expect(mockEnjeuService.deleteOperation).not.toHaveBeenCalled();
    });

    it('utilise la confirmation simple (suppression) pour une action liée à une seule métrique', () => {
      const mockDialogRef = { afterClosed: () => of(true) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteOperation(opSingleMetrique());
      expect(mockDialogOpen).toHaveBeenCalledWith(ConfirmDialogComponent, expect.anything());
      expect(mockDialogOpen).not.toHaveBeenCalledWith(DeleteOperationDialogComponent, expect.anything());
      expect(mockEnjeuService.deleteOperation).toHaveBeenCalledWith(43);
    });
  });

  // =========================================================================
  // Facteurs d'influence
  // =========================================================================

  describe('facteurs d\'influence', () => {
    beforeEach(() => setup());

    it('should toggle facteur expanded state', () => {
      expect(component.isFacteurExpanded(101)).toBe(false);
      component.toggleFacteur(101);
      expect(component.isFacteurExpanded(101)).toBe(true);
      component.toggleFacteur(101);
      expect(component.isFacteurExpanded(101)).toBe(false);
    });

    it('should start adding facteur', () => {
      component.startAddFacteur();
      expect(component.addingFacteurInfluence()).toBe(true);
      expect(component.newFacteurLibelle).toBe('');
    });

    it('should cancel adding facteur', () => {
      component.startAddFacteur();
      component.newFacteurLibelle = 'Test';
      component.cancelAddFacteur();
      expect(component.addingFacteurInfluence()).toBe(false);
      expect(component.newFacteurLibelle).toBe('');
    });

    it('should call createFacteurInfluence on save', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      component.newFacteurLibelle = 'Nouveau facteur';
      component.newFacteurDescription = 'Description';
      component.saveFacteurInfluence();

      expect(mockEnjeuService.createFacteurInfluence).toHaveBeenCalledWith({
        id_enjeu: 1,
        libelle: 'Nouveau facteur',
        description: 'Description',
      });
    });

    it('should not save facteur with empty libelle', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      component.newFacteurLibelle = '   ';
      component.saveFacteurInfluence();
      expect(mockEnjeuService.createFacteurInfluence).not.toHaveBeenCalled();
    });

    it('should open confirm dialog on delete facteur', () => {
      const mockDialogRef = { afterClosed: () => of(false) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);

      const facteur: FacteurInfluence = {
        id_facteur_influence: 101,
        id_enjeu: 1,
        libelle: 'Urbanisation',
        date_ajout: '',
        date_maj: '',
      };
      component.deleteFacteur(facteur);
      expect(mockDialogOpen).toHaveBeenCalled();
    });

    it('should call deleteFacteurInfluence after confirm', () => {
      const mockDialogRef = { afterClosed: () => of(true) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);

      const facteur: FacteurInfluence = {
        id_facteur_influence: 101,
        id_enjeu: 1,
        libelle: 'Urbanisation',
        date_ajout: '',
        date_maj: '',
      };
      component.deleteFacteur(facteur);
      expect(mockEnjeuService.deleteFacteurInfluence).toHaveBeenCalledWith(101);
    });

    // #730 — Facteur partagé entre plusieurs enjeux : « Supprimer » propose de
    // retirer le seul lien avec l'enjeu affiché, ou de supprimer partout.
    describe('facteur partagé (#730)', () => {
      const partage: FacteurInfluence = {
        id_facteur_influence: 101, id_enjeu: 1, enjeu_ids: [1, 2],
        libelle: 'Urbanisation', date_ajout: '', date_maj: '',
      };

      function ouvrir(resultat: unknown): void {
        component['selectedEnjeuSlug'].set('protection-zones-humides');
        const ref = { afterClosed: () => of(resultat) } as MatDialogRef<any>;
        mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(ref);
        component.deleteFacteur(partage);
      }

      it('ouvre le choix retrait du lien / suppression', () => {
        ouvrir(undefined);
        expect(mockDialogOpen.mock.calls[0][0]).toBe(DeleteFacteurDialogComponent);
        expect(mockDialogOpen.mock.calls[0][1].data).toEqual(
          expect.objectContaining({ libelle: 'Urbanisation', nbEnjeux: 2 }));
      });

      it('retire seulement le lien avec l\'enjeu affiché', () => {
        ouvrir({ action: 'unlink' });
        expect(mockEnjeuService['unlinkFacteurFromEnjeu']).toHaveBeenCalledWith(101, 1);
        expect(mockEnjeuService.deleteFacteurInfluence).not.toHaveBeenCalled();
      });

      it('supprime le facteur partout sur demande', () => {
        ouvrir({ action: 'delete' });
        // #953 — sous tous ses enjeux, y compris là où ses pressions diffèrent.
        expect(mockEnjeuService.deleteFacteurInfluence).toHaveBeenCalledWith(101, true);
        expect(mockEnjeuService['unlinkFacteurFromEnjeu']).not.toHaveBeenCalled();
      });

      it('ne fait rien si on annule', () => {
        ouvrir({ action: 'cancel' });
        expect(mockEnjeuService.deleteFacteurInfluence).not.toHaveBeenCalled();
        expect(mockEnjeuService['unlinkFacteurFromEnjeu']).not.toHaveBeenCalled();
      });
    });

    // #932 — Pression liée à plusieurs facteurs d'influence.
    describe('codes PressRef complémentaires (#929)', () => {
      const facteur: FacteurInfluence = {
        id_facteur_influence: 101, id_enjeu: 1, libelle: 'Fréquentation', date_ajout: '', date_maj: '',
      };
      const opt = (id: number, code: string) =>
        ({ id_nomenclature: id, cd_nomenclature: code, label: `Pression ${code}`, mnemonique: code }) as any;

      beforeEach(() => component.pressrefOptions.set([opt(1, '1.1'), opt(2, '1.2'), opt(3, '2.1')]));

      it('envoie les codes complémentaires à la création', () => {
        component.startAddPression(101);
        component.newPressionLibelle = 'Drainage';
        component.onPressrefSelected(opt(1, '1.1'));
        component.newPressrefComplementaires.set([2, 3]);
        component.savePression(facteur);
        expect(mockEnjeuService.createPression).toHaveBeenCalledWith(expect.objectContaining({
          id_type_pression: 1, types_pression_complementaires: [2, 3],
        }));
      });

      it('retire un complémentaire choisi ensuite comme principal', () => {
        component.startAddPression(101);
        component.newPressrefComplementaires.set([2, 3]);
        component.onPressrefSelected(opt(2, '1.2'));
        expect(component.newPressrefComplementaires()).toEqual([3]);
      });

      it('reprend les codes de la pression en modification et les renvoie', () => {
        const pression = {
          id_pression: 301, id_facteur_influence: 101, libelle: 'Drainage', id_type_pression: 1,
          types_pression_complementaires: [3], date_ajout: '', date_maj: '',
        } as Pression;
        component.startEditPression(pression);
        expect(component.editPressrefComplementaires()).toEqual([3]);
        component.editPressrefComplementaires.set([3, 2]);
        component.saveEditPression(pression);
        expect(mockEnjeuService.updatePression).toHaveBeenCalledWith(301, expect.objectContaining({
          id_type_pression: 1, types_pression_complementaires: [3, 2],
        }));
      });

      it('vide la sélection à l\'abandon', () => {
        component.startAddPression(101);
        component.newPressrefComplementaires.set([2]);
        component.cancelAddPression();
        expect(component.newPressrefComplementaires()).toEqual([]);
      });
    });

    describe('pression liée à plusieurs facteurs (#932)', () => {
      const facteur: FacteurInfluence = {
        id_facteur_influence: 101, id_enjeu: 1, libelle: 'Fréquentation', date_ajout: '', date_maj: '',
      };
      const liee = {
        id_pression: 501, id_facteur_influence: 101, facteur_ids: [101, 102],
        libelle: 'Piétinement', date_ajout: '', date_maj: '',
      } as any;
      const seule = { ...liee, id_pression: 502, facteur_ids: [101] };

      function supprimer(pression: any, resultat: unknown): void {
        component['selectedEnjeuSlug'].set('protection-zones-humides');
        const ref = { afterClosed: () => of(resultat) } as MatDialogRef<any>;
        mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(ref);
        component.deletePression(pression, facteur);
      }

      it('signale la pression liée', () => {
        expect(component.isPressionShared(liee)).toBe(true);
        expect(component.isPressionShared(seule)).toBe(false);
      });

      it('propose de la retirer du seul endroit affiché', () => {
        supprimer(liee, { action: 'unlink' });
        expect(mockDialogOpen.mock.calls[0][0]).toBe(DeleteFacteurDialogComponent);
        expect(mockDialogOpen.mock.calls[0][1].data).toEqual(expect.objectContaining({
          libelle: 'Piétinement', facteurLibelle: 'Fréquentation', nbEnjeux: 2,
          cle: 'enjeux.pression.deleteDialog',
        }));
        // #953 — le retrait vaut pour ce facteur sous l'enjeu affiché : la
        // pression n'y garde aucun enjeu, elle reste sous son autre facteur.
        expect(mockEnjeuService['repartirPression']).toHaveBeenCalledWith(501, 101, []);
        expect(mockEnjeuService.deletePression).not.toHaveBeenCalled();
      });

      it('la supprime partout sur demande', () => {
        supprimer(liee, { action: 'delete' });
        expect(mockEnjeuService.deletePression).toHaveBeenCalledWith(501);
        expect(mockEnjeuService['repartirPression']).not.toHaveBeenCalled();
      });

      it('garde la confirmation simple pour une pression non liée', () => {
        supprimer(seule, true);
        expect(mockDialogOpen.mock.calls[0][0]).toBe(ConfirmDialogComponent);
        expect(mockEnjeuService.deletePression).toHaveBeenCalledWith(502);
      });

      function partager(mode: 'link' | 'copy', resultat: unknown): any {
        jest.spyOn(component as any, 'canEditPlan').mockReturnValue(true);
        jest.spyOn(component as any, 'allEnjeuxAndFcr').mockReturnValue([
          { id_enjeu: 1, libelle: 'Tourbière', facteurs_influence: [facteur] },
          { id_enjeu: 2, libelle: 'Pelouses', facteurs_influence: [
            { id_facteur_influence: 102, libelle: 'Surpâturage' },
            { id_facteur_influence: 103, libelle: 'Abandon pastoral' },
          ] },
        ]);
        const ref = { afterClosed: () => of(resultat) } as MatDialogRef<any>;
        mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(ref);
        component.openSharePression(liee, mode);
        return mockDialogOpen.mock.calls[0][1].data;
      }

      it('lier : propose les facteurs où elle n\'est pas encore', () => {
        const data = partager('link', { mode: 'link', targetParentId: 103 });
        expect(data.elementType).toBe('pression');
        expect(data.enjeux).toEqual([
          { id_enjeu: 2, libelle: 'Pelouses', parents: [{ id: 103, libelle: 'Abandon pastoral' }] },
        ]);
        expect(mockEnjeuService['linkPressionToFacteur']).toHaveBeenCalledWith(501, 103);
      });

      it('copier : vers n\'importe quel facteur, y compris le sien', () => {
        const data = partager('copy', { mode: 'copy', targetParentId: 101 });
        expect(data.enjeux.flatMap((e: any) => e.parents.map((p: any) => p.id))).toEqual([101, 102, 103]);
        expect(mockEnjeuService['copyPressionToFacteur']).toHaveBeenCalledWith(501, 101);
      });
    });

    it('should not call deleteFacteurInfluence when dialog cancelled', () => {
      const mockDialogRef = { afterClosed: () => of(false) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);

      const facteur: FacteurInfluence = {
        id_facteur_influence: 101,
        id_enjeu: 1,
        libelle: 'Urbanisation',
        date_ajout: '',
        date_maj: '',
      };
      component.deleteFacteur(facteur);
      expect(mockEnjeuService.deleteFacteurInfluence).not.toHaveBeenCalled();
    });

    it('should start editing facteur with pre-filled values', () => {
      const facteur: FacteurInfluence = {
        id_facteur_influence: 101,
        id_enjeu: 1,
        libelle: 'Urbanisation',
        description: 'Expansion urbaine',
        date_ajout: '',
        date_maj: '',
      };
      component.startEditFacteur(facteur);
      expect(component.editingFacteurId()).toBe(101);
      expect(component.editFacteurLibelle).toBe('Urbanisation');
      expect(component.editFacteurDescription).toBe('Expansion urbaine');
    });

    it('should cancel editing facteur and reset fields', () => {
      const facteur: FacteurInfluence = {
        id_facteur_influence: 101,
        id_enjeu: 1,
        libelle: 'Urbanisation',
        date_ajout: '',
        date_maj: '',
      };
      component.startEditFacteur(facteur);
      component.cancelEditFacteur();
      expect(component.editingFacteurId()).toBeNull();
      expect(component.editFacteurLibelle).toBe('');
      expect(component.editFacteurDescription).toBe('');
    });

    it('should call updateFacteurInfluence on save', () => {
      const facteur: FacteurInfluence = {
        id_facteur_influence: 101,
        id_enjeu: 1,
        libelle: 'Urbanisation',
        date_ajout: '',
        date_maj: '',
      };
      component.startEditFacteur(facteur);
      component.editFacteurLibelle = 'Urbanisation modifiée';
      component.editFacteurDescription = 'Nouvelle desc';
      component.saveEditFacteur(facteur);

      expect(mockEnjeuService.updateFacteurInfluence).toHaveBeenCalledWith(101, {
        libelle: 'Urbanisation modifiée',
        description: 'Nouvelle desc',
      });
    });

    it('should not save edit facteur with empty libelle', () => {
      const facteur: FacteurInfluence = {
        id_facteur_influence: 101,
        id_enjeu: 1,
        libelle: 'Urbanisation',
        date_ajout: '',
        date_maj: '',
      };
      component.startEditFacteur(facteur);
      component.editFacteurLibelle = '   ';
      component.saveEditFacteur(facteur);
      expect(mockEnjeuService.updateFacteurInfluence).not.toHaveBeenCalled();
    });

    it('should reset editing state after successful update', () => {
      const facteur: FacteurInfluence = {
        id_facteur_influence: 101,
        id_enjeu: 1,
        libelle: 'Urbanisation',
        date_ajout: '',
        date_maj: '',
      };
      component.startEditFacteur(facteur);
      component.editFacteurLibelle = 'Modifié';
      component.saveEditFacteur(facteur);
      expect(component.editingFacteurId()).toBeNull();
    });

    it('signale en message court update facteur error (#860)', () => {
      mockEnjeuService.updateFacteurInfluence.mockReturnValue(throwError(() => new Error('Update failed')));
      const facteur: FacteurInfluence = {
        id_facteur_influence: 101,
        id_enjeu: 1,
        libelle: 'Urbanisation',
        date_ajout: '',
        date_maj: '',
      };
      component.startEditFacteur(facteur);
      component.editFacteurLibelle = 'Modifié';
      component.saveEditFacteur(facteur);
      // #860 — l'échec d'une écriture ne remplace plus l'arborescence : message court.
      expect(component.errorMessage()).toBeNull();
      expect(mockSnackBarOpen).toHaveBeenCalled();
    });
  });

  // =========================================================================
  // Pressions
  // =========================================================================

  describe('pressions', () => {
    beforeEach(() => setup());

    it('should toggle pression expanded state', () => {
      expect(component.isPressionExpanded(201)).toBe(false);
      component.togglePression(201);
      expect(component.isPressionExpanded(201)).toBe(true);
      component.togglePression(201);
      expect(component.isPressionExpanded(201)).toBe(false);
    });

    it('should start adding pression for facteur', () => {
      component.startAddPression(101);
      expect(component.addingPressionForFacteur()).toBe(101);
      expect(component.newPressionLibelle).toBe('');
    });

    it('should cancel adding pression', () => {
      component.startAddPression(101);
      component.newPressionLibelle = 'Test';
      component.cancelAddPression();
      expect(component.addingPressionForFacteur()).toBeNull();
      expect(component.newPressionLibelle).toBe('');
    });

    it('should call createPression on save', () => {
      const facteur: FacteurInfluence = {
        id_facteur_influence: 101,
        id_enjeu: 1,
        libelle: 'Urbanisation',
        date_ajout: '',
        date_maj: '',
      };
      component.newPressionLibelle = 'Nouvelle pression';
      component.newPressionDescription = 'Desc';
      component.savePression(facteur);

      expect(mockEnjeuService.createPression).toHaveBeenCalledWith({
        id_facteur_influence: 101,
        // #929 — la liste des codes complémentaires est toujours envoyée.
        types_pression_complementaires: [],
        libelle: 'Nouvelle pression',
        description: 'Desc',
      });
    });

    it('should not save pression with empty libelle', () => {
      const facteur: FacteurInfluence = {
        id_facteur_influence: 101,
        id_enjeu: 1,
        libelle: 'Urbanisation',
        date_ajout: '',
        date_maj: '',
      };
      component.newPressionLibelle = '   ';
      component.savePression(facteur);
      expect(mockEnjeuService.createPression).not.toHaveBeenCalled();
    });

    it('should call deletePression after confirm', () => {
      const mockDialogRef = { afterClosed: () => of(true) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);

      const pression: Pression = {
        id_pression: 301,
        id_facteur_influence: 101,
        libelle: 'Pression test',
        date_ajout: '',
        date_maj: '',
      };
      component.deletePression(pression);
      expect(mockEnjeuService.deletePression).toHaveBeenCalledWith(301);
    });

    it('should not delete pression when dialog cancelled', () => {
      const mockDialogRef = { afterClosed: () => of(false) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);

      const pression: Pression = {
        id_pression: 301,
        id_facteur_influence: 101,
        libelle: 'Pression test',
        date_ajout: '',
        date_maj: '',
      };
      component.deletePression(pression);
      expect(mockEnjeuService.deletePression).not.toHaveBeenCalled();
    });

    it('should start editing pression with pre-filled values', () => {
      const pression: Pression = {
        id_pression: 301,
        id_facteur_influence: 101,
        libelle: 'Pression test',
        description: 'Description pression',
        date_ajout: '',
        date_maj: '',
      };
      component.startEditPression(pression);
      expect(component.editingPressionId()).toBe(301);
      expect(component.editPressionLibelle).toBe('Pression test');
      expect(component.editPressionDescription).toBe('Description pression');
    });

    it('should cancel editing pression and reset fields', () => {
      const pression: Pression = {
        id_pression: 301,
        id_facteur_influence: 101,
        libelle: 'Pression test',
        date_ajout: '',
        date_maj: '',
      };
      component.startEditPression(pression);
      component.cancelEditPression();
      expect(component.editingPressionId()).toBeNull();
      expect(component.editPressionLibelle).toBe('');
      expect(component.editPressionDescription).toBe('');
    });

    it('should call updatePression on save', () => {
      const pression: Pression = {
        id_pression: 301,
        id_facteur_influence: 101,
        libelle: 'Pression test',
        date_ajout: '',
        date_maj: '',
      };
      component.startEditPression(pression);
      component.editPressionLibelle = 'Pression modifiée';
      component.editPressionDescription = 'Nouvelle desc';
      component.saveEditPression(pression);

      expect(mockEnjeuService.updatePression).toHaveBeenCalledWith(301, {
        id_type_pression: null,
        types_pression_complementaires: [],
        libelle: 'Pression modifiée',
        description: 'Nouvelle desc',
      });
    });

    it('should not save edit pression with empty libelle', () => {
      const pression: Pression = {
        id_pression: 301,
        id_facteur_influence: 101,
        libelle: 'Pression test',
        date_ajout: '',
        date_maj: '',
      };
      component.startEditPression(pression);
      component.editPressionLibelle = '   ';
      component.saveEditPression(pression);
      expect(mockEnjeuService.updatePression).not.toHaveBeenCalled();
    });

    it('should reset editing state after successful pression update', () => {
      const pression: Pression = {
        id_pression: 301,
        id_facteur_influence: 101,
        libelle: 'Pression test',
        date_ajout: '',
        date_maj: '',
      };
      component.startEditPression(pression);
      component.editPressionLibelle = 'Modifiée';
      component.saveEditPression(pression);
      expect(component.editingPressionId()).toBeNull();
    });

    it('signale en message court update pression error (#860)', () => {
      mockEnjeuService.updatePression.mockReturnValue(throwError(() => new Error('Update failed')));
      const pression: Pression = {
        id_pression: 301,
        id_facteur_influence: 101,
        libelle: 'Pression test',
        date_ajout: '',
        date_maj: '',
      };
      component.startEditPression(pression);
      component.editPressionLibelle = 'Modifiée';
      component.saveEditPression(pression);
      // #860 — l'échec d'une écriture ne remplace plus l'arborescence : message court.
      expect(component.errorMessage()).toBeNull();
      expect(mockSnackBarOpen).toHaveBeenCalled();
    });
  });

  // =========================================================================
  // OLT (Objectifs à Long Terme)
  // =========================================================================

  describe('OLT', () => {
    beforeEach(() => setup());

    const mockOlt: ObjectifLongTerme = {
      id_olt: 501, id_enjeu: 1, libelle: 'OLT Test', date_ajout: '', date_maj: '',
    };

    it('should toggle OLT expanded state', () => {
      expect(component.isOltExpanded(501)).toBe(false);
      component.toggleOlt(501);
      expect(component.isOltExpanded(501)).toBe(true);
      component.toggleOlt(501);
      expect(component.isOltExpanded(501)).toBe(false);
    });

    it('should start adding OLT', () => {
      component.startAddOlt();
      expect(component.addingOlt()).toBe(true);
      expect(component.newOltLibelle).toBe('');
    });

    it('should cancel adding OLT', () => {
      component.startAddOlt();
      component.newOltLibelle = 'Test';
      component.cancelAddOlt();
      expect(component.addingOlt()).toBe(false);
      expect(component.newOltLibelle).toBe('');
    });

    it('should call createObjectifLongTerme on save', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      component.newOltLibelle = 'Nouvel OLT';
      component.newOltDescription = 'Desc OLT';
      component.saveOlt();

      expect(mockEnjeuService.createObjectifLongTerme).toHaveBeenCalledWith({
        id_enjeu: 1,
        libelle: 'Nouvel OLT',
        description: 'Desc OLT',
      });
    });

    it('should not save OLT with empty libelle', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      component.newOltLibelle = '   ';
      component.saveOlt();
      expect(mockEnjeuService.createObjectifLongTerme).not.toHaveBeenCalled();
    });

    it('should show confirmation dialog when OLT already exists for enjeu', () => {
      // Simuler un enjeu avec un OLT existant
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      const enjeu = component.selectedEnjeu();
      if (enjeu) {
        enjeu.objectifs_long_terme = [mockOlt];
      }

      const mockDialogRef = { afterClosed: () => of(true) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);

      component.startAddOlt();

      expect(mockDialogOpen).toHaveBeenCalled();
    });

    it('should not open form when OLT confirmation dialog is cancelled', () => {
      // Simuler un enjeu avec un OLT existant
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      const enjeu = component.selectedEnjeu();
      if (enjeu) {
        enjeu.objectifs_long_terme = [mockOlt];
      }

      const mockDialogRef = { afterClosed: () => of(false) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);

      component.startAddOlt();

      expect(component.addingOlt()).toBe(false);
    });

    it('should open form directly when no OLT exists', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      const enjeu = component.selectedEnjeu();
      if (enjeu) {
        enjeu.objectifs_long_terme = [];
      }

      component.startAddOlt();

      expect(component.addingOlt()).toBe(true);
    });

    it('should start editing OLT with pre-filled values', () => {
      component.startEditOlt(mockOlt);
      expect(component.editingOltId()).toBe(501);
      expect(component.editOltLibelle).toBe('OLT Test');
    });

    it('should cancel editing OLT', () => {
      component.startEditOlt(mockOlt);
      component.cancelEditOlt();
      expect(component.editingOltId()).toBeNull();
      expect(component.editOltLibelle).toBe('');
    });

    it('should call updateObjectifLongTerme on save edit', () => {
      component.startEditOlt(mockOlt);
      component.editOltLibelle = 'OLT modifié';
      component.saveEditOlt(mockOlt);
      expect(mockEnjeuService.updateObjectifLongTerme).toHaveBeenCalledWith(501, {
        libelle: 'OLT modifié',
        description: undefined,
        numero_manuel: null,
      });
    });

    it('should send numero_manuel when a fixed number is set (#442)', () => {
      component.startEditOlt(mockOlt);
      component.editOltLibelle = 'OLT fixé';
      component.editOltNumero = 3;
      component.saveEditOlt(mockOlt);
      expect(mockEnjeuService.updateObjectifLongTerme).toHaveBeenCalledWith(501, {
        libelle: 'OLT fixé',
        description: undefined,
        numero_manuel: 3,
      });
    });

    it('should reset numero_manuel to null when field is cleared/zero (#442)', () => {
      component.startEditOlt(mockOlt);
      component.editOltLibelle = 'OLT auto';
      component.editOltNumero = 0;
      component.saveEditOlt(mockOlt);
      expect(mockEnjeuService.updateObjectifLongTerme).toHaveBeenCalledWith(501, {
        libelle: 'OLT auto',
        description: undefined,
        numero_manuel: null,
      });
    });

    it('should not save edit OLT with empty libelle', () => {
      component.startEditOlt(mockOlt);
      component.editOltLibelle = '   ';
      component.saveEditOlt(mockOlt);
      expect(mockEnjeuService.updateObjectifLongTerme).not.toHaveBeenCalled();
    });

    it('should reset editing state after successful OLT update', () => {
      component.startEditOlt(mockOlt);
      component.editOltLibelle = 'Modifié';
      component.saveEditOlt(mockOlt);
      expect(component.editingOltId()).toBeNull();
    });

    it('signale en message court OLT update error (#860)', () => {
      mockEnjeuService.updateObjectifLongTerme.mockReturnValue(throwError(() => new Error('fail')));
      component.startEditOlt(mockOlt);
      component.editOltLibelle = 'Modifié';
      component.saveEditOlt(mockOlt);
      // #860 — l'échec d'une écriture ne remplace plus l'arborescence : message court.
      expect(component.errorMessage()).toBeNull();
      expect(mockSnackBarOpen).toHaveBeenCalled();
    });

    it('should call deleteObjectifLongTerme after confirm', () => {
      const mockDialogRef = { afterClosed: () => of(true) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteOlt(mockOlt);
      expect(mockEnjeuService.deleteObjectifLongTerme).toHaveBeenCalledWith(501);
    });

    it('should not delete OLT when dialog cancelled', () => {
      const mockDialogRef = { afterClosed: () => of(false) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteOlt(mockOlt);
      expect(mockEnjeuService.deleteObjectifLongTerme).not.toHaveBeenCalled();
    });
  });

  // =========================================================================
  // Niveau d'exigence
  // =========================================================================

  describe('niveau d\'exigence', () => {
    beforeEach(() => setup());

    const mockOlt: ObjectifLongTerme = {
      id_olt: 501, id_enjeu: 1, libelle: 'OLT Test', date_ajout: '', date_maj: '',
    };
    const mockNe: NiveauExigence = {
      id_ne: 701, id_olt: 501, libelle: 'NE Test', date_ajout: '', date_maj: '',
    };

    // #953 — Un facteur lié à plusieurs enjeux, aux pressions propres à certains.
    describe('facteur lié, pressions propres à certains enjeux (#953)', () => {
      const p1 = { id_pression: 601, id_facteur_influence: 10, facteur_ids: [10], libelle: 'P1', date_ajout: '', date_maj: '' } as Pression;
      const p2 = { id_pression: 602, id_facteur_influence: 10, facteur_ids: [10, 11], libelle: 'P2', date_ajout: '', date_maj: '' } as Pression;
      // Le même facteur : une ligne sous l'enjeu 1 (P1, P2), une autre sous l'enjeu 2 (P2).
      const ligne1: FacteurInfluence = {
        id_facteur_influence: 10, id_enjeu: 1, enjeu_ids: [1], groupe: 'g1',
        libelle: 'Pastoralisme', description: 'Estive', pressions: [p1, p2], date_ajout: '', date_maj: '',
      };
      const ligne2: FacteurInfluence = {
        id_facteur_influence: 11, id_enjeu: 2, enjeu_ids: [2], groupe: 'g1',
        libelle: 'Pastoralisme', description: 'Estive', pressions: [p2], date_ajout: '', date_maj: '',
      };

      function dialogue(resultat: unknown): void {
        const ref = { afterClosed: () => of(resultat) } as MatDialogRef<any>;
        mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(ref);
      }

      beforeEach(() => {
        component.planEnjeuxData.set({
          ...mockPlanEnjeuxResponse,
          enjeux: [
            { ...mockEnjeu1, facteurs_influence: [ligne1] },
            { ...mockEnjeu2, facteurs_influence: [ligne2] },
          ],
          fcr: [],
        });
        component['selectedEnjeuSlug'].set('protection-zones-humides');
        jest.spyOn(component as any, 'canEditPlan').mockReturnValue(true);
      });

      it('retrouve le facteur sous tous ses enjeux, même là où ses pressions diffèrent', () => {
        expect(component.facteurEnjeuIds(ligne1)).toEqual([mockEnjeu1.id_enjeu, mockEnjeu2.id_enjeu]);
        expect(component.isFacteurShared(ligne2)).toBe(true);
      });

      it('signale la pression qui n\'apparaît pas sous tous les enjeux du facteur', () => {
        expect(component.pressionPartielle(p1, ligne1)).toEqual(
          expect.objectContaining({ count: 1, total: 2 }));
        expect(component.pressionPartielle(p2, ligne1)).toBeNull();
      });

      it('ne dit pas « liée à plusieurs facteurs » une pression commune aux lignes du même facteur', () => {
        expect(component.isPressionShared(p2)).toBe(false);
      });

      it('ajoute une pression sous l\'enjeu affiché seul, les autres se cochent', () => {
        component.startAddPression(10);
        expect(component.newPressionEnjeux()).toEqual([mockEnjeu1.id_enjeu]);
        component.newPressionLibelle = 'P3';
        component.basculerNewPressionEnjeu(mockEnjeu2.id_enjeu, true);
        component.savePression(ligne1);
        expect(mockEnjeuService.createPression).toHaveBeenCalledWith(expect.objectContaining({
          id_facteur_influence: 10, libelle: 'P3', enjeu_ids: [mockEnjeu1.id_enjeu, mockEnjeu2.id_enjeu],
        }));
      });

      it('n\'enregistre pas une pression sans enjeu coché', () => {
        component.startAddPression(10);
        component.newPressionLibelle = 'P3';
        component.basculerNewPressionEnjeu(mockEnjeu1.id_enjeu, false);
        expect(component.newPressionIncomplete(ligne1)).toBe(true);
        component.savePression(ligne1);
        expect(mockEnjeuService.createPression).not.toHaveBeenCalled();
      });

      it('« Enjeux concernés » : montre où la pression apparaît et enregistre les enjeux cochés', () => {
        dialogue({ enjeuIds: [mockEnjeu1.id_enjeu, mockEnjeu2.id_enjeu] });
        component.openPressionEnjeux(p1, ligne1);
        expect(mockDialogOpen.mock.calls[0][0]).toBe(PressionEnjeuxDialogComponent);
        const data = mockDialogOpen.mock.calls[0][1].data;
        expect(data.presents).toEqual([mockEnjeu1.id_enjeu]);
        expect(data.enjeux.map((e: any) => e.id_enjeu)).toEqual([mockEnjeu1.id_enjeu, mockEnjeu2.id_enjeu]);
        expect(data.apercu([mockEnjeu1.id_enjeu, mockEnjeu2.id_enjeu])[1].pressions).toEqual([
          { libelle: 'P2' }, { libelle: 'P1', etat: 'ajoutee' }]);
        expect(mockEnjeuService['repartirPression']).toHaveBeenCalledWith(
          601, 10, [mockEnjeu1.id_enjeu, mockEnjeu2.id_enjeu]);
      });

      it('suppression d\'une pression commune : rappelle l\'arborescence, avant et après', () => {
        dialogue({ action: 'unlink' });
        component.deletePression(p2, ligne1);
        expect(mockDialogOpen.mock.calls[0][0]).toBe(DeleteFacteurDialogComponent);
        const apercu = mockDialogOpen.mock.calls[0][1].data.apercu;
        const retirees = (lignes: any[]) =>
          lignes.map((a) => a.pressions.filter((p: any) => p.etat === 'retiree').map((p: any) => p.libelle));
        expect(apercu.actuel.map((a: any) => a.pressions.map((p: any) => p.libelle)))
          .toEqual([['P1', 'P2'], ['P2']]);
        expect(retirees(apercu.unlink)).toEqual([['P2'], []]);
        expect(retirees(apercu.delete)).toEqual([['P2'], ['P2']]);
        // Retirée de l'enjeu affiché, elle reste sous l'autre enjeu du facteur.
        expect(mockEnjeuService['repartirPression']).toHaveBeenCalledWith(602, 10, [mockEnjeu2.id_enjeu]);
      });

      it('suppression du facteur : rappelle sous quels enjeux il disparaît', () => {
        dialogue({ action: 'cancel' });
        component.deleteFacteur(ligne1);
        const apercu = mockDialogOpen.mock.calls[0][1].data.apercu;
        expect(apercu.unlink.map((a: any) => !!a.retire)).toEqual([true, false]);
        expect(apercu.delete.map((a: any) => !!a.retire)).toEqual([true, true]);
      });

      it('modification : garder le même facteur le modifie partout', () => {
        dialogue({ action: 'meme' });
        component.startEditFacteur(ligne1);
        component.editFacteurLibelle = 'Pâturage';
        component.saveEditFacteur(ligne1);
        expect(mockDialogOpen.mock.calls[0][0]).toBe(FacteurPorteeDialogComponent);
        const data = mockDialogOpen.mock.calls[0][1].data;
        expect(data.nbEnjeux).toBe(2);
        expect(data.duplique.map((a: any) => a.facteur)).toEqual(['Pâturage', 'Pastoralisme']);
        expect(mockEnjeuService.updateFacteurInfluence).toHaveBeenCalledWith(
          10, { libelle: 'Pâturage', description: 'Estive' });
        expect(mockEnjeuService['detacherFacteur']).not.toHaveBeenCalled();
      });

      it('modification : le dupliquer ne touche que l\'enjeu affiché', () => {
        dialogue({ action: 'dupliquer' });
        component.startEditFacteur(ligne1);
        component.editFacteurLibelle = 'Pâturage';
        component.saveEditFacteur(ligne1);
        expect(mockEnjeuService['detacherFacteur']).toHaveBeenCalledWith(
          10, mockEnjeu1.id_enjeu, { libelle: 'Pâturage', description: 'Estive' });
        expect(mockEnjeuService.updateFacteurInfluence).not.toHaveBeenCalled();
      });

      it('modification annulée, ou sans changement : rien ne part au dialogue', () => {
        dialogue(undefined);
        component.startEditFacteur(ligne1);
        component.editFacteurLibelle = 'Pâturage';
        component.saveEditFacteur(ligne1);
        expect(mockEnjeuService.updateFacteurInfluence).not.toHaveBeenCalled();

        mockDialogOpen.mockClear();
        component.startEditFacteur(ligne1);
        component.saveEditFacteur(ligne1);
        expect(mockDialogOpen).not.toHaveBeenCalled();
        expect(mockEnjeuService.updateFacteurInfluence).toHaveBeenCalledWith(
          10, { libelle: 'Pastoralisme', description: 'Estive' });
      });

      it('suppression d\'une pression présente sous deux enjeux : la retirer d\'ici la laisse sous l\'autre', () => {
        dialogue({ action: 'unlink' });
        component.deletePression(p2, ligne1);
        expect(mockDialogOpen.mock.calls[0][0]).toBe(DeleteFacteurDialogComponent);
        expect(mockDialogOpen.mock.calls[0][1].data).toEqual(expect.objectContaining({
          libelle: 'P2', facteurLibelle: 'Pastoralisme', nbEnjeux: 2,
        }));
        expect(mockEnjeuService['repartirPression']).toHaveBeenCalledWith(602, 10, [mockEnjeu2.id_enjeu]);
      });

      it('lier le facteur : propose ses pressions, et transmet celles qui le suivent', () => {
        dialogue({ mode: 'link', targetEnjeuId: 77, pressionIds: [602] });
        component.openShareFacteur(ligne1, 'link');
        const data = mockDialogOpen.mock.calls[0][1].data;
        expect(data.pressions).toEqual([
          { id_pression: 601, libelle: 'P1' }, { id_pression: 602, libelle: 'P2' }]);
        // Les deux enjeux portent déjà le facteur : aucun n'est proposé.
        expect(data.enjeux).toEqual([]);
        expect(mockEnjeuService['linkFacteurToEnjeu']).toHaveBeenCalledWith(10, 77, [602]);
      });
    });

    describe('niveau d\'exigence lié à plusieurs OLT (#963)', () => {
      const autreOlt: ObjectifLongTerme = {
        id_olt: 502, id_enjeu: 2, libelle: 'OLT accueil', date_ajout: '', date_maj: '',
      };
      const lie: NiveauExigence = { ...mockNe, olt_ids: [501, 502] };

      function ouvrir(resultat: unknown): MatDialogRef<any> {
        const ref = { afterClosed: () => of(resultat) } as MatDialogRef<any>;
        mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(ref);
        jest.spyOn(component as any, 'canEditPlan').mockReturnValue(true);
        return ref;
      }

      it('signale le NE lié, et ne propose le retrait que sous l\'OLT d\'accueil', () => {
        expect(component.isNeShared(lie)).toBe(true);
        expect(component.isNeShared(mockNe)).toBe(false);
        expect(component.isNeSharedHere(lie, autreOlt)).toBe(true);
        expect(component.isNeSharedHere(lie, mockOlt)).toBe(false);
      });

      it('lier : propose les OLT de tous les enjeux, sauf ceux où il est déjà', () => {
        jest.spyOn(component as any, 'allEnjeuxAndFcr').mockReturnValue([
          { id_enjeu: 1, libelle: 'Tourbières', objectifs_long_terme: [mockOlt] },
          { id_enjeu: 2, libelle: 'Cours d’eau', objectifs_long_terme: [
            { id_olt: 503, libelle: 'OLT libre' },
          ] },
        ]);
        ouvrir({ mode: 'link', targetParentId: 503 });
        component.openShareNe(mockNe, 'link');

        const data = mockDialogOpen.mock.calls[0][1].data;
        expect(data.elementType).toBe('ne');
        expect(data.enjeux).toEqual([
          { id_enjeu: 2, libelle: 'Cours d’eau', parents: [{ id: 503, libelle: 'OLT libre' }] },
        ]);
        expect(mockEnjeuService['linkNeToOlt']).toHaveBeenCalledWith(701, 503);
      });

      it('copier : appelle la copie, pas le lien', () => {
        jest.spyOn(component as any, 'allEnjeuxAndFcr').mockReturnValue([
          { id_enjeu: 1, libelle: 'Tourbières', objectifs_long_terme: [mockOlt] },
        ]);
        ouvrir({ mode: 'copy', targetParentId: 501 });
        component.openShareNe(mockNe, 'copy');

        expect(mockEnjeuService['copyNeToOlt']).toHaveBeenCalledWith(701, 501);
        expect(mockEnjeuService['linkNeToOlt']).not.toHaveBeenCalled();
      });

      it('retirer de l\'OLT d\'accueil après confirmation', () => {
        ouvrir(true);
        component.unlinkNe(lie, autreOlt);
        expect(mockEnjeuService['unlinkNeFromOlt']).toHaveBeenCalledWith(701, 502);
      });

      it('ne retire jamais de l\'OLT porteur', () => {
        ouvrir(true);
        component.unlinkNe(lie, mockOlt);
        expect(mockDialogOpen).not.toHaveBeenCalled();
        expect(mockEnjeuService['unlinkNeFromOlt']).not.toHaveBeenCalled();
      });
    });

    it('should start adding NE', () => {
      component.startAddNe(501);
      expect(component.addingNeForOlt()).toBe(501);
      expect(component.newNeLibelle).toBe('');
    });

    it('should cancel adding NE', () => {
      component.startAddNe(501);
      component.newNeLibelle = 'Test';
      component.cancelAddNe();
      expect(component.addingNeForOlt()).toBeNull();
      expect(component.newNeLibelle).toBe('');
    });

    it('should call createNiveauExigence on save', () => {
      component.newNeLibelle = 'Nouveau NE';
      component.newNeDescription = 'Desc';
      component.saveNe(mockOlt);

      expect(mockEnjeuService.createNiveauExigence).toHaveBeenCalledWith({
        id_olt: 501,
        libelle: 'Nouveau NE',
        description: 'Desc',
      });
    });

    it('should not save NE with empty libelle', () => {
      component.newNeLibelle = '   ';
      component.saveNe(mockOlt);
      expect(mockEnjeuService.createNiveauExigence).not.toHaveBeenCalled();
    });

    it('should start editing NE with pre-filled values', () => {
      component.startEditNe(mockNe);
      expect(component.editingNeId()).toBe(701);
      expect(component.editNeLibelle).toBe('NE Test');
    });

    it('should cancel editing NE', () => {
      component.startEditNe(mockNe);
      component.cancelEditNe();
      expect(component.editingNeId()).toBeNull();
      expect(component.editNeLibelle).toBe('');
    });

    it('should call updateNiveauExigence on save edit', () => {
      component.startEditNe(mockNe);
      component.editNeLibelle = 'NE modifié';
      component.saveEditNe(mockNe);
      expect(mockEnjeuService.updateNiveauExigence).toHaveBeenCalledWith(701, {
        libelle: 'NE modifié',
        description: undefined,
      });
    });

    it('should not save edit NE with empty libelle', () => {
      component.startEditNe(mockNe);
      component.editNeLibelle = '   ';
      component.saveEditNe(mockNe);
      expect(mockEnjeuService.updateNiveauExigence).not.toHaveBeenCalled();
    });

    it('should reset editing state after successful NE update', () => {
      component.startEditNe(mockNe);
      component.editNeLibelle = 'Modifié';
      component.saveEditNe(mockNe);
      expect(component.editingNeId()).toBeNull();
    });

    it('signale en message court NE update error (#860)', () => {
      mockEnjeuService.updateNiveauExigence.mockReturnValue(throwError(() => new Error('fail')));
      component.startEditNe(mockNe);
      component.editNeLibelle = 'Modifié';
      component.saveEditNe(mockNe);
      // #860 — l'échec d'une écriture ne remplace plus l'arborescence : message court.
      expect(component.errorMessage()).toBeNull();
      expect(mockSnackBarOpen).toHaveBeenCalled();
    });

    it('should call deleteNiveauExigence after confirm', () => {
      const mockDialogRef = { afterClosed: () => of(true) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteNe(mockNe);
      expect(mockEnjeuService.deleteNiveauExigence).toHaveBeenCalledWith(701);
    });

    it('should not delete NE when dialog cancelled', () => {
      const mockDialogRef = { afterClosed: () => of(false) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteNe(mockNe);
      expect(mockEnjeuService.deleteNiveauExigence).not.toHaveBeenCalled();
    });
  });

  // =========================================================================
  // Indicateurs
  // =========================================================================

  describe('indicateurs', () => {
    beforeEach(() => setup());

    const mockNe: NiveauExigence = {
      id_ne: 701, id_olt: 501, libelle: 'NE Test', date_ajout: '', date_maj: '',
    };
    const mockIndicateur: Indicateur = {
      id_indicateur: 801, id_ne: 701, nom_indicateur: 'Indicateur test',
      est_standardise: false, date_ajout: '', date_maj: '',
      metriques: [{ id_metrique: 901, id_indicateur: 801, nom_metrique: 'Métrique test', date_ajout: '', date_maj: '' }],
    };

    // #734 — la colonne « Indéterminé » ne doit pas dépendre des options de
    // nomenclature, chargées seulement à l'ouverture d'un formulaire : au retour
    // de l'enregistrement d'une action, elles sont vides et le « Oui » disparaissait.
    it('isMetriqueIndetermine lit le type renvoyé par l\'API sans options chargées (#734)', () => {
      component.typeMetriqueOptions.set([]);
      expect(component.isMetriqueIndetermine({ type_metrique: 42, type_metrique_mnemonique: 'INDETERMINE' })).toBe(true);
      expect(component.isMetriqueIndetermine({ type_metrique: 43, type_metrique_mnemonique: 'NUMERIQUE' })).toBe(false);
    });

    it('isMetriqueIndetermine retombe sur la nomenclature sans mnémonique (#734)', () => {
      component.typeMetriqueOptions.set([{ id_nomenclature: 42, mnemonique: 'INDETERMINE', label: 'Indéterminé' }]);
      expect(component.isMetriqueIndetermine({ type_metrique: 42 })).toBe(true);
      expect(component.isMetriqueIndetermine({ type_metrique: null })).toBe(false);
    });

    it('should toggle indicateur expanded state', () => {
      expect(component.isIndicateurExpanded(801)).toBe(false);
      component.toggleIndicateur(801);
      expect(component.isIndicateurExpanded(801)).toBe(true);
      component.toggleIndicateur(801);
      expect(component.isIndicateurExpanded(801)).toBe(false);
    });

    it('should start adding indicateur', () => {
      component.startAddIndicateur(701);
      expect(component.addingIndicateurForNe()).toBe(701);
      expect(component.newIndicateurNom).toBe('');
    });

    it('should cancel adding indicateur', () => {
      component.startAddIndicateur(701);
      component.cancelAddIndicateur();
      expect(component.addingIndicateurForNe()).toBeNull();
    });

    it('should call createIndicateur on save', () => {
      component.newIndicateurNom = 'Nouvel indicateur';
      component.newIndicateurDescription = 'Desc';
      component.newIndicateurStandardise = true;
      component.saveIndicateur(mockNe);

      expect(mockEnjeuService.createIndicateur).toHaveBeenCalledWith(expect.objectContaining({
        id_ne: 701,
        nom_indicateur: 'Nouvel indicateur',
        est_standardise: true,
      }));
    });

    it('should not save indicateur with empty nom', () => {
      component.newIndicateurNom = '   ';
      component.saveIndicateur(mockNe);
      expect(mockEnjeuService.createIndicateur).not.toHaveBeenCalled();
    });

    it('should start editing indicateur with pre-filled values', () => {
      component.startEditIndicateur(mockIndicateur);
      expect(component.editingIndicateurId()).toBe(801);
      expect(component.editIndicateurNom).toBe('Indicateur test');
      expect(component.editIndicateurStandardise).toBe(false);
      expect(component.editIndicateurMetriques.length).toBe(1);
    });

    it('should cancel editing indicateur', () => {
      component.startEditIndicateur(mockIndicateur);
      component.cancelEditIndicateur();
      expect(component.editingIndicateurId()).toBeNull();
      expect(component.editIndicateurMetriques.length).toBe(0);
    });

    it('should call updateIndicateur on save edit', () => {
      component.startEditIndicateur(mockIndicateur);
      component.editIndicateurNom = 'Indicateur modifié';
      component.editIndicateurMetriques = []; // no metrique ops
      component.saveEditIndicateur(mockIndicateur);
      expect(mockEnjeuService.updateIndicateur).toHaveBeenCalledWith(801, expect.objectContaining({
        nom_indicateur: 'Indicateur modifié',
      }));
    });

    // #497 — « la modification d'une métrique enregistre l'ancienne version ».
    describe('#497 — modification d\'une métrique', () => {
      it('une modification simple part avec les nouvelles valeurs (non reproduit)', () => {
        component.startEditIndicateur(mockIndicateur, 901);
        const met = component.editIndicateurMetriques[0];
        met.nom_metrique = 'Métrique renommée';
        met.unite = 'couples';
        component.saveEditIndicateur(mockIndicateur);
        expect(mockEnjeuService.updateMetrique).toHaveBeenCalledWith(901, expect.objectContaining({
          nom_metrique: 'Métrique renommée', unite: 'couples',
        }));
      });

      it('un refus du serveur garde le formulaire ouvert, la saisie et son message', () => {
        mockEnjeuService.updateMetrique.mockReturnValue(throwError(() => ({
          status: 400, error: { scores: ['Les seuils du niveau 2 se chevauchent.'] },
        })));
        const snack = jest.spyOn((component as any).snackBar, 'open');
        component.startEditIndicateur(mockIndicateur, 901);
        component.editIndicateurMetriques[0].nom_metrique = 'Métrique renommée';

        component.saveEditIndicateur(mockIndicateur);

        expect(component.editingIndicateurId()).toBe(801);
        expect(component.editIndicateurMetriques[0].nom_metrique).toBe('Métrique renommée');
        expect(component.editIndicateurMetriques[0]._erreur).toContain('Les seuils du niveau 2 se chevauchent.');
        expect(component.isSavingIndicateur()).toBe(false);
        // Sans traductions chargées, le spec reçoit la clé ; le message est porté par la métrique.
        expect(snack.mock.calls.at(-1)?.[0]).toBe('enjeux.metriques.refusees');
      });

      it('après un refus partiel, une métrique déjà créée n\'est pas recréée au nouvel essai', () => {
        mockEnjeuService.updateMetrique.mockReturnValue(throwError(() => ({ status: 400, error: { detail: 'Refus' } })));
        component.startEditIndicateur(mockIndicateur, 901);
        component.addMetriqueToEdit();
        const nouvelle = component.editIndicateurMetriques[1];
        nouvelle.nom_metrique = 'Nouvelle';
        jest.spyOn(component, 'getMetriqueTypeMnemonique').mockReturnValue('NUMERIQUE');
        nouvelle.type_metrique = 1;

        component.saveEditIndicateur(mockIndicateur);
        expect(mockEnjeuService.createMetrique).toHaveBeenCalledTimes(1);
        expect(nouvelle.id_metrique).toBe(902);

        mockEnjeuService.updateMetrique.mockReturnValue(of({ id_metrique: 901 }));
        component.saveEditIndicateur(mockIndicateur);
        expect(mockEnjeuService.createMetrique).toHaveBeenCalledTimes(1);
        expect(component.editingIndicateurId()).toBeNull();
      });
    });

    // #574 — création d'un indicateur avec ses métriques : un refus du serveur
    // ne perd plus la saisie, le formulaire passe en modification de
    // l'indicateur créé. Même règle pour la modification sous un RA.
    describe('#574 — métriques refusées à la création et sous un résultat attendu', () => {
      function metriqueNommee(nom: string) {
        const met = component.createEmptyMetrique();
        met.nom_metrique = nom;
        met.type_metrique = 1;
        return met;
      }
      beforeEach(() => jest.spyOn(component, 'getMetriqueTypeMnemonique').mockReturnValue('NUMERIQUE'));

      it('création sous un niveau d\'exigence : passe en modification de l\'indicateur créé', () => {
        mockEnjeuService.createMetrique
          .mockReturnValueOnce(of({ id_metrique: 950 }))
          .mockReturnValueOnce(throwError(() => ({ status: 400, error: { scores: ['Seuils incohérents.'] } })));
        component.startAddIndicateur(mockNe.id_ne);
        component.newIndicateurNom = 'Indicateur neuf';
        const acceptee = metriqueNommee('Acceptée');
        const refusee = metriqueNommee('Refusée');
        component.indicateurFormMetriques = [acceptee, refusee];

        component.saveIndicateur(mockNe);

        expect(component.editingIndicateurId()).toBe(802);
        expect(component.editIndicateurNom).toBe('Indicateur neuf');
        expect(component.editIndicateurMetriques.map(m => m.nom_metrique)).toEqual(['Acceptée', 'Refusée']);
        expect(acceptee.id_metrique).toBe(950);
        expect(refusee._erreur).toBe('Seuils incohérents.');
        expect(component.isSavingIndicateur()).toBe(false);
      });

      it('création sous un résultat attendu : passe en modification de l\'indicateur créé', () => {
        mockEnjeuService.createMetrique.mockReturnValue(throwError(() => ({ status: 400, error: { detail: 'Refus.' } })));
        component.newOoIndicateurNom = 'Indicateur RA';
        component.ooIndicateurFormMetriques = [metriqueNommee('Refusée')];

        component.saveIndicateurForRa({ id_ra: 1101 } as any);

        expect(component.editingOoIndicateurId()).toBe(802);
        expect(component.editOoIndicateurMetriques[0].nom_metrique).toBe('Refusée');
        expect(component.editOoIndicateurMetriques[0]._erreur).toBe('Refus.');
        expect(component.isSavingOoIndicateur()).toBe(false);
      });

      it('modification sous un résultat attendu : un refus garde le formulaire ouvert', () => {
        mockEnjeuService.updateMetrique.mockReturnValue(throwError(() => ({ status: 400, error: { detail: 'Refus.' } })));
        component.startEditOoIndicateur(mockIndicateur as any);
        component.editOoIndicateurMetriques[0].nom_metrique = 'Renommée';

        component.saveEditOoIndicateur(mockIndicateur as any);

        expect(component.editingOoIndicateurId()).toBe(801);
        expect(component.editOoIndicateurMetriques[0].nom_metrique).toBe('Renommée');
        expect(component.editOoIndicateurMetriques[0]._erreur).toBe('Refus.');
      });
    });

    it('should not save edit indicateur with empty nom', () => {
      component.startEditIndicateur(mockIndicateur);
      component.editIndicateurNom = '   ';
      component.saveEditIndicateur(mockIndicateur);
      expect(mockEnjeuService.updateIndicateur).not.toHaveBeenCalled();
    });

    it('should call deleteIndicateur after confirm', () => {
      const mockDialogRef = { afterClosed: () => of(true) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteIndicateur(mockIndicateur);
      expect(mockEnjeuService.deleteIndicateur).toHaveBeenCalledWith(801);
    });

    it('should not delete indicateur when dialog cancelled', () => {
      const mockDialogRef = { afterClosed: () => of(false) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteIndicateur(mockIndicateur);
      expect(mockEnjeuService.deleteIndicateur).not.toHaveBeenCalled();
    });
  });

  // =========================================================================
  // Métriques
  // =========================================================================

  describe('métriques', () => {
    beforeEach(() => setup());

    it('should create empty metrique with default values', () => {
      const met = component.createEmptyMetrique();
      expect(met.nom_metrique).toBe('');
      expect(met.type_metrique).toBeNull();
      expect(met.scores[1].inf).toBeNull();
      // New direction and inclusivity defaults
      expect(met.sens_variation).toBe('CROISSANT');
      expect(met.score_1_sup_inclusive).toBe(true);
      expect(met.score_2_sup_inclusive).toBe(true);
      expect(met.score_3_sup_inclusive).toBe(true);
      expect(met.score_4_sup_inclusive).toBe(true);
      expect(met.has_score1_optional_bound).toBe(false);
      expect(met.has_score5_optional_bound).toBe(false);
    });

    it('should add metrique to form', () => {
      component.indicateurFormMetriques = [];
      component.addMetriqueToForm();
      expect(component.indicateurFormMetriques.length).toBe(1);
    });

    it('should remove metrique from form', () => {
      component.indicateurFormMetriques = [component.createEmptyMetrique(), component.createEmptyMetrique()];
      component.removeMetriqueFromForm(0);
      expect(component.indicateurFormMetriques.length).toBe(1);
    });

    it('should call deleteMetrique', () => {
      const mockDialogRef = { afterClosed: () => of(true) } as MatDialogRef<any>;
      jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteMetrique({ id_metrique: 901 });
      expect(mockEnjeuService.deleteMetrique).toHaveBeenCalledWith(901);
    });

    // #574 — saisir un indicateur ET sa métrique d'un coup (sans enregistrer
    // l'indicateur au préalable) ne passait pas par la garde « type obligatoire »
    // du flux métrique-seule (#401) : la métrique partait sans type_metrique et
    // ses seuils étaient perdus.
    describe('type de métrique obligatoire à la création inline (#574)', () => {
      it('blocks saveIndicateur when a new named metrique has no type', () => {
        const met = component.createEmptyMetrique();
        met.nom_metrique = 'Effectifs';
        met.type_metrique = null;
        component.indicateurFormMetriques = [met];
        component.newIndicateurNom = 'Indic';
        const snackSpy = jest.spyOn((component as any).snackBar, 'open');

        component.saveIndicateur({ id_ne: 1 });

        expect(snackSpy).toHaveBeenCalled();
        expect(mockEnjeuService.createIndicateur).not.toHaveBeenCalled();
      });

      it('blocks saveIndicateurForRa when a new named metrique has no type', () => {
        const met = component.createEmptyMetrique();
        met.nom_metrique = 'Effectifs';
        met.type_metrique = null;
        component.ooIndicateurFormMetriques = [met];
        component.newOoIndicateurNom = 'Indic';
        const snackSpy = jest.spyOn((component as any).snackBar, 'open');

        component.saveIndicateurForRa({ id_ra: 1 } as any);

        expect(snackSpy).toHaveBeenCalled();
        expect(mockEnjeuService.createIndicateur).not.toHaveBeenCalled();
      });

      it('does not block on an untouched empty metrique row', () => {
        // Ligne vide laissée par l'utilisateur : filtrée silencieusement, pas bloquante.
        component.indicateurFormMetriques = [component.createEmptyMetrique()];
        component.newIndicateurNom = 'Indic';

        component.saveIndicateur({ id_ne: 1 });

        expect(mockEnjeuService.createIndicateur).toHaveBeenCalled();
      });

      it('does not block editing an existing metrique that has no type (legacy)', () => {
        const met = component.createEmptyMetrique();
        met.nom_metrique = 'Ancienne métrique';
        met.type_metrique = null;
        met.id_metrique = 42;
        component.editIndicateurMetriques = [met];
        component.editIndicateurNom = 'Indic';

        component.saveEditIndicateur({ id_indicateur: 7 });

        expect(mockEnjeuService.updateIndicateur).toHaveBeenCalled();
      });
    });

    it('blocks save when a CHIFFRE active level has no value', () => {
      jest.spyOn(mockEnjeuService, 'createIndicateur');
      const met = component.createEmptyMetrique();
      met.nom_metrique = 'Effectifs';
      // Force type CHIFFRE via stub du mnémonique.
      jest.spyOn(component, 'getMetriqueTypeMnemonique').mockReturnValue('CHIFFRE');
      met.type_metrique = 1351;
      met.scores[1].val = 1;
      // niveau 2 actif mais vide (val null) → doit bloquer
      component.indicateurFormMetriques = [met];
      component.newIndicateurNom = 'Indic';
      const snackSpy = jest.spyOn((component as any).snackBar, 'open');
      component.saveIndicateur({ id_ne: 1 });
      expect(snackSpy).toHaveBeenCalled();
      expect(mockEnjeuService.createIndicateur).not.toHaveBeenCalled();
    });

    it('allows save when CHIFFRE empty level is marked inactive', () => {
      const met = component.createEmptyMetrique();
      met.nom_metrique = 'Effectifs';
      jest.spyOn(component, 'getMetriqueTypeMnemonique').mockReturnValue('CHIFFRE');
      // Choisir « Chiffre » dans l'UI renseigne toujours un id de nomenclature (#574).
      met.type_metrique = 1351;
      met.scores[1].val = 1; met.scores[3].val = 3; met.scores[4].val = 4; met.scores[5].val = 5;
      met._inactiveLevels = [2];
      component.indicateurFormMetriques = [met];
      component.newIndicateurNom = 'Indic';
      component.saveIndicateur({ id_ne: 1 });
      expect(mockEnjeuService.createIndicateur).toHaveBeenCalled();
    });

    it('nulls bounds of inactive NUMERIQUE levels in payload (principal + block)', () => {
      const met = component.createEmptyMetrique();
      met.nom_metrique = 'Test blocs';
      met.scores[1] = { inf: null, sup: 11, val: null, label: '' };
      met.scores[2] = { inf: 11, sup: 22, val: null, label: '' }; // sera inactivé
      met._inactiveLevels = [2];
      met.score_blocks = [{
        position: 1, intitule: 'élec', unite: 'A', logical_op: 'OR',
        group_open: 0, group_close: 0, sens_variation: 'CROISSANT',
        score_1_inf: null, score_1_sup: 1,
        score_2_inf: 11, score_2_sup: 22, // niveau 2 inactif sur le bloc
        score_3_inf: null, score_3_sup: null,
        score_4_inf: null, score_4_sup: null,
        score_5_inf: null, score_5_sup: null,
        score_1_sup_inclusive: true, score_2_sup_inclusive: true,
        score_3_sup_inclusive: true, score_4_sup_inclusive: true,
        has_borne_score1: false, has_borne_score5: false,
        inactive_levels: [2],
      }];
      const payload = component.buildMetriquePayload(801, met) as any;
      expect(payload.score_2_inf).toBeNull();
      expect(payload.score_2_sup).toBeNull();
      expect(payload.score_blocks[0].score_2_inf).toBeNull();
      expect(payload.score_blocks[0].score_2_sup).toBeNull();
    });

    it('arrondit les bornes de seuil à 4 décimales dans le payload (#575)', () => {
      const met = component.createEmptyMetrique();
      met.nom_metrique = 'Précision';
      met.scores[3] = { inf: 1.111, sup: 4.12345, val: null, label: '' }; // 5 déc.
      met.score_blocks = [{
        position: 1, intitule: 'b', unite: 'u', logical_op: 'OR',
        group_open: 0, group_close: 0, sens_variation: 'CROISSANT',
        score_1_inf: null, score_1_sup: null,
        score_2_inf: null, score_2_sup: null,
        score_3_inf: null, score_3_sup: 2.111119, // 6 déc.
        score_4_inf: null, score_4_sup: null,
        score_5_inf: null, score_5_sup: null,
        score_1_sup_inclusive: true, score_2_sup_inclusive: true,
        score_3_sup_inclusive: true, score_4_sup_inclusive: true,
        has_borne_score1: false, has_borne_score5: false,
        inactive_levels: [],
      }];
      const payload = component.buildMetriquePayload(801, met) as any;
      const decimals = (n: number) => (n.toString().split('.')[1] || '').length;
      // Une saisie ≤ 4 décimales est préservée.
      expect(payload.score_3_inf).toBe(1.111);
      // Une saisie plus précise est ramenée à 4 décimales (max backend).
      expect(decimals(payload.score_3_sup)).toBeLessThanOrEqual(4);
      expect(payload.score_3_sup).toBeCloseTo(4.1235, 4);
      expect(decimals(payload.score_blocks[0].score_3_sup)).toBeLessThanOrEqual(4);
    });

    it('getScoreRange conserve jusqu\'à 4 décimales (#575)', () => {
      const met: any = {
        type_metrique_mnemonique: 'NUMERIQUE',
        sens_variation: 'CROISSANT',
        score_3_inf: 1.111, score_3_sup: 2.111,
        score_2_sup_inclusive: false, score_3_sup_inclusive: true,
      };
      const range = component.getScoreRange(met, 3);
      expect(range).toContain('1.111');
      expect(range).toContain('2.111');
      expect(range).not.toContain('1.11 ');
    });

    it('getScoreRange masque un niveau NUMERIQUE inactif (données résiduelles)', () => {
      const met: any = {
        type_metrique_mnemonique: 'NUMERIQUE',
        inactive_levels: [2],
        score_2_inf: 11, score_2_sup: 22,
      };
      expect(component.getScoreRange(met, 2)).toBe('- - -');
    });

    it('should build metrique payload correctly', () => {
      const met = component.createEmptyMetrique();
      met.nom_metrique = 'Test';
      met.unite = 'kg';
      met.ponderation = 0.5;
      const payload = component.buildMetriquePayload(801, met);
      expect(payload.id_indicateur).toBe(801);
      expect(payload.nom_metrique).toBe('Test');
      expect(payload.unite).toBe('kg');
      expect(payload.ponderation).toBe(0.5);
      // Direction, inclusivity and bound checkboxes included for NUMERIQUE
      expect(payload.sens_variation).toBe('CROISSANT');
      expect(payload.score_1_sup_inclusive).toBe(true);
      expect(payload.score_2_sup_inclusive).toBe(true);
      expect(payload.score_3_sup_inclusive).toBe(true);
      expect(payload.score_4_sup_inclusive).toBe(true);
      expect(payload.has_borne_score1).toBe(false);
      expect(payload.has_borne_score5).toBe(false);
    });

    it('should return score range with bracket notation', () => {
      // Level 1: leftBracket always '[', rightBracket ']' when sup_inclusive defaults to true
      const met = { score_1_inf: 0, score_1_sup: 2 };
      expect(component.getScoreRange(met, 1)).toBe('[0\u00A0;\u00A02]');
    });

    it('should return bracket notation with exclusive sup', () => {
      // Level 1 with score_1_sup_inclusive=false -> rightBracket = '['
      const met = { score_1_inf: 0, score_1_sup: 20, score_1_sup_inclusive: false };
      expect(component.getScoreRange(met, 1)).toBe('[0\u00A0;\u00A020[');
    });

    it('should return bracket notation for level 2 with previous inclusive', () => {
      // Level 2: leftBracket depends on score_1_sup_inclusive
      // score_1_sup_inclusive=true -> leftBracket = ']' (exclusive inf)
      const met = { score_2_inf: 20, score_2_sup: 40, score_1_sup_inclusive: true };
      expect(component.getScoreRange(met, 2)).toBe(']20\u00A0;\u00A040]');
    });

    it('should return compact notation for inf only (open upper bound)', () => {
      // Level 1, inf only: ≥ 5
      const met = { score_1_inf: 5 };
      expect(component.getScoreRange(met, 1)).toBe('≥\u00A05');
    });

    it('should return compact notation for sup only (open lower bound)', () => {
      // Level 1, sup only: ≤ 10
      const met = { score_1_sup: 10 };
      expect(component.getScoreRange(met, 1)).toBe('≤\u00A010');
    });

    it('should return compact notation with exclusive sup', () => {
      // Level 1, sup only, exclusive: < 10
      const met = { score_1_sup: 10, score_1_sup_inclusive: false };
      expect(component.getScoreRange(met, 1)).toBe('<\u00A010');
    });

    it('should return dash for no scores', () => {
      expect(component.getScoreRange({}, 1)).toBe('- - -');
    });

    describe('le tableau des métriques dit la même chose que l\'éditeur de grille (#918)', () => {
      const lisible = (v: string) => v.replace(/\u00A0/g, ' ');

      it('niveaux décochés : la limite garde le « inclus dans » choisi', () => {
        // L'issue : « mauvais » et « bon » décochés, 0,3 inclus dans « moyen »,
        // 0,4 inclus dans « très bon ». L'éditeur affichait « 0.3 ≤ x < 0.4 » et
        // « x ≥ 0.4 » ; le tableau, après enregistrement, « ]0.3 ; 0.4[ » et « > 0.4 ».
        const met = {
          type_metrique_mnemonique: 'NUMERIQUE', sens_variation: 'CROISSANT',
          inactive_levels: [2, 4],
          score_1_sup: 0.3, score_1_sup_inclusive: false,
          score_2_sup_inclusive: true,
          score_3_inf: 0.3, score_3_sup: 0.4, score_3_sup_inclusive: false,
          score_4_sup_inclusive: true,
          score_5_inf: 0.4, score_5_sup_inclusive: true,
        };
        expect(lisible(component.getScoreRange(met, 1))).toBe('< 0.3');
        expect(lisible(component.getScoreRange(met, 3))).toBe('[0.3 ; 0.4[');
        expect(lisible(component.getScoreRange(met, 5))).toBe('≥ 0.4');
      });

      it('sens décroissant : la borne basse se lit sur le niveau suivant', () => {
        // Très bon ≤ 10 · bon ]10 ; 20] : 10 appartient à « très bon ».
        const met = {
          type_metrique_mnemonique: 'NUMERIQUE', sens_variation: 'DECROISSANT',
          score_5_sup: 10, score_5_sup_inclusive: true,
          score_4_inf: 10, score_4_sup: 20, score_4_sup_inclusive: true,
          score_3_inf: 20, score_3_sup_inclusive: false,
        };
        expect(lisible(component.getScoreRange(met, 5))).toBe('≤ 10');
        expect(lisible(component.getScoreRange(met, 4))).toBe(']10 ; 20]');
        expect(lisible(component.getScoreRange(met, 3))).toBe('> 20');
      });
    });
  });

  // =========================================================================
  // Objectifs opérationnels (OO)
  // =========================================================================

  describe('objectifs opérationnels', () => {
    beforeEach(() => setup());

    const mockOo: ObjectifOperationnel = {
      id_oo: 1001, pressions: [{id_pression: 301, libelle: 'Pression Urbaine'}], pression_ids: [301], libelle: 'OO Test', date_ajout: '', date_maj: '',
    };

    it('should toggle OO expanded state', () => {
      expect(component.isOoExpanded(1001)).toBe(false);
      component.toggleOo(1001);
      expect(component.isOoExpanded(1001)).toBe(true);
      component.toggleOo(1001);
      expect(component.isOoExpanded(1001)).toBe(false);
    });

    it('should start adding OO and reset pression ids', () => {
      component.newOoPressionIds = [301];
      component.startAddOo();
      expect(component.addingOo()).toBe(true);
      expect(component.newOoLibelle).toBe('');
      expect(component.newOoPressionIds).toEqual([]);
    });

    it('should cancel adding OO and reset pression ids', () => {
      component.startAddOo();
      component.newOoLibelle = 'Test';
      component.newOoPressionIds = [301];
      component.cancelAddOo();
      expect(component.addingOo()).toBe(false);
      expect(component.newOoLibelle).toBe('');
      expect(component.newOoPressionIds).toEqual([]);
    });

    it('should call createObjectifOperationnel on save', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      component.newOoLibelle = 'Nouvel OO';
      component.newOoDescription = 'Desc OO';
      component.newOoPressionIds = [301];
      component.saveOo();

      expect(mockEnjeuService.createObjectifOperationnel).toHaveBeenCalledWith(expect.objectContaining({
        pression_ids: [301],
        libelle: 'Nouvel OO',
        description: 'Desc OO',
      }));
    });

    it('should not save OO with empty libelle', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      component.newOoLibelle = '   ';
      component.newOoPressionIds = [301];
      component.saveOo();
      expect(mockEnjeuService.createObjectifOperationnel).not.toHaveBeenCalled();
    });

    it('should not save OO without pression', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      component.newOoLibelle = 'Nouvel OO';
      component.newOoPressionIds = [];
      component.saveOo();
      expect(mockEnjeuService.createObjectifOperationnel).not.toHaveBeenCalled();
    });

    it('should start editing OO with pre-filled values', () => {
      component.startEditOo(mockOo);
      expect(component.editingOoId()).toBe(1001);
      expect(component.editOoLibelle).toBe('OO Test');
    });

    it('should cancel editing OO', () => {
      component.startEditOo(mockOo);
      component.cancelEditOo();
      expect(component.editingOoId()).toBeNull();
      expect(component.editOoLibelle).toBe('');
    });

    it('should call updateObjectifOperationnel on save edit', () => {
      component.startEditOo(mockOo);
      component.editOoLibelle = 'OO modifié';
      component.saveEditOo(mockOo);
      expect(mockEnjeuService.updateObjectifOperationnel).toHaveBeenCalledWith(1001, expect.objectContaining({
        pression_ids: [301],
        libelle: 'OO modifié',
        numero_manuel: null,
      }));
    });

    it('should send numero_manuel when a fixed number is set (#526)', () => {
      component.startEditOo(mockOo);
      component.editOoLibelle = 'OO fixé';
      component.editOoNumero = 3;
      component.saveEditOo(mockOo);
      expect(mockEnjeuService.updateObjectifOperationnel).toHaveBeenCalledWith(1001, expect.objectContaining({
        numero_manuel: 3,
      }));
    });

    it('should reset numero_manuel to null when field is cleared/zero (#526)', () => {
      component.startEditOo(mockOo);
      component.editOoLibelle = 'OO auto';
      component.editOoNumero = 0;
      component.saveEditOo(mockOo);
      expect(mockEnjeuService.updateObjectifOperationnel).toHaveBeenCalledWith(1001, expect.objectContaining({
        numero_manuel: null,
      }));
    });

    it('should not save edit OO with empty libelle', () => {
      component.startEditOo(mockOo);
      component.editOoLibelle = '   ';
      component.saveEditOo(mockOo);
      expect(mockEnjeuService.updateObjectifOperationnel).not.toHaveBeenCalled();
    });

    it('should not save edit OO without pression', () => {
      component.startEditOo(mockOo);
      component.editOoLibelle = 'OO modifié';
      component.editOoPressionIds = [];
      component.saveEditOo(mockOo);
      expect(mockEnjeuService.updateObjectifOperationnel).not.toHaveBeenCalled();
    });

    it('should reset editing state after successful OO update', () => {
      component.startEditOo(mockOo);
      component.editOoLibelle = 'Modifié';
      component.saveEditOo(mockOo);
      expect(component.editingOoId()).toBeNull();
    });

    it('signale en message court OO update error (#860)', () => {
      mockEnjeuService.updateObjectifOperationnel.mockReturnValue(throwError(() => new Error('fail')));
      component.startEditOo(mockOo);
      component.editOoLibelle = 'Modifié';
      component.saveEditOo(mockOo);
      // #860 — l'échec d'une écriture ne remplace plus l'arborescence : message court.
      expect(component.errorMessage()).toBeNull();
      expect(mockSnackBarOpen).toHaveBeenCalled();
    });

    it('should call deleteObjectifOperationnel after confirm', () => {
      const mockDialogRef = { afterClosed: () => of(true) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteOo(mockOo);
      expect(mockEnjeuService.deleteObjectifOperationnel).toHaveBeenCalledWith(1001);
    });

    it('should not delete OO when dialog cancelled', () => {
      const mockDialogRef = { afterClosed: () => of(false) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteOo(mockOo);
      expect(mockEnjeuService.deleteObjectifOperationnel).not.toHaveBeenCalled();
    });
  });

  // =========================================================================
  // Résultats attendus (RA)
  // =========================================================================

  describe('résultats attendus', () => {
    beforeEach(() => setup());

    const mockOo: ObjectifOperationnel = {
      id_oo: 1001, pressions: [{id_pression: 301, libelle: 'Pression Urbaine'}], pression_ids: [301], libelle: 'OO Test', date_ajout: '', date_maj: '',
    };
    const mockRa: ResultatAttendu = {
      id_ra: 1101, id_oo: 1001, libelle: 'RA Test', date_ajout: '', date_maj: '',
    };

    it('should start adding RA', () => {
      component.startAddRa(1001);
      expect(component.addingRaForOo()).toBe(1001);
      expect(component.newRaLibelle).toBe('');
    });

    it('should cancel adding RA', () => {
      component.startAddRa(1001);
      component.newRaLibelle = 'Test';
      component.cancelAddRa();
      expect(component.addingRaForOo()).toBeNull();
      expect(component.newRaLibelle).toBe('');
    });

    it('should call createResultatAttendu on save', () => {
      component.newRaLibelle = 'Nouveau RA';
      component.newRaDescription = 'Desc';
      component.saveRa(mockOo);

      expect(mockEnjeuService.createResultatAttendu).toHaveBeenCalledWith({
        id_oo: 1001,
        libelle: 'Nouveau RA',
        description: 'Desc',
      });
    });

    it('should not save RA with empty libelle', () => {
      component.newRaLibelle = '   ';
      component.saveRa(mockOo);
      expect(mockEnjeuService.createResultatAttendu).not.toHaveBeenCalled();
    });

    it('should start editing RA with pre-filled values', () => {
      component.startEditRa(mockRa);
      expect(component.editingRaId()).toBe(1101);
      expect(component.editRaLibelle).toBe('RA Test');
    });

    it('should cancel editing RA', () => {
      component.startEditRa(mockRa);
      component.cancelEditRa();
      expect(component.editingRaId()).toBeNull();
      expect(component.editRaLibelle).toBe('');
    });

    it('should call updateResultatAttendu on save edit', () => {
      component.startEditRa(mockRa);
      component.editRaLibelle = 'RA modifié';
      component.saveEditRa(mockRa);
      expect(mockEnjeuService.updateResultatAttendu).toHaveBeenCalledWith(1101, {
        libelle: 'RA modifié',
        description: undefined,
      });
    });

    it('should not save edit RA with empty libelle', () => {
      component.startEditRa(mockRa);
      component.editRaLibelle = '   ';
      component.saveEditRa(mockRa);
      expect(mockEnjeuService.updateResultatAttendu).not.toHaveBeenCalled();
    });

    it('should reset editing state after successful RA update', () => {
      component.startEditRa(mockRa);
      component.editRaLibelle = 'Modifié';
      component.saveEditRa(mockRa);
      expect(component.editingRaId()).toBeNull();
    });

    it('signale en message court RA update error (#860)', () => {
      mockEnjeuService.updateResultatAttendu.mockReturnValue(throwError(() => new Error('fail')));
      component.startEditRa(mockRa);
      component.editRaLibelle = 'Modifié';
      component.saveEditRa(mockRa);
      // #860 — l'échec d'une écriture ne remplace plus l'arborescence : message court.
      expect(component.errorMessage()).toBeNull();
      expect(mockSnackBarOpen).toHaveBeenCalled();
    });

    it('should call deleteResultatAttendu after confirm', () => {
      const mockDialogRef = { afterClosed: () => of(true) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteRa(mockRa);
      expect(mockEnjeuService.deleteResultatAttendu).toHaveBeenCalledWith(1101);
    });

    it('should not delete RA when dialog cancelled', () => {
      const mockDialogRef = { afterClosed: () => of(false) } as MatDialogRef<any>;
      mockDialogOpen = jest.spyOn(MatDialog.prototype, 'open').mockReturnValue(mockDialogRef);
      component.deleteRa(mockRa);
      expect(mockEnjeuService.deleteResultatAttendu).not.toHaveBeenCalled();
    });
  });

  // =========================================================================
  // Boutons « Je n'ai pas de … » (#523)
  // =========================================================================

  describe('boutons « Je n\'ai pas de … » (#523)', () => {
    beforeEach(() => setup());

    const placeholder = 'enjeux.undefined.label';

    it('createUndefinedFacteur crée un facteur « Non défini » et affiche la préconisation', () => {
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      component.createUndefinedFacteur();
      expect(mockEnjeuService.createFacteurInfluence).toHaveBeenCalledWith({
        id_enjeu: 1,
        libelle: placeholder,
      });
      expect(mockSnackBarOpen).toHaveBeenCalled();
    });

    it('createUndefinedPression crée une pression « Non défini »', () => {
      const facteur: FacteurInfluence = {
        id_facteur_influence: 101, id_enjeu: 1, libelle: 'F', date_ajout: '', date_maj: '',
      };
      component.createUndefinedPression(facteur);
      expect(mockEnjeuService.createPression).toHaveBeenCalledWith({
        id_facteur_influence: 101,
        libelle: placeholder,
      });
    });

    it('createUndefinedNe crée un niveau d\'exigence « Non défini »', () => {
      const olt: ObjectifLongTerme = {
        id_olt: 501, id_enjeu: 1, libelle: 'OLT', date_ajout: '', date_maj: '',
      };
      component.createUndefinedNe(olt);
      expect(mockEnjeuService.createNiveauExigence).toHaveBeenCalledWith({
        id_olt: 501,
        libelle: placeholder,
      });
    });

    it('createUndefinedRa crée un résultat attendu « Non défini »', () => {
      const oo: ObjectifOperationnel = {
        id_oo: 1001, pressions: [], pression_ids: [], libelle: 'OO', date_ajout: '', date_maj: '',
      };
      component.createUndefinedRa(oo);
      expect(mockEnjeuService.createResultatAttendu).toHaveBeenCalledWith({
        id_oo: 1001,
        libelle: placeholder,
      });
    });

    it('createUndefinedIndicateur crée un indicateur d\'état « Non défini » sur le NE', () => {
      const ne: NiveauExigence = {
        id_ne: 701, id_olt: 501, libelle: 'NE', date_ajout: '', date_maj: '',
      };
      component.createUndefinedIndicateur(ne);
      expect(mockEnjeuService.createIndicateur).toHaveBeenCalledWith({
        id_ne: 701,
        nom_indicateur: placeholder,
        est_standardise: false,
      });
    });

    it('createUndefinedIndicateurForRa crée un indicateur de pression « Non défini » sur le RA', () => {
      const ra: ResultatAttendu = {
        id_ra: 1101, id_oo: 1001, libelle: 'RA', date_ajout: '', date_maj: '',
      };
      component.createUndefinedIndicateurForRa(ra);
      expect(mockEnjeuService.createIndicateur).toHaveBeenCalledWith({
        id_resultat_attendu: 1101,
        nom_indicateur: placeholder,
        est_standardise: false,
      });
    });

    it('signale en message court que la création du placeholder échoue (#860)', () => {
      mockEnjeuService.createNiveauExigence.mockReturnValue(throwError(() => new Error('fail')));
      const olt: ObjectifLongTerme = {
        id_olt: 501, id_enjeu: 1, libelle: 'OLT', date_ajout: '', date_maj: '',
      };
      component.createUndefinedNe(olt);
      // #860 — l'échec d'une écriture ne remplace plus l'arborescence : message court.
      expect(component.errorMessage()).toBeNull();
      expect(mockSnackBarOpen).toHaveBeenCalled();
    });
  });

  // =========================================================================
  // Error handling
  // =========================================================================

  describe('error handling', () => {
    it('should set errorMessage on loadPlanData failure', () => {
      const errorEnjeuService = {
        getPlanEnjeux: jest.fn().mockReturnValue(throwError(() => new Error('Network error'))),
        currentPlanEnjeux: jest.fn().mockReturnValue(null),
        updatePlanEnjeuxCache: jest.fn(),
      } as any;
      const errorAdminService = {
        getPlanBySlug: jest.fn().mockReturnValue(of({ id_pg: 10, nom: 'Plan Test', annee_debut: null, annee_fin: null })),
        getNomenclaturesByType: jest.fn().mockReturnValue(of([])),
        getPlan: jest.fn().mockReturnValue(of({ referents: [] })),
      };

      routeParamsSubject = new Subject<any>();

      TestBed.resetTestingModule();
      TestBed.configureTestingModule({
        imports: [
          EnjeuxListComponent,
          NoopAnimationsModule,
          HttpClientTestingModule,
          RouterTestingModule,
          TranslateModule.forRoot({
            loader: { provide: TranslateLoader, useClass: FakeTranslateLoader },
          }),
        ],
        providers: [
          {
            provide: ActivatedRoute, useValue: {
              snapshot: { paramMap: { get: () => null } },
              parent: { snapshot: { paramMap: { get: (key: string) => key === 'slug' ? 'plan-test' : null } } },
              params: routeParamsSubject.asObservable(),
              queryParamMap: of(convertToParamMap({})),
              fragment: of(null),
            }
          },
          { provide: EnjeuService, useValue: errorEnjeuService },
          { provide: AdminService, useValue: errorAdminService },
        ],
      }).compileComponents();

      const fix = TestBed.createComponent(EnjeuxListComponent);
      fix.detectChanges();

      expect(fix.componentInstance.errorMessage()).toBeTruthy();
      expect(fix.componentInstance.isLoading()).toBe(false);
    });
  });

  // =========================================================================
  // #249 / #261 — Drag-and-drop reorder
  // =========================================================================
  describe('drag-and-drop reorder', () => {
    function dropEvent(previousIndex: number, currentIndex: number): any {
      return { previousIndex, currentIndex };
    }

    it('onEnjeuDrop calls ReorderService.reorder with planId and ordered ids', () => {
      setup();
      component['planId'].set(10);
      // Override planEnjeuxData to ensure enjeux() returns at least 2 items
      const reorderSpy = jest.spyOn(component['reorderService'], 'reorder').mockReturnValue(of({ updated: 2 }));

      component.onEnjeuDrop(dropEvent(0, 1));

      expect(reorderSpy).toHaveBeenCalledWith(
        'enjeux',
        expect.objectContaining({
          parent_id: 10,
          // 2 enjeux dans le mock : id_enjeu 1 et 3 ; après swap → [3, 1]
          ordered_ids: [3, 1],
        }),
      );
      reorderSpy.mockRestore();
    });

    it('onEnjeuDrop rolls back (reloads data) when reorder API fails', () => {
      setup();
      component['planId'].set(10);
      const reorderSpy = jest.spyOn(component['reorderService'], 'reorder').mockReturnValue(
        throwError(() => new Error('boom')),
      );
      // Reset the call count for loadPlanData via getPlanEnjeux
      mockEnjeuService.getPlanEnjeux.mockClear();

      component.onEnjeuDrop(dropEvent(0, 1));

      expect(reorderSpy).toHaveBeenCalled();
      // Rollback : nouveau fetch des données (silent=true)
      expect(mockEnjeuService.getPlanEnjeux).toHaveBeenCalled();
      reorderSpy.mockRestore();
    });

    it('onIndicateurNeDrop forwards parent_type=ne for indicators of a NE', () => {
      setup();
      const reorderSpy = jest.spyOn(component['reorderService'], 'reorder').mockReturnValue(of({ updated: 2 }));

      const ne = {
        id_ne: 99,
        indicateurs: [
          { id_indicateur: 10, nom_indicateur: 'A' },
          { id_indicateur: 11, nom_indicateur: 'B' },
        ],
      } as any;

      component.onIndicateurNeDrop(dropEvent(0, 1), ne);

      expect(reorderSpy).toHaveBeenCalledWith(
        'indicateurs',
        expect.objectContaining({
          parent_id: 99,
          ordered_ids: [11, 10],
          parent_type: 'ne',
        }),
      );
      reorderSpy.mockRestore();
    });

    it('onIndicateurRaDrop forwards parent_type=ra for indicators of a RA', () => {
      setup();
      const reorderSpy = jest.spyOn(component['reorderService'], 'reorder').mockReturnValue(of({ updated: 2 }));

      const ra = {
        id_ra: 77,
        indicateurs: [
          { id_indicateur: 20, nom_indicateur: 'A' },
          { id_indicateur: 21, nom_indicateur: 'B' },
        ],
      } as any;

      component.onIndicateurRaDrop(dropEvent(0, 1), ra);

      expect(reorderSpy).toHaveBeenCalledWith(
        'indicateurs',
        expect.objectContaining({
          parent_id: 77,
          ordered_ids: [21, 20],
          parent_type: 'ra',
        }),
      );
      reorderSpy.mockRestore();
    });

    it('isAnyInlineEditActive locks drag while an inline edit form is open (#559)', () => {
      setup();
      expect(component.isAnyInlineEditActive()).toBe(false);

      component.editingOltId.set(42);
      expect(component.isAnyInlineEditActive()).toBe(true);

      component.editingOltId.set(null);
      expect(component.isAnyInlineEditActive()).toBe(false);

      component.editingIndicateurId.set(7);
      expect(component.isAnyInlineEditActive()).toBe(true);
      component.editingIndicateurId.set(null);
    });

    it('onOperationDrop forwards parent_type=indicateur for actions of an indicator (#544)', () => {
      setup();
      const reorderSpy = jest.spyOn(component['reorderService'], 'reorder').mockReturnValue(of({ updated: 2 }));

      const ind = {
        id_indicateur: 55,
        operations: [
          { id_operation: 30, libelle: 'CS1' },
          { id_operation: 31, libelle: 'CS2' },
        ],
      } as any;

      component.onOperationDrop(dropEvent(0, 1), ind);

      expect(reorderSpy).toHaveBeenCalledWith(
        'operations',
        expect.objectContaining({
          parent_id: 55,
          ordered_ids: [31, 30],
          parent_type: 'indicateur',
        }),
      );
      reorderSpy.mockRestore();
    });

    it('does not call reorder API when previous and current index are equal (no-op)', () => {
      setup();
      component['planId'].set(10);
      const reorderSpy = jest.spyOn(component['reorderService'], 'reorder');

      component.onEnjeuDrop(dropEvent(1, 1));

      expect(reorderSpy).not.toHaveBeenCalled();
      reorderSpy.mockRestore();
    });

    // #472 — déplacement de pression entre facteurs d'influence
    it('onPressionDrop reorders within the same facteur (same container)', () => {
      setup();
      const reorderSpy = jest.spyOn(component['reorderService'], 'reorder').mockReturnValue(of({ updated: 2 }));
      const facteur = {
        id_facteur_influence: 5,
        pressions: [{ id_pression: 1 }, { id_pression: 2 }],
      } as any;
      const sameContainer = { data: facteur.pressions };
      const event = {
        previousIndex: 0,
        currentIndex: 1,
        previousContainer: sameContainer,
        container: sameContainer,
      } as any;

      component.onPressionDrop(event, facteur);

      expect(reorderSpy).toHaveBeenCalledWith(
        'pressions',
        expect.objectContaining({ parent_id: 5, ordered_ids: [2, 1] }),
      );
      reorderSpy.mockRestore();
    });

    it('onPressionDrop moves a pression to another facteur (cross container)', () => {
      setup();
      const moveSpy = jest.spyOn(component['reorderService'], 'movePression').mockReturnValue(of({}));
      const targetFacteur = { id_facteur_influence: 8, pressions: [] } as any;
      const event = {
        previousIndex: 0,
        currentIndex: 0,
        previousContainer: { data: [{ id_pression: 42 }] },
        container: { data: targetFacteur.pressions },
      } as any;

      component.onPressionDrop(event, targetFacteur);

      expect(moveSpy).toHaveBeenCalledWith(42, { new_facteur_id: 8, position: 0 });
      moveSpy.mockRestore();
    });

    // #472 (2e retour de test) — après le déplacement, l'onglet « Stratégie
    // opérationnelle » annonçait encore l'ANCIEN facteur sous l'OO rattaché à
    // la pression, jusqu'à un rechargement complet de la page. En cause : l'OO
    // porte sa propre copie légère de la pression, que le transfert du CDK ne
    // touche pas.
    it('met à jour le facteur affiché sous les OO après un déplacement de pression', () => {
      setup();
      const moveSpy = jest.spyOn(component['reorderService'], 'movePression').mockReturnValue(of({}));

      const enjeu = component.enjeux().find(e => e.id_enjeu === 1)!;
      const source = enjeu.facteurs_influence!.find(f => f.id_facteur_influence === 101)!;
      const cible = enjeu.facteurs_influence!.find(f => f.id_facteur_influence === 102)!;
      // Le jeu d'essai est partagé par tout le fichier : on travaille sur des
      // copies de listes et on rétablit l'état d'origine à la fin.
      const pressionsSource = source.pressions!;
      const pressionsCible = cible.pressions!;
      const pression = pressionsSource[0];
      const oo = pression.objectifs_operationnels![0];
      const libelleInitial = oo.pressions[0].facteur_influence_libelle;
      // État initial servi par l'API : la copie porte le libellé dénormalisé.
      oo.pressions[0].facteur_influence_libelle = 'Urbanisation';

      try {
        expect(component.uniqueFacteursFromOO(oo)).toEqual(['Urbanisation']);

        const event = {
          previousIndex: 0,
          currentIndex: 0,
          previousContainer: { data: pressionsSource },
          container: { data: pressionsCible },
        } as any;

        component.onPressionDrop(event, cible);

        expect(moveSpy).toHaveBeenCalledWith(301, { new_facteur_id: 102, position: 0 });
        // Sans recharger la page : l'OO annonce désormais le facteur d'accueil.
        expect(component.uniqueFacteursFromOO(oo)).toEqual(['Agriculture']);
        expect((pression as any).id_facteur_influence).toBe(102);
      } finally {
        oo.pressions[0].facteur_influence_libelle = libelleInitial;
        (pression as any).id_facteur_influence = 101;
        pressionsSource.splice(0, pressionsSource.length, pression);
        pressionsCible.splice(0, pressionsCible.length, ...pressionsCible.filter(p => p.id_pression !== 301));
        moveSpy.mockRestore();
      }
    });

    // #472 (retour de test) — un facteur d'influence SANS pression doit tout de
    // même offrir une cible de dépôt. Sans la zone vide, la droplist fait 0px de
    // haut et le CDK ne la détecte jamais : on peut déplacer une pression vers un
    // facteur déjà rempli, mais pas vers un facteur vide.
    it('renders a drop zone in a facteur with no pression', () => {
      setup();
      jest.spyOn(component, 'canEditPlan').mockReturnValue(true);

      const enjeu = component.enjeux().find(e => e.id_enjeu === 1)!;
      const originalFacteurs = enjeu.facteurs_influence;
      enjeu.facteurs_influence = [
        ...(originalFacteurs || []),
        {
          id_facteur_influence: 103, id_enjeu: 1, libelle: 'Facteur vide',
          pressions: [], nb_pressions: 0, date_ajout: '', date_maj: '',
        } as any,
      ];

      try {
        component.selectedEnjeuSlug.set(enjeu.slug ?? null);
        component.toggleFacteur(103);
        component.toggleFacteur(101);
        fixture.detectChanges();

        const emptyDroplist = fixture.nativeElement.querySelector('#pressions-droplist-103');
        expect(emptyDroplist).toBeTruthy();
        // La classe --empty porte le min-height qui rend la zone survolable.
        expect(emptyDroplist.classList).toContain('pressions-droplist--empty');
        expect(emptyDroplist.querySelector('.droplist-empty-hint')).toBeTruthy();

        // Contre-exemple : un facteur qui a déjà une pression n'affiche pas la zone.
        const filledDroplist = fixture.nativeElement.querySelector('#pressions-droplist-101');
        expect(filledDroplist.classList).not.toContain('pressions-droplist--empty');
      } finally {
        enjeu.facteurs_influence = originalFacteurs;
      }
    });

    // #621 — le cadre pointillé « Glisser … ici » ne doit plus s'afficher en
    // permanence. La zone reste dans le DOM (le CDK mesure sa hauteur une seule
    // fois, au démarrage du drag), mais ne se dessine qu'en cours de dépôt.
    it('ne peint la zone de dépôt vide que pendant un glisser-déposer (#621)', () => {
      const scss = readFileSync(join(__dirname, 'enjeux-list.component.scss'), 'utf8');
      const emptyRule = scss.slice(
        scss.indexOf('.pressions-droplist--empty,'),
        scss.indexOf('.droplist-empty-hint {'),
      );
      // Au repos : ni bordure ni fond visibles…
      expect(emptyRule).toContain('border: 2px dashed transparent');
      expect(emptyRule).toContain('background-color: transparent');
      // …mais la hauteur est conservée, sinon le CDK n'a plus de cible.
      expect(emptyRule).toMatch(/min-height:\s*\d+px/);
      // Le cadre réapparaît quand une liste connectée reçoit un élément.
      expect(emptyRule).toContain('&.cdk-drop-list-receiving');
      // Le libellé « Glisser … ici » est masqué au repos.
      const hintRule = scss.slice(scss.indexOf('.droplist-empty-hint {'));
      expect(hintRule).toContain('opacity: 0');
      expect(scss).toContain('.cdk-drop-list-receiving > .droplist-empty-hint');
    });

    it('connectedPressionDroplistIds excludes the current facteur', () => {
      setup();
      jest.spyOn(component, 'selectedFacteurs').mockReturnValue([
        { id_facteur_influence: 1 },
        { id_facteur_influence: 2 },
        { id_facteur_influence: 3 },
      ] as any);

      expect(component.connectedPressionDroplistIds(2)).toEqual([
        'pressions-droplist-1',
        'pressions-droplist-3',
      ]);
    });
  });

  // =========================================================================
  // #864 — double clic sur « Enregistrer » : une seule requête
  // =========================================================================
  describe('double clic sur « Enregistrer » (#864)', () => {
    type Cas = { nom: string; service: string; preparer: () => void; enregistrer: () => void };
    const cas: Cas[] = [
      { nom: 'facteur', service: 'createFacteurInfluence',
        preparer: () => { component['selectedEnjeuSlug'].set('protection-zones-humides'); component.newFacteurLibelle = 'F'; },
        enregistrer: () => component.saveFacteurInfluence() },
      { nom: 'pression', service: 'createPression',
        preparer: () => { component.newPressionLibelle = 'P'; },
        enregistrer: () => component.savePression({ id_facteur_influence: 101 } as any) },
      { nom: 'OLT', service: 'createObjectifLongTerme',
        preparer: () => { component['selectedEnjeuSlug'].set('protection-zones-humides'); component.newOltLibelle = 'O'; },
        enregistrer: () => component.saveOlt() },
      { nom: 'niveau d\'exigence', service: 'createNiveauExigence',
        preparer: () => { component.newNeLibelle = 'N'; },
        enregistrer: () => component.saveNe({ id_olt: 501 } as any) },
      { nom: 'indicateur d\'état', service: 'createIndicateur',
        preparer: () => { component.newIndicateurNom = 'I'; },
        enregistrer: () => component.saveIndicateur({ id_ne: 701 } as any) },
      { nom: 'OO', service: 'createObjectifOperationnel',
        preparer: () => { component['selectedEnjeuSlug'].set('protection-zones-humides'); component.newOoLibelle = 'OO'; component.newOoPressionIds = [301]; },
        enregistrer: () => component.saveOo() },
      { nom: 'résultat attendu', service: 'createResultatAttendu',
        preparer: () => { component.newRaLibelle = 'R'; },
        enregistrer: () => component.saveRa({ id_oo: 1001 } as any) },
      { nom: 'indicateur de pression', service: 'createIndicateur',
        preparer: () => { component.newOoIndicateurNom = 'IP'; component.ooIndicateurFormMetriques = []; },
        enregistrer: () => component.saveIndicateurForRa({ id_ra: 1101 } as any) },
      { nom: '« Je n\'ai pas de facteur »', service: 'createFacteurInfluence',
        preparer: () => { component['selectedEnjeuSlug'].set('protection-zones-humides'); },
        enregistrer: () => component.createUndefinedFacteur() },
      { nom: '« Je n\'ai pas de résultat attendu »', service: 'createResultatAttendu',
        preparer: () => undefined,
        enregistrer: () => component.createUndefinedRa({ id_oo: 1001 } as any) },
    ];

    beforeEach(() => setup());

    for (const c of cas) {
      it(`${c.nom} : un second clic pendant l'envoi n'envoie rien, l'envoi fini le permet de nouveau`, () => {
        const reponse = new Subject<any>();
        mockEnjeuService[c.service].mockReturnValue(reponse.asObservable());
        c.preparer();
        c.enregistrer();
        c.preparer();
        c.enregistrer();
        expect(mockEnjeuService[c.service]).toHaveBeenCalledTimes(1);

        reponse.error({ status: 500 });
        mockEnjeuService[c.service].mockReturnValue(new Subject<any>().asObservable());
        c.preparer();
        c.enregistrer();
        expect(mockEnjeuService[c.service]).toHaveBeenCalledTimes(2);
      });
    }

    it('#860 — un refus de l\'API s\'affiche avec son motif, sans remplacer l\'arborescence', () => {
      mockEnjeuService['createObjectifLongTerme'].mockReturnValue(throwError(() => new HttpErrorResponse({
        status: 400, error: { libelle: ['Un objectif porte déjà ce libellé.'] },
      })));
      component['selectedEnjeuSlug'].set('protection-zones-humides');
      component.newOltLibelle = 'Doublon';
      component.saveOlt();
      expect(mockSnackBarOpen).toHaveBeenCalledWith('Un objectif porte déjà ce libellé.', expect.anything(), expect.anything());
      expect(component.errorMessage()).toBeNull();
    });

    it('le bouton « Enregistrer » de chaque création est désactivé pendant l\'envoi', () => {
      const gabarit = readFileSync(join(__dirname, 'enjeux-list.component.html'), 'utf8');
      const appels = ['saveFacteurInfluence()', 'savePression(', 'saveOlt()', 'saveNe(', 'saveOo()', 'saveRa('];
      for (const appel of appels) {
        const boutons = gabarit.match(new RegExp(`<button[^>]*\\(click\\)="${appel.replace(/[()]/g, '\\$&')}[^>]*>`, 'g')) ?? [];
        expect(boutons.length).toBeGreaterThan(0);
        for (const bouton of boutons) {
          expect(bouton).toContain('envoiEnCours(');
        }
      }
    });
  });
});

describe('EnjeuxListComponent — partage/copie d\'une action (#585)', () => {
  let component: EnjeuxListComponent;
  let fixture: ComponentFixture<EnjeuxListComponent>;

  /**
   * Plan minimal couvrant les deux branches : un indicateur d'état (via NE) et
   * un indicateur de réponse (via RA), chacun porteur de métriques.
   */
  const planData = {
    plan: { id_pg: 1, nom: 'Plan', slug: 'plan-test', statut: 'draft' },
    enjeux: [
      {
        id_enjeu: 1,
        libelle: 'Enjeu A',
        objectifs_long_terme: [
          {
            id_olt: 10,
            libelle: 'OLT 1',
            niveaux_exigence: [
              {
                id_ne: 100,
                libelle: 'NE 1',
                indicateurs: [
                  {
                    id_indicateur: 1000,
                    nom_indicateur: 'Surface de roselière',
                    metriques: [
                      { id_metrique: 1, nom_metrique: 'Surface (ha)' },
                      { id_metrique: 2, nom_metrique: 'Recouvrement (%)' },
                      { id_metrique: 3, nom_metrique: '   ' },
                    ],
                  },
                ],
              },
            ],
          },
        ],
        facteurs_influence: [
          {
            id_facteur_influence: 20,
            libelle: 'FI 1',
            pressions: [
              {
                id_pression: 30,
                libelle: 'Pression 1',
                objectifs_operationnels: [
                  {
                    id_oo: 40,
                    libelle: 'OO 1',
                    resultats_attendus: [
                      {
                        id_ra: 50,
                        libelle: 'RA 1',
                        indicateurs: [
                          {
                            id_indicateur: 2000,
                            nom_indicateur: 'Pression de pâturage',
                            metriques: [{ id_metrique: 4, nom_metrique: 'Charge (UGB)' }],
                          },
                        ],
                      },
                    ],
                  },
                ],
              },
            ],
          },
        ],
      },
    ],
    fcr: [],
  };

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [
        EnjeuxListComponent,
        NoopAnimationsModule,
        HttpClientTestingModule,
        RouterTestingModule,
        TranslateModule.forRoot(),
      ],
      providers: [
        {
          provide: ActivatedRoute,
          useValue: {
            params: of({}),
            queryParams: of({}),
            queryParamMap: of(convertToParamMap({})),
            fragment: of(null),
            snapshot: { paramMap: new Map(), queryParamMap: new Map() },
            parent: { params: of({ slug: 'plan-test' }), snapshot: { paramMap: new Map() } },
          },
        },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(EnjeuxListComponent);
    component = fixture.componentInstance;
    component['planEnjeuxData'].set(planData as never);
  });

  const targets = () => component['operationShareTargets']({ id_operation: 7, libelle: 'Action' } as never);

  it('propose les indicateurs des deux branches avec leur contexte', () => {
    const t = targets();
    expect(t.map(i => i.id_indicateur)).toEqual([1000, 2000]);
    expect(t[0].contexte).toBe('Enjeu A › NE 1');
    expect(t[1].contexte).toBe('Enjeu A › RA 1');
  });

  it('écarte les métriques sans nom', () => {
    expect(targets()[0].metriques.map(m => m.id_metrique)).toEqual([1, 2]);
  });

  it('écarte les métriques auxquelles l\'action est déjà liée', () => {
    const t = component['operationShareTargets']({
      id_operation: 7,
      libelle: 'Action',
      metriques: [{ id_metrique: 1, nom_metrique: 'Surface (ha)' }],
    } as never);
    expect(t[0].metriques.map(m => m.id_metrique)).toEqual([2]);
  });

  it('masque l\'indicateur porteur quand il n\'offre plus aucune métrique libre', () => {
    const t = component['operationShareTargets']({
      id_operation: 7,
      libelle: 'Action',
      id_indicateur: 2000,
      metriques: [{ id_metrique: 4, nom_metrique: 'Charge (UGB)' }],
    } as never);
    expect(t.map(i => i.id_indicateur)).toEqual([1000]);
  });

  it('isOperationShared ne vaut que pour une action liée à plusieurs métriques', () => {
    expect(component.isOperationShared({ metriques: [] } as never)).toBe(false);
    // #765 — métriques nommées : le badge compte les métriques affichées.
    expect(component.isOperationShared({ metriques: [{ id_metrique: 1, nom_metrique: 'A' }] } as never)).toBe(false);
    expect(component.isOperationShared({
      metriques: [{ id_metrique: 1, nom_metrique: 'A' }, { id_metrique: 2, nom_metrique: 'B' }],
    } as never)).toBe(true);
  });

  it('#765 — une métrique d\'indicateur de réponse ne rend pas l\'action « liée à plusieurs métriques »', () => {
    const op = {
      metriques: [
        { id_metrique: 1, nom_metrique: 'Surface en bon état (ha)', indicateur_type: 'ETAT' },
        { id_metrique: 2, nom_metrique: 'Clôtures posées', indicateur_type: 'REPONSE' },
      ],
    } as never;
    expect(component.isOperationShared(op)).toBe(false);
  });
});

describe('EnjeuxListComponent — déplacement d\'une action entre indicateurs (#586)', () => {
  let component: EnjeuxListComponent;
  let fixture: ComponentFixture<EnjeuxListComponent>;
  let moveOperation: jest.SpyInstance;
  let reorderOperations: jest.SpyInstance;
  let dialogOpen: jest.SpyInstance;

  const planData = {
    plan: { id_pg: 1, nom: 'Plan', slug: 'plan-test', statut: 'draft' },
    enjeux: [
      {
        id_enjeu: 1,
        slug: 'enjeu-a',
        libelle: 'Enjeu A',
        objectifs_long_terme: [
          {
            id_olt: 10,
            libelle: 'OLT 1',
            niveaux_exigence: [
              {
                id_ne: 100,
                libelle: 'NE 1',
                indicateurs: [
                  { id_indicateur: 1000, nom_indicateur: 'IND état 1', metriques: [], operations: [] },
                  { id_indicateur: 1001, nom_indicateur: 'IND état 2', metriques: [], operations: [] },
                ],
              },
            ],
          },
        ],
        facteurs_influence: [
          {
            id_facteur_influence: 20,
            libelle: 'FI 1',
            pressions: [
              {
                id_pression: 30,
                libelle: 'Pression 1',
                objectifs_operationnels: [
                  {
                    id_oo: 40,
                    libelle: 'OO 1',
                    resultats_attendus: [
                      {
                        id_ra: 50,
                        libelle: 'RA 1',
                        indicateurs: [
                          { id_indicateur: 2000, nom_indicateur: 'IND réponse', metriques: [], operations: [] },
                        ],
                      },
                    ],
                  },
                ],
              },
            ],
          },
        ],
      },
    ],
    fcr: [],
  };

  /**
   * Simule un drop cdk entre deux conteneurs (ou dans le même).
   * `sourceIndicateurId` alimente l'id de la droplist quittée : c'est de là que
   * le composant tire `from_indicateur_id` (#586).
   */
  const dropEvent = (
    sourceList: unknown[],
    targetList: unknown[],
    previousIndex = 0,
    currentIndex = 0,
    sourceIndicateurId = 999,
  ) => {
    const container = { data: targetList, id: 'operations-droplist-target' };
    const previousContainer = sourceList === targetList
      ? container
      : { data: sourceList, id: `operations-droplist-${sourceIndicateurId}` };
    return { previousContainer, container, previousIndex, currentIndex } as never;
  };

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [
        EnjeuxListComponent,
        NoopAnimationsModule,
        HttpClientTestingModule,
        RouterTestingModule,
        TranslateModule.forRoot(),
      ],
      providers: [
        {
          provide: ActivatedRoute,
          useValue: {
            params: of({}),
            queryParams: of({}),
            queryParamMap: of(convertToParamMap({})),
            fragment: of(null),
            snapshot: { paramMap: new Map(), queryParamMap: new Map() },
            parent: { params: of({ slug: 'plan-test' }), snapshot: { paramMap: new Map() } },
          },
        },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(EnjeuxListComponent);
    component = fixture.componentInstance;
    component['planEnjeuxData'].set(planData as never);
    component['selectedEnjeuSlug'].set('enjeu-a');

    const reorderService = component['reorderService'];
    moveOperation = jest.spyOn(reorderService, 'moveOperation').mockReturnValue(of({}));
    reorderOperations = jest.spyOn(reorderService, 'reorder').mockReturnValue(of({ updated: 0 }));
    jest.spyOn(reorderService, 'getOperationCodes').mockReturnValue(of({}));
    dialogOpen = jest.spyOn(component['dialog'], 'open');
  });

  afterEach(() => jest.restoreAllMocks());

  describe('droplists connectées', () => {
    it('connecte un indicateur d\'état aux autres indicateurs, réponse comprise', () => {
      const ids = component.connectedOperationDroplistIds(1000);
      expect(ids).toContain('operations-droplist-1001');
      expect(ids).toContain('operations-droplist-2000');
    });

    it('n\'inclut jamais le droplist de l\'indicateur courant', () => {
      expect(component.connectedOperationDroplistIds(1000)).not.toContain('operations-droplist-1000');
      expect(component.connectedOperationDroplistIds(2000)).not.toContain('operations-droplist-2000');
    });
  });

  describe('drop', () => {
    it('réordonne sans appeler move quand la cible est le même indicateur', () => {
      const list = [{ id_operation: 1 }, { id_operation: 2 }];
      component.onOperationDrop(dropEvent(list, list, 0, 1), { id_indicateur: 1000, operations: list });

      expect(moveOperation).not.toHaveBeenCalled();
      expect(reorderOperations).toHaveBeenCalled();
    });

    it('déplace sans confirmation une action sans métrique', () => {
      const source = [{ id_operation: 7, metriques: [] }];
      const target: unknown[] = [];
      component.onOperationDrop(dropEvent(source, target, 0, 0), { id_indicateur: 1001, operations: target });

      expect(dialogOpen).not.toHaveBeenCalled();
      expect(moveOperation).toHaveBeenCalledWith(
        7, { new_indicateur_id: 1001, position: 0, from_indicateur_id: 999 });
      expect(target).toHaveLength(1);
      expect(source).toHaveLength(0);
    });

    it('déplace vers un indicateur de réponse (branche opposée)', () => {
      const source = [{ id_operation: 7, metriques: [] }];
      const target: unknown[] = [];
      component.onOperationDrop(dropEvent(source, target, 0, 0), { id_indicateur: 2000, operations: target });

      expect(moveOperation).toHaveBeenCalledWith(
        7, { new_indicateur_id: 2000, position: 0, from_indicateur_id: 999 });
    });

    it('demande confirmation quand des associations de métrique seront perdues', () => {
      dialogOpen.mockReturnValue({ afterClosed: () => of(true) } as never);
      const source = [{
        id_operation: 7,
        metriques: [{ id_metrique: 1, nom_metrique: 'Surface (ha)', indicateur_type: 'ETAT' }],
      }];
      const target: unknown[] = [];

      component.onOperationDrop(dropEvent(source, target, 0, 0), { id_indicateur: 1001, operations: target });

      expect(dialogOpen).toHaveBeenCalled();
      expect(moveOperation).toHaveBeenCalledWith(
        7, { new_indicateur_id: 1001, position: 0, from_indicateur_id: 999 });
    });

    it('transmet l\'indicateur quitté pour ne délier que celui-là (#586)', () => {
      // Une action peut être portée par plusieurs indicateurs (partage #585) :
      // sans cette information, le serveur délierait toutes ses métriques.
      const source = [{ id_operation: 7, metriques: [] }];
      const target: unknown[] = [];

      component.onOperationDrop(
        dropEvent(source, target, 0, 0, 1234),
        { id_indicateur: 1001, operations: target },
      );

      expect(moveOperation).toHaveBeenCalledWith(
        7, expect.objectContaining({ from_indicateur_id: 1234 }));
    });

    it('affiche les métriques du nouvel indicateur après le déplacement (#586)', () => {
      const source = [{ id_operation: 7, metriques: [{ id_metrique: 1 }] }];
      const target: unknown[] = [];
      moveOperation.mockReturnValue(of({
        id_operation: 7,
        metriques: [{ id_metrique: 42, nom_metrique: 'Métrique cible' }],
        id_indicateur: null,
      }) as never);

      component.onOperationDrop(dropEvent(source, target, 0, 0), {
        id_indicateur: 1001, operations: target,
      });

      expect((target[0] as Record<string, any>)['metriques'])
        .toEqual([{ id_metrique: 42, nom_metrique: 'Métrique cible' }]);
    });

    it('n\'effectue aucun déplacement si la confirmation est refusée', () => {
      dialogOpen.mockReturnValue({ afterClosed: () => of(false) } as never);
      const source = [{
        id_operation: 7,
        metriques: [{ id_metrique: 1, nom_metrique: 'Surface (ha)', indicateur_type: 'ETAT' }],
      }];
      const target: unknown[] = [];

      component.onOperationDrop(dropEvent(source, target, 0, 0), { id_indicateur: 1001, operations: target });

      expect(moveOperation).not.toHaveBeenCalled();
      expect(source).toHaveLength(1);
      expect(target).toHaveLength(0);
    });

    it('recharge le plan si le déplacement échoue (rollback)', () => {
      moveOperation.mockReturnValue(throwError(() => new Error('boom')));
      const loadPlanData = jest
        .spyOn(component as unknown as { loadPlanData: (silent?: boolean) => void }, 'loadPlanData')
        .mockImplementation(() => undefined);
      const source = [{ id_operation: 7, metriques: [] }];

      component.onOperationDrop(dropEvent(source, [], 0, 0), { id_indicateur: 1001, operations: [] });

      expect(loadPlanData).toHaveBeenCalledWith(true);
    });
  });
});

// =============================================================================
// #585 — Partage d'un résultat attendu entre plusieurs objectifs opérationnels
// =============================================================================

describe('EnjeuxListComponent — partage d\'un résultat attendu (#585)', () => {
  let fixture: ComponentFixture<EnjeuxListComponent>;
  let component: EnjeuxListComponent;
  let dialogOpen: jest.SpyInstance;

  /** RA 50 porté par l'OO 40 ; RA 51 porté par 40 et PARTAGÉ avec 41. */
  const planData = {
    plan: { id_pg: 1, nom: 'Plan', slug: 'plan-test', statut: 'draft' },
    enjeux: [
      {
        id_enjeu: 1,
        slug: 'enjeu-a',
        libelle: 'Enjeu A',
        objectifs_long_terme: [],
        facteurs_influence: [
          {
            id_facteur_influence: 20,
            libelle: 'FI 1',
            pressions: [
              {
                id_pression: 30,
                libelle: 'Pression 1',
                objectifs_operationnels: [
                  {
                    id_oo: 40,
                    libelle: 'OO 1',
                    numero_affichage: 1,
                    resultats_attendus: [
                      { id_ra: 50, libelle: 'RA simple', id_oo: 40, oo_ids: [40], indicateurs: [] },
                      { id_ra: 51, libelle: 'RA partagé', id_oo: 40, oo_ids: [40, 41], indicateurs: [] },
                    ],
                  },
                  {
                    id_oo: 41,
                    libelle: 'OO 2',
                    numero_affichage: 2,
                    resultats_attendus: [
                      { id_ra: 51, libelle: 'RA partagé', id_oo: 40, oo_ids: [40, 41], indicateurs: [] },
                    ],
                  },
                ],
              },
            ],
          },
        ],
      },
    ],
    fcr: [],
  };

  const raSimple = () => planData.enjeux[0].facteurs_influence[0].pressions[0]
    .objectifs_operationnels[0].resultats_attendus[0] as never;
  const raPartage = () => planData.enjeux[0].facteurs_influence[0].pressions[0]
    .objectifs_operationnels[0].resultats_attendus[1] as never;
  const oo = (index: number) => planData.enjeux[0].facteurs_influence[0]
    .pressions[0].objectifs_operationnels[index] as never;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [
        EnjeuxListComponent,
        NoopAnimationsModule,
        HttpClientTestingModule,
        RouterTestingModule,
        TranslateModule.forRoot(),
      ],
      providers: [
        {
          provide: ActivatedRoute,
          useValue: {
            params: of({}),
            queryParams: of({}),
            queryParamMap: of(convertToParamMap({})),
            fragment: of(null),
            snapshot: { paramMap: new Map(), queryParamMap: new Map() },
            parent: { params: of({ slug: 'plan-test' }), snapshot: { paramMap: new Map() } },
          },
        },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(EnjeuxListComponent);
    component = fixture.componentInstance;
    component['planEnjeuxData'].set(planData as never);
    component['selectedEnjeuSlug'].set('enjeu-a');
    jest.spyOn(component, 'canEditPlan').mockReturnValue(true);
    dialogOpen = jest.spyOn(component['dialog'], 'open');
  });

  afterEach(() => jest.restoreAllMocks());

  it('signale comme partagé le RA rattaché à plusieurs objectifs', () => {
    expect(component.isRaShared(raSimple())).toBe(false);
    expect(component.isRaShared(raPartage())).toBe(true);
  });

  it('ne propose « retirer » que sous un objectif qui n\'est pas le porteur', () => {
    // Sous son objectif porteur (40), retirer n'a pas de sens : le serveur refuse.
    expect(component.isRaSharedHere(raPartage(), oo(0))).toBe(false);
    // Sous l'objectif avec lequel il est partagé (41), oui.
    expect(component.isRaSharedHere(raPartage(), oo(1))).toBe(true);
    // Un RA non partagé n'est jamais « retirable ».
    expect(component.isRaSharedHere(raSimple(), oo(0))).toBe(false);
  });

  it('ouvre le dialogue sur les objectifs où le RA n\'est pas déjà présent', () => {
    dialogOpen.mockReturnValue({ afterClosed: () => of(null) } as never);

    component.openShareRa(raSimple(), 'link');

    const data = dialogOpen.mock.calls[0][1].data;
    expect(data.elementType).toBe('ra');
    expect(data.elementLabel).toBe('RA simple');
    // L'objectif porteur (40) est exclu, l'autre (41) est proposé.
    expect(data.enjeux[0].objectifs.map((o: { id_oo: number }) => o.id_oo)).toEqual([41]);
  });

  it('n\'offre aucune cible quand le RA est déjà sous tous les objectifs', () => {
    dialogOpen.mockReturnValue({ afterClosed: () => of(null) } as never);

    component.openShareRa(raPartage(), 'link');

    expect(dialogOpen.mock.calls[0][1].data.enjeux).toEqual([]);
  });

  it('appelle le partage avec l\'objectif choisi', () => {
    dialogOpen.mockReturnValue({
      afterClosed: () => of({ mode: 'link', targetOoId: 41 }),
    } as never);
    const link = jest.spyOn(component['enjeuService'], 'linkRaToOo').mockReturnValue(of({} as never) as never);
    jest.spyOn(component, 'loadPlanData').mockImplementation(() => undefined as never);

    component.openShareRa(raSimple(), 'link');

    expect(link).toHaveBeenCalledWith(50, 41);
  });

  it('appelle la copie quand le dialogue renvoie le mode « copier »', () => {
    dialogOpen.mockReturnValue({
      afterClosed: () => of({ mode: 'copy', targetOoId: 41 }),
    } as never);
    const copy = jest.spyOn(component['enjeuService'], 'copyRaToOo').mockReturnValue(of({} as never) as never);
    jest.spyOn(component, 'loadPlanData').mockImplementation(() => undefined as never);

    component.openShareRa(raSimple(), 'copy');

    expect(copy).toHaveBeenCalledWith(50, 41);
  });

  it('refuse de retirer le RA de son objectif porteur sans appeler le serveur', () => {
    const unlink = jest.spyOn(component['enjeuService'], 'unlinkRaFromOo');

    component.unlinkRa(raPartage(), oo(0));

    expect(unlink).not.toHaveBeenCalled();
    expect(dialogOpen).not.toHaveBeenCalled();
  });

  it('retire le partage après confirmation', () => {
    dialogOpen.mockReturnValue({ afterClosed: () => of(true) } as never);
    const unlink = jest.spyOn(component['enjeuService'], 'unlinkRaFromOo')
      .mockReturnValue(of({} as never) as never);
    jest.spyOn(component, 'loadPlanData').mockImplementation(() => undefined as never);

    component.unlinkRa(raPartage(), oo(1));

    expect(unlink).toHaveBeenCalledWith(51, 41);
  });
});

// #585 (retour de test) — « Le lier n'est pas implémenté pour les indicateurs
// d'état et de pressions (pas de bouton) ». Les deux dernières relations
// arbitrées en recette : indicateur d'état ↔ plusieurs niveaux d'exigence,
// indicateur de pression ↔ plusieurs résultats attendus.
describe('EnjeuxListComponent — partage d\'un indicateur (#585)', () => {
  let fixture: ComponentFixture<EnjeuxListComponent>;
  let component: EnjeuxListComponent;
  let dialogOpen: jest.SpyInstance;

  /**
   * Branche état  : IND 60 porté par le NE 70 ; IND 61 porté par 70 et partagé avec 71.
   * Branche pression : IND 62 porté par le RA 50 ; IND 63 porté par 50 et partagé avec 51.
   */
  const planData = {
    plan: { id_pg: 1, nom: 'Plan', slug: 'plan-test', statut: 'draft' },
    enjeux: [
      {
        id_enjeu: 1,
        slug: 'enjeu-a',
        libelle: 'Enjeu A',
        objectifs_long_terme: [
          {
            id_olt: 80,
            libelle: 'OLT 1',
            niveaux_exigence: [
              {
                id_ne: 70,
                libelle: 'NE 1',
                indicateurs: [
                  { id_indicateur: 60, nom_indicateur: 'IND état simple', id_ne: 70, ne_ids: [70], ra_ids: [], metriques: [] },
                  { id_indicateur: 61, nom_indicateur: 'IND état partagé', id_ne: 70, ne_ids: [70, 71], ra_ids: [], metriques: [] },
                ],
              },
              {
                id_ne: 71,
                libelle: 'NE 2',
                indicateurs: [
                  { id_indicateur: 61, nom_indicateur: 'IND état partagé', id_ne: 70, ne_ids: [70, 71], ra_ids: [], metriques: [] },
                ],
              },
            ],
          },
        ],
        facteurs_influence: [
          {
            id_facteur_influence: 20,
            libelle: 'FI 1',
            pressions: [
              {
                id_pression: 30,
                libelle: 'Pression 1',
                objectifs_operationnels: [
                  {
                    id_oo: 40,
                    libelle: 'OO 1',
                    numero_affichage: 1,
                    pressions: [],
                    resultats_attendus: [
                      {
                        id_ra: 50, libelle: 'RA 1', id_oo: 40, oo_ids: [40],
                        indicateurs: [
                          { id_indicateur: 62, nom_indicateur: 'IND pression simple', id_resultat_attendu: 50, ne_ids: [], ra_ids: [50], metriques: [] },
                          { id_indicateur: 63, nom_indicateur: 'IND pression partagé', id_resultat_attendu: 50, ne_ids: [], ra_ids: [50, 51], metriques: [] },
                        ],
                      },
                      {
                        id_ra: 51, libelle: 'RA 2', id_oo: 40, oo_ids: [40],
                        indicateurs: [
                          { id_indicateur: 63, nom_indicateur: 'IND pression partagé', id_resultat_attendu: 50, ne_ids: [], ra_ids: [50, 51], metriques: [] },
                        ],
                      },
                    ],
                  },
                ],
              },
            ],
          },
        ],
      },
    ],
    fcr: [],
  };

  const ne = (index: number) => planData.enjeux[0].objectifs_long_terme[0].niveaux_exigence[index] as never;
  const indEtat = (index: number) => planData.enjeux[0].objectifs_long_terme[0]
    .niveaux_exigence[0].indicateurs[index] as never;
  const ra = (index: number) => planData.enjeux[0].facteurs_influence[0].pressions[0]
    .objectifs_operationnels[0].resultats_attendus[index] as never;
  const indPression = (index: number) => planData.enjeux[0].facteurs_influence[0].pressions[0]
    .objectifs_operationnels[0].resultats_attendus[0].indicateurs[index] as never;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [
        EnjeuxListComponent,
        NoopAnimationsModule,
        HttpClientTestingModule,
        RouterTestingModule,
        TranslateModule.forRoot(),
      ],
      providers: [
        {
          provide: ActivatedRoute,
          useValue: {
            params: of({}),
            queryParams: of({}),
            queryParamMap: of(convertToParamMap({})),
            fragment: of(null),
            snapshot: { paramMap: new Map(), queryParamMap: new Map() },
            parent: { params: of({ slug: 'plan-test' }), snapshot: { paramMap: new Map() } },
          },
        },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(EnjeuxListComponent);
    component = fixture.componentInstance;
    component['planEnjeuxData'].set(planData as never);
    component['selectedEnjeuSlug'].set('enjeu-a');
    // Le corps du composant n'est rendu qu'une fois le plan identifié et le
    // chargement terminé — nécessaire pour les assertions sur le DOM.
    component['planSlug'].set('plan-test');
    component['planId'].set(1);
    component['isLoading'].set(false);
    jest.spyOn(component, 'canEditPlan').mockReturnValue(true);
    dialogOpen = jest.spyOn(component['dialog'], 'open');
  });

  afterEach(() => jest.restoreAllMocks());

  describe('indicateur d\'état ↔ niveaux d\'exigence', () => {
    it('signale comme partagé l\'indicateur rattaché à plusieurs niveaux', () => {
      expect(component.isIndicateurEtatShared(indEtat(0))).toBe(false);
      expect(component.isIndicateurEtatShared(indEtat(1))).toBe(true);
    });

    it('ne propose « retirer » que sous un niveau qui n\'est pas le porteur', () => {
      // Sous son niveau porteur (70), retirer n'a pas de sens : le serveur refuse.
      expect(component.isIndicateurEtatSharedHere(indEtat(1), ne(0))).toBe(false);
      // Sous le niveau avec lequel il est partagé (71), oui.
      expect(component.isIndicateurEtatSharedHere(indEtat(1), ne(1))).toBe(true);
      expect(component.isIndicateurEtatSharedHere(indEtat(0), ne(0))).toBe(false);
    });

    it('ouvre le dialogue sur les niveaux où l\'indicateur n\'est pas déjà présent', () => {
      dialogOpen.mockReturnValue({ afterClosed: () => of(null) } as never);

      component.openShareIndicateurEtat(indEtat(0));

      const data = dialogOpen.mock.calls[0][1].data;
      expect(data.elementType).toBe('indicateurEtat');
      expect(data.elementLabel).toBe('IND état simple');
      // Le niveau porteur (70) est exclu, l'autre (71) est proposé, avec son OLT.
      expect(data.enjeux[0].parents).toEqual([{ id: 71, libelle: 'NE 2', contexte: 'OLT 1' }]);
    });

    it('n\'offre aucune cible quand l\'indicateur est déjà sous tous les niveaux', () => {
      dialogOpen.mockReturnValue({ afterClosed: () => of(null) } as never);

      component.openShareIndicateurEtat(indEtat(1));

      expect(dialogOpen.mock.calls[0][1].data.enjeux).toEqual([]);
    });

    it('appelle le partage avec le niveau choisi', () => {
      dialogOpen.mockReturnValue({
        afterClosed: () => of({ mode: 'link', targetParentId: 71 }),
      } as never);
      const link = jest.spyOn(component['enjeuService'], 'linkIndicateurToNe')
        .mockReturnValue(of({} as never) as never);
      jest.spyOn(component, 'loadPlanData').mockImplementation(() => undefined as never);

      component.openShareIndicateurEtat(indEtat(0));

      expect(link).toHaveBeenCalledWith(60, 71);
    });

    it('refuse de retirer l\'indicateur de son niveau porteur sans appeler le serveur', () => {
      const unlink = jest.spyOn(component['enjeuService'], 'unlinkIndicateurFromNe');

      component.unlinkIndicateurEtat(indEtat(1), ne(0));

      expect(unlink).not.toHaveBeenCalled();
      expect(dialogOpen).not.toHaveBeenCalled();
    });

    it('retire le partage après confirmation', () => {
      dialogOpen.mockReturnValue({ afterClosed: () => of(true) } as never);
      const unlink = jest.spyOn(component['enjeuService'], 'unlinkIndicateurFromNe')
        .mockReturnValue(of({} as never) as never);
      jest.spyOn(component, 'loadPlanData').mockImplementation(() => undefined as never);

      component.unlinkIndicateurEtat(indEtat(1), ne(1));

      expect(unlink).toHaveBeenCalledWith(61, 71);
    });
  });

  describe('indicateur de pression ↔ résultats attendus', () => {
    it('signale comme partagé l\'indicateur rattaché à plusieurs résultats attendus', () => {
      expect(component.isIndicateurPressionShared(indPression(0))).toBe(false);
      expect(component.isIndicateurPressionShared(indPression(1))).toBe(true);
    });

    it('ne propose « retirer » que sous un résultat attendu qui n\'est pas le porteur', () => {
      expect(component.isIndicateurPressionSharedHere(indPression(1), ra(0))).toBe(false);
      expect(component.isIndicateurPressionSharedHere(indPression(1), ra(1))).toBe(true);
    });

    it('ouvre le dialogue sur les résultats attendus non déjà rattachés', () => {
      dialogOpen.mockReturnValue({ afterClosed: () => of(null) } as never);

      component.openShareIndicateurPression(indPression(0));

      const data = dialogOpen.mock.calls[0][1].data;
      expect(data.elementType).toBe('indicateurPression');
      expect(data.enjeux[0].parents).toEqual([{ id: 51, libelle: 'RA 2', contexte: 'OO 1' }]);
    });

    it('appelle le partage avec le résultat attendu choisi', () => {
      dialogOpen.mockReturnValue({
        afterClosed: () => of({ mode: 'link', targetParentId: 51 }),
      } as never);
      const link = jest.spyOn(component['enjeuService'], 'linkIndicateurToRa')
        .mockReturnValue(of({} as never) as never);
      jest.spyOn(component, 'loadPlanData').mockImplementation(() => undefined as never);

      component.openShareIndicateurPression(indPression(0));

      expect(link).toHaveBeenCalledWith(62, 51);
    });
  });

  // Le retour de test porte littéralement sur l'ABSENCE DU BOUTON : on vérifie
  // donc le rendu, pas seulement les méthodes qui l'alimentent.
  describe('boutons rendus sur la carte', () => {
    /**
     * Le premier cycle déclenche `ngOnInit`, qui ne trouve pas de plan derrière
     * la route de test et bascule le composant en erreur. On rétablit ensuite
     * l'état voulu avant de rendre pour de bon.
     */
    function rendre(prepare: () => void): void {
      fixture.detectChanges();
      component['planEnjeuxData'].set(planData as never);
      component['selectedEnjeuSlug'].set('enjeu-a');
      component['planSlug'].set('plan-test');
      component['planId'].set(1);
      component['errorMessage'].set(null);
      component['isLoading'].set(false);
      fixture.detectChanges();
      // Les dépliages se posent une fois l'arborescence rendue : la
      // restauration d'état du composant écrase sinon les sections ouvertes.
      prepare();
      fixture.detectChanges();
    }

    it('affiche le bouton « lier » sur un indicateur d\'état', () => {
      rendre(() => {
        component.activeTab.set('olt');
        component.toggleOlt(80);
      });

      const carte = fixture.nativeElement.querySelector('#indicateur-60');
      expect(carte).toBeTruthy();
      const lier = carte.querySelector('button[title="enjeux.share.indicateurEtat.linkAction"]');
      expect(lier).toBeTruthy();
      // Non partagé : ni badge, ni bouton « retirer ».
      expect(carte.querySelector('.shared-badge')).toBeFalsy();
      expect(carte.querySelector('button[title="enjeux.share.indicateur.unlinkAction"]')).toBeFalsy();
    });

    it('affiche le badge et le bouton « retirer » sous un niveau de partage', () => {
      rendre(() => {
        component.activeTab.set('olt');
        component.toggleOlt(80);
      });

      // Le NE 71 n'est pas le porteur de l'indicateur 61 : le retrait y a un sens.
      const cartes = fixture.nativeElement.querySelectorAll('#indicateur-61');
      expect(cartes.length).toBe(2);
      const sousNePartage = cartes[1];
      expect(sousNePartage.querySelector('.shared-badge')).toBeTruthy();
      const retirer = sousNePartage.querySelector('button[title="enjeux.share.indicateur.unlinkAction"]');
      expect(retirer).toBeTruthy();
      // Retour de test #585 : le bouton s'affichait VIDE. `fi-rr-unlink`
      // n'existe pas dans Uicons Rounded Regular 2.6.0 — le glyphe correct est
      // `fi-rr-link-slash`. On épingle le nom pour que la régression ressorte.
      expect(retirer.querySelector('i.fi-rr-link-slash')).toBeTruthy();
      // Sous son niveau porteur, le badge est là mais pas le retrait.
      expect(cartes[0].querySelector('.shared-badge')).toBeTruthy();
      expect(cartes[0].querySelector('button[title="enjeux.share.indicateur.unlinkAction"]')).toBeFalsy();
    });

    it('affiche le bouton « lier » sur un indicateur de pression', () => {
      rendre(() => {
        component.activeTab.set('operations');
        component.toggleOo(40);
        component.toggleRa(50);
      });

      const carte = fixture.nativeElement.querySelector('#indicateur-62');
      expect(carte).toBeTruthy();
      expect(carte.querySelector('button[title="enjeux.share.indicateurPression.linkAction"]')).toBeTruthy();
    });
  });

});
