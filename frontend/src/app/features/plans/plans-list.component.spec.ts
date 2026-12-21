/**
 * Tests du filtre par statut de la liste des plans (#635).
 *
 * Le point sensible : un plan est archivé PARCE QU'une version plus récente l'a
 * remplacé. Si les plans remplacés sont masqués inconditionnellement, cocher
 * « Terminé » n'affiche rien et la puce paraît morte — c'est le retour de recette
 * « rien ne se passe quand on clique sur les boutons ».
 */
import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule } from '@angular/common/http/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { RouterTestingModule } from '@angular/router/testing';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { Component, signal } from '@angular/core';
import { of } from 'rxjs';

import { PlansListComponent } from './plans-list.component';
import { HeaderComponent } from '../../shared/components/header/header.component';

@Component({ selector: 'app-header', standalone: true, template: '' })
class HeaderStubComponent {}
import { AdminService } from '../../core/services/admin.service';
import { ValidationService } from '../../core/services/validation.service';
import { AuthService } from '../../core/services/auth.service';
import { PlanStatut } from '../../core/models/admin.model';

const CURRENT_USER = { id: 1, email: 'referent@test.fr' };

/** Plan minimal tel que le composant le manipule (PlanWithAccess). */
function plan(
  id: number,
  nom: string,
  statut: PlanStatut,
  extra: Partial<Record<string, unknown>> = {},
): any {
  return {
    id_pg: id,
    nom,
    statut,
    annee_debut: 2020,
    annee_fin: 2030,
    children_count: 0,
    plan_parent_id: null,
    referents: [{ id_role: CURRENT_USER.id }],
    membres: [],
    sites: [],
    accessStatus: 'granted',
    isReferent: true,
    isMember: false,
    hasAccessViaSite: false,
    isOrgPlan: false,
    gaugeStatus: 'in-progress',
    gaugeEndYear: 2030,
    ...extra,
  };
}

describe('PlansListComponent — filtre par statut (#635)', () => {
  let component: PlansListComponent;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [
        PlansListComponent,
        HttpClientTestingModule,
        NoopAnimationsModule,
        RouterTestingModule,
        TranslateModule.forRoot(),
      ],
      providers: [
        {
          provide: AdminService,
          useValue: {
            getPlans: () => of({ results: [] }),
            getSites: () => of({ results: [] }),
          },
        },
        { provide: ValidationService, useValue: { getMyRequests: () => of([]) } },
        {
          provide: AuthService,
          useValue: {
            currentUser: signal(CURRENT_USER),
            isSuperAdmin: signal(false),
            isRedacteurPrincipal: signal(false), isRedacteur: signal(false),
            isAdminOrganisme: signal(false),
          },
        },
      ],
    }).compileComponents();

    // Pas de detectChanges : ngOnInit (et son chargement HTTP) n'a rien à faire ici,
    // on alimente directement le signal source des plans.
    component = TestBed.createComponent(PlansListComponent).componentInstance;
  });

  /** v1 archivée, remplacée par v2 validée, plus un brouillon indépendant. */
  function seedChain(): void {
    component.allPlans.set([
      plan(1, 'Camargue v1', 'archive', { children_count: 1 }),
      plan(2, 'Camargue v2', 'valide', { plan_parent_id: 1 }),
      plan(3, 'Vercors brouillon', 'draft'),
    ] as any);
  }

  function displayed(): string[] {
    return component.myPlans().map(p => p.nom);
  }

  it('masque les plans terminés par défaut', () => {
    seedChain();
    expect(displayed()).toEqual(['Camargue v2', 'Vercors brouillon']);
  });

  it('affiche le plan terminé quand on coche « Terminé », même s\'il a été remplacé', () => {
    seedChain();
    component.toggleStatus('archive');
    expect(displayed()).toContain('Camargue v1');
  });

  it('retire un statut décoché de la liste', () => {
    seedChain();
    component.toggleStatus('draft');
    expect(displayed()).not.toContain('Vercors brouillon');
  });

  it('remet la pagination à la première page à chaque changement de filtre', () => {
    seedChain();
    component.currentPage.set(3);
    component.toggleStatus('archive');
    expect(component.currentPage()).toBe(1);
  });

  it('ne montre pas deux fois un plan déjà affiché en ligne de version sous son brouillon', () => {
    // v2 est un brouillon : son parent v1 est déjà rendu en ligne de version
    // sous lui (toggle « anciennes versions » éteint), il ne doit donc pas
    // apparaître en plus comme ligne principale.
    component.allPlans.set([
      plan(1, 'Camargue v1', 'archive', { children_count: 1 }),
      plan(2, 'Camargue v2', 'draft', { plan_parent_id: 1 }),
    ] as any);
    component.toggleStatus('archive');

    expect(displayed()).toEqual(['Camargue v2']);
    expect(component.linkedPlansById().get(2)?.map(p => p.nom)).toEqual(['Camargue v1']);
  });

  it('propose les quatre statuts du modèle', () => {
    expect(component.statusOptions).toEqual(['draft', 'valide', 'modifie', 'archive']);
  });
});

/**
 * #657 — Un gestionnaire (admin d'organisme, rédacteur principal, super admin)
 * a déjà accès aux plans de son périmètre : la section « Demander l'accès » n'a
 * aucun destinataire et ne doit pas lui être proposée.
 */
describe('PlansListComponent — pas de demande d\'accès pour un gestionnaire (#657)', () => {
  const roles = {
    isSuperAdmin: signal(false),
    isRedacteurPrincipal: signal(false), isRedacteur: signal(false),
    isAdminOrganisme: signal(false),
  };

  async function setup(): Promise<PlansListComponent> {
    roles.isSuperAdmin.set(false);
    roles.isRedacteurPrincipal.set(false);
    roles.isAdminOrganisme.set(false);

    TestBed.resetTestingModule();
    await TestBed.configureTestingModule({
      imports: [
        PlansListComponent,
        HttpClientTestingModule,
        NoopAnimationsModule,
        RouterTestingModule,
        TranslateModule.forRoot(),
      ],
      providers: [
        {
          provide: AdminService,
          useValue: { getPlans: () => of({ results: [] }), getSites: () => of({ results: [] }) },
        },
        { provide: ValidationService, useValue: { getMyRequests: () => of([]) } },
        {
          provide: AuthService,
          useValue: { currentUser: signal(CURRENT_USER), ...roles },
        },
      ],
    }).compileComponents();

    const component = TestBed.createComponent(PlansListComponent).componentInstance;
    component.allPlans.set([
      plan(10, 'Plan de mon organisme', 'valide', {
        isOrgPlan: true,
        accessStatus: 'none',
        referents: [],
      }),
    ] as any);
    return component;
  }

  it('propose la demande d\'accès à un utilisateur simple', async () => {
    const component = await setup();
    expect(component.hasOrgWidePlanAccess()).toBe(false);
    expect(component.otherPlans().map(p => p.nom)).toEqual(['Plan de mon organisme']);
  });

  it('ne propose rien à un admin d\'organisme', async () => {
    const component = await setup();
    roles.isAdminOrganisme.set(true);
    expect(component.hasOrgWidePlanAccess()).toBe(true);
    expect(component.otherPlans()).toEqual([]);
  });

  it('ne propose rien à un super admin ni à un rédacteur principal', async () => {
    const component = await setup();

    roles.isSuperAdmin.set(true);
    expect(component.otherPlans()).toEqual([]);

    roles.isSuperAdmin.set(false);
    roles.isRedacteurPrincipal.set(true);
    expect(component.otherPlans()).toEqual([]);
  });
});

/**
 * #712 — Un utilisateur simple voit, en lecture seule, les plans de son
 * organisme : le sélecteur « Mes plans / Plans de mon organisme » lui est
 * proposé et la vue « organisme » ne se limite plus aux plans où il est lié.
 */
describe('PlansListComponent — plans de mon organisme en lecture seule (#712)', () => {
  const ORG_USER = { ...CURRENT_USER, organisme: { id_organisme: 7 } };
  const roles = {
    isSuperAdmin: signal(false),
    isRedacteurPrincipal: signal(false), isRedacteur: signal(false),
    isAdminOrganisme: signal(false),
  };
  const currentUser = signal<any>(ORG_USER);

  async function setup(): Promise<PlansListComponent> {
    roles.isSuperAdmin.set(false);
    roles.isRedacteurPrincipal.set(false);
    roles.isRedacteur.set(false);
    roles.isAdminOrganisme.set(false);
    currentUser.set(ORG_USER);

    TestBed.resetTestingModule();
    await TestBed.configureTestingModule({
      imports: [
        PlansListComponent,
        HttpClientTestingModule,
        NoopAnimationsModule,
        RouterTestingModule,
        TranslateModule.forRoot(),
      ],
      providers: [
        {
          provide: AdminService,
          useValue: { getPlans: () => of({ results: [] }), getSites: () => of({ results: [] }) },
        },
        { provide: ValidationService, useValue: { getMyRequests: () => of([]) } },
        { provide: AuthService, useValue: { currentUser, ...roles } },
      ],
    }).compileComponents();

    const component = TestBed.createComponent(PlansListComponent).componentInstance;
    component.allSites.set([{ id_site: 3, organismes: [{ id_organisme: 7 }] }] as any);
    component.allPlans.set([
      plan(1, 'Mon plan', 'valide', { sites: [{ id_site: 3 }] }),
      plan(2, 'Plan de mon organisme', 'valide', {
        sites: [{ id_site: 3 }], referents: [], isReferent: false,
        accessStatus: 'none', isOrgPlan: true,
      }),
    ] as any);
    return component;
  }

  it('propose le sélecteur « Plans de mon organisme » à un utilisateur simple', async () => {
    const component = await setup();
    expect(component.showScopeToggle()).toBe(true);
    expect(component.showOrganismeOption()).toBe(true);
  });

  it('ne le propose pas à un rédacteur externe ni sans organisme', async () => {
    const component = await setup();
    roles.isRedacteur.set(true);
    expect(component.showOrganismeOption()).toBe(false);
    roles.isRedacteur.set(false);
    currentUser.set(CURRENT_USER);
    expect(component.showOrganismeOption()).toBe(false);
  });

  it('affiche tous les plans de l\'organisme, lecture seule pour ceux sans lien', async () => {
    const component = await setup();
    expect(component.scopedPlans().map(p => p.nom)).toEqual(['Mon plan']);

    component.onScopeChange('organisme');
    const plans = component.scopedPlans();
    expect(plans.map(p => p.nom)).toEqual(['Mon plan', 'Plan de mon organisme']);
    expect(component.isReadOnly(plans[0])).toBe(false);
    expect(component.isReadOnly(plans[1])).toBe(true);
  });

  it('un gestionnaire n\'est jamais en lecture seule', async () => {
    const component = await setup();
    roles.isAdminOrganisme.set(true);
    const orgPlan = component.allPlans()[1];
    expect(component.isReadOnly(orgPlan)).toBe(false);
  });
});

describe('PlansListComponent — jauge d\'un plan prolongé (#675)', () => {
  const Y = new Date().getFullYear();
  const comp = Object.create(PlansListComponent.prototype) as PlansListComponent;
  const gauge = (plan: Record<string, unknown>) => (comp as any).calculateGaugeStatus(plan);

  it('plan terminé l\'an dernier mais prolongé de 2 ans : pas « dépassé »', () => {
    expect(gauge({ annee_debut: Y - 10, annee_fin: Y - 1, annees_extension: 2, annee_fin_effective: Y + 1 }))
      .toBe('second-half');
  });

  it('prolongation écoulée : « dépassé »', () => {
    expect(gauge({ annee_debut: Y - 12, annee_fin: Y - 2, annees_extension: 1, annee_fin_effective: Y - 1 }))
      .toBe('exceeded');
  });

  it('plan non prolongé terminé : « dépassé » (inchangé)', () => {
    expect(gauge({ annee_debut: Y - 10, annee_fin: Y - 1, annees_extension: 0 })).toBe('exceeded');
  });

  it('échéance effective recalculée si l\'API ne la fournit pas', () => {
    expect(gauge({ annee_debut: Y - 10, annee_fin: Y - 1, annees_extension: 2 })).toBe('second-half');
  });
});

describe('PlansListComponent — rang affiché avec la version', () => {
  let component: PlansListComponent;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [
        PlansListComponent, HttpClientTestingModule, NoopAnimationsModule,
        RouterTestingModule, TranslateModule.forRoot(),
      ],
      providers: [
        { provide: AdminService, useValue: { getPlans: () => of({ results: [] }), getSites: () => of({ results: [] }) } },
        { provide: ValidationService, useValue: { getMyRequests: () => of([]) } },
        {
          provide: AuthService,
          useValue: {
            currentUser: signal(CURRENT_USER), isSuperAdmin: signal(false),
            isRedacteurPrincipal: signal(false), isRedacteur: signal(false), isAdminOrganisme: signal(false),
          },
        },
      ],
    })
      // L'en-tête de page n'est pas l'objet de ces tests (et dépend de nombreux services).
      .overrideComponent(PlansListComponent, {
        remove: { imports: [HeaderComponent] },
        add: { imports: [HeaderStubComponent] },
      })
      .compileComponents();
    const translate = TestBed.inject(TranslateService);
    translate.setTranslation('fr', {
      plans: { rangLabel: 'Rang {{rang}}', lifecycle: { timeline: { planInitial: 'Plan initial' } } },
    });
    translate.use('fr');
    component = TestBed.createComponent(PlansListComponent).componentInstance;
  });

  it('colonne période : fin réelle sous la période d\'un plan prolongé (#250)', () => {
    TestBed.inject(TranslateService).setTranslation('fr', {
      plans: { list: { prolongeJusqua: 'prolongé → {{annee}}' } },
    }, true);
    const fixture = TestBed.createComponent(PlansListComponent);
    const comp = fixture.componentInstance;
    fixture.detectChanges();
    comp.allPlans.set([
      plan(1, 'Scandola prolongé', 'modifie', { annee_debut: 2016, annee_fin: 2025, annees_extension: 2, gaugeEndYear: 2027 }),
      plan(2, 'Camargue', 'valide', { annee_debut: 2020, annee_fin: 2030, annees_extension: 0, gaugeEndYear: 2030 }),
    ] as any);
    fixture.detectChanges();

    const lignes = Array.from(fixture.nativeElement.querySelectorAll('tbody tr')) as HTMLElement[];
    const periode = (nom: string) => lignes.find(l => l.textContent!.includes(nom))!
      .querySelector('.period-dates')!.textContent!.replace(/\s+/g, ' ').trim();
    expect(periode('Scandola prolongé')).toBe('2016-2025 prolongé → 2027');
    expect(periode('Camargue')).toBe('2020-2030');
  });

  it('préfixe la version par le rang', () => {
    expect(component.versionLabel(plan(1, 'Scandola', 'valide', { rang: 2, version: '3' })))
      .toBe('Rang 2 · Plan initial - V3');
  });

  it('garde le type de document quand il est connu', () => {
    expect(component.versionLabel(plan(1, 'X', 'valide', {
      rang: 1, version: '2', type_document_display: 'Évaluation mi-parcours',
    }))).toBe('Rang 1 · Évaluation mi-parcours - V2');
  });

  it('sans rang : libellé de version seul', () => {
    expect(component.versionLabel(plan(1, 'X', 'valide', { rang: null, version: '1' })))
      .toBe('Plan initial - V1');
  });
});

/**
 * #700 — Le rédacteur externe ne voit aucun plan de son organisme : il cherche
 * le plan à rédiger côté serveur, puis en demande l'accès en saisie.
 */
describe('PlansListComponent — recherche du rédacteur externe (#700)', () => {
  const resultat = {
    id_pg: 7, nom: 'Plan du marais', statut: 'draft', statut_display: 'Brouillon',
    annee_debut: 2026, annee_fin: 2036, sites: ['Marais'], organismes_gestionnaires: ['CEN'],
    acces: false, demande_en_attente: false,
  };
  const adminService = {
    getPlans: () => of({ results: [] }),
    getSites: () => of({ results: [] }),
    rechercherPlansAcces: jest.fn(),
  };

  async function setup(): Promise<PlansListComponent> {
    adminService.rechercherPlansAcces.mockReset().mockReturnValue(of([resultat]));
    TestBed.resetTestingModule();
    await TestBed.configureTestingModule({
      imports: [
        PlansListComponent, HttpClientTestingModule, NoopAnimationsModule,
        RouterTestingModule, TranslateModule.forRoot(),
      ],
      providers: [
        { provide: AdminService, useValue: adminService },
        { provide: ValidationService, useValue: { getMyRequests: () => of([]) } },
        {
          provide: AuthService,
          useValue: {
            currentUser: signal(CURRENT_USER),
            isSuperAdmin: signal(false), isRedacteurPrincipal: signal(false),
            isAdminOrganisme: signal(false), isRedacteur: signal(true),
          },
        },
      ],
    }).compileComponents();
    return TestBed.createComponent(PlansListComponent).componentInstance;
  }

  it('ne cherche pas en deçà de 3 caractères', async () => {
    const component = await setup();
    component.rechercherPlanARediger('ma');
    expect(adminService.rechercherPlansAcces).not.toHaveBeenCalled();
    expect(component.redacteurResultats()).toBeNull();
  });

  it('interroge le serveur et expose les plans trouvés', async () => {
    const component = await setup();
    component.rechercherPlanARediger('  marais ');
    expect(adminService.rechercherPlansAcces).toHaveBeenCalledWith('marais');
    expect(component.redacteurResultats()).toEqual([resultat]);
  });
});

/** #896 — Le rédacteur externe ne crée pas de plan (`CanCreatePlan`) : le bouton ne lui est pas proposé. */
describe('PlansListComponent — bouton « Créer un plan de gestion » (#896)', () => {
  async function setup(redacteur: boolean): Promise<PlansListComponent> {
    TestBed.resetTestingModule();
    await TestBed.configureTestingModule({
      imports: [PlansListComponent, HttpClientTestingModule, NoopAnimationsModule, RouterTestingModule,
        TranslateModule.forRoot()],
      providers: [
        { provide: AdminService, useValue: { getPlans: () => of({ results: [] }), getSites: () => of({ results: [] }) } },
        { provide: ValidationService, useValue: { getMyRequests: () => of([]) } },
        {
          provide: AuthService,
          useValue: {
            currentUser: signal(CURRENT_USER), isSuperAdmin: signal(false),
            isRedacteurPrincipal: signal(false), isRedacteur: signal(redacteur),
            isAdminOrganisme: signal(false),
          },
        },
      ],
    }).compileComponents();
    return TestBed.createComponent(PlansListComponent).componentInstance;
  }

  it('n\'est pas proposé au rédacteur externe', async () => {
    expect((await setup(true)).canCreatePlan()).toBe(false);
  });

  it('reste proposé aux autres comptes', async () => {
    expect((await setup(false)).canCreatePlan()).toBe(true);
  });
});

/**
 * #961 — Les plans d'un site archivé restent rangés avec ceux de l'organisme :
 * la liste des sites, qui sert à ce classement, est chargée archivés compris.
 */
describe('PlansListComponent — plan d\'un site archivé (#961)', () => {
  it('reste parmi les plans de mon organisme', async () => {
    const siteArchive = {
      id_site: 9, slug: 'vallon', nom_site: 'Vallon des Sources', archive: true, date_fin: '2024-12-31',
      organismes: [{ id_organisme: 7, nom_organisme: 'RNF' }],
    };
    const plan = {
      id_pg: 1, nom: 'Plan du Vallon', statut: 'archive',
      sites: [{ id_site: 9, nom_site: 'Vallon des Sources', archive_depuis: '2024-12-31' }],
    };
    // Comme le serveur : sans `archives`, la liste n'a pas les sites archivés.
    const getSites = jest.fn((params?: { archives?: boolean }) =>
      of({ results: params?.archives ? [siteArchive] : [] }));

    TestBed.resetTestingModule();
    await TestBed.configureTestingModule({
      imports: [PlansListComponent, HttpClientTestingModule, NoopAnimationsModule, RouterTestingModule,
        TranslateModule.forRoot()],
      providers: [
        { provide: AdminService, useValue: { getPlans: () => of({ results: [plan] }), getSites } },
        { provide: ValidationService, useValue: { getMyRequests: () => of([]) } },
        {
          provide: AuthService,
          useValue: {
            currentUser: signal({ ...CURRENT_USER, organisme: { id_organisme: 7 } }), isSuperAdmin: signal(false),
            isRedacteurPrincipal: signal(false), isRedacteur: signal(false), isAdminOrganisme: signal(true),
          },
        },
      ],
    })
      .overrideComponent(PlansListComponent, {
        remove: { imports: [HeaderComponent] },
        add: { imports: [HeaderStubComponent] },
      })
      .compileComponents();
    const fixture = TestBed.createComponent(PlansListComponent);
    fixture.detectChanges();

    expect(getSites).toHaveBeenCalledWith(expect.objectContaining({ archives: true }));
    expect(fixture.componentInstance.organismePlans().map(p => p.id_pg)).toEqual([1]);
  });
});
