import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { ActivatedRoute, provideRouter } from '@angular/router';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateModule, TranslateLoader } from '@ngx-translate/core';
import { Observable, of, throwError } from 'rxjs';

import { Component } from '@angular/core';

import { PlanExportsComponent } from './plan-exports.component';
import { AdminService } from '../../../core/services/admin.service';
import { AuthService } from '../../../core/services/auth.service';
import { EnjeuService } from '../../../core/services/enjeu.service';
import { HeaderComponent } from '../../../shared/components/header/header.component';
import { PlanSidebarComponent } from '../shared/plan-sidebar/plan-sidebar.component';

class FakeTranslateLoader implements TranslateLoader {
  getTranslation(_lang: string): Observable<any> {
    return of({});
  }
}

/** Header et sidebar sont testés ailleurs : on les neutralise ici. */
@Component({ selector: 'app-header', standalone: true, template: '' })
class MockHeaderComponent {}

@Component({
  selector: 'app-plan-sidebar',
  standalone: true,
  template: '',
  inputs: ['planId', 'planSlug', 'activePage', 'canManage', 'selectedEnjeuSlug'],
})
class MockPlanSidebarComponent {}

/** L'utilisateur connecté (id 42) est référent du plan : le serveur lui ouvre les
 *  exports (`peut_exporter`) et les suivis (`peut_voir_suivis`, #896). */
const mockPlan = {
  id_pg: 10,
  nom: 'Plan Test',
  slug: 'plan-test',
  referents: [{ id_role: 42 }],
  peut_exporter: true,
  peut_voir_suivis: true,
  annee_debut: 2024,
  annee_fin: 2027,
};

describe('PlanExportsComponent (#617)', () => {
  let fixture: ComponentFixture<PlanExportsComponent>;
  let component: PlanExportsComponent;
  let mockAdminService: any;
  let mockSnackBar: { open: jest.Mock };

  beforeEach(async () => {
    const blob = () => of(new Blob(['x']));
    mockAdminService = {
      getPlanBySlug: jest.fn().mockReturnValue(of(mockPlan)),
      getPlan: jest.fn().mockReturnValue(of(mockPlan)),
      downloadPlanDocx: jest.fn().mockImplementation(blob),
      downloadArborescencePresentation: jest.fn().mockImplementation(blob),
      downloadFichesActions: jest.fn().mockImplementation(blob),
      downloadFichesActionsDocx: jest.fn().mockImplementation(blob),
      downloadBudgetPrevisionnel: jest.fn().mockImplementation(blob),
      downloadBudgetSuivi: jest.fn().mockImplementation(blob),
      downloadRhPrevisionnel: jest.fn().mockImplementation(blob),
      downloadRhSuivi: jest.fn().mockImplementation(blob),
      downloadArborescenceTemplate: jest.fn().mockImplementation(blob),
      downloadFichesSuivi: jest.fn().mockImplementation(blob),
      downloadPlanificationAnnuelle: jest.fn().mockImplementation(blob),
      downloadActionsTemplate: jest.fn().mockImplementation(blob),
    };
    mockSnackBar = { open: jest.fn() };

    await TestBed.configureTestingModule({
      imports: [
        PlanExportsComponent,
        NoopAnimationsModule,
        TranslateModule.forRoot({
          loader: { provide: TranslateLoader, useClass: FakeTranslateLoader },
        }),
      ],
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AdminService, useValue: mockAdminService },
        { provide: MatSnackBar, useValue: mockSnackBar },
        {
          provide: AuthService,
          useValue: {
            isSuperAdmin: () => false,
            isRedacteurPrincipal: () => false,
            isAdminOrganisme: () => false,
            currentUser: () => ({ id: 42 }),
            isAuthenticated: () => true,
          },
        },
        {
          provide: EnjeuService,
          useValue: {
            getPlanEnjeux: jest.fn().mockReturnValue(of({ plan_id: 10, enjeux: [], fcr: [] })),
            currentPlanEnjeux: jest.fn().mockReturnValue(null),
          },
        },
        { provide: ActivatedRoute, useValue: { paramMap: of(new Map([['slug', 'plan-test']]) as any) } },
      ],
    })
      .overrideComponent(PlanExportsComponent, {
        remove: { imports: [HeaderComponent, PlanSidebarComponent] },
        add: { imports: [MockHeaderComponent, MockPlanSidebarComponent] },
      })
      .compileComponents();

    fixture = TestBed.createComponent(PlanExportsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
    // Le download crée un <a> et appelle click() : neutralise l'API blob de jsdom.
    (URL as any).createObjectURL = jest.fn().mockReturnValue('blob:fake');
    (URL as any).revokeObjectURL = jest.fn();
  });

  it('charge le plan depuis le slug de la route', () => {
    expect(mockAdminService.getPlanBySlug).toHaveBeenCalledWith('plan-test');
    expect(component.planId()).toBe(10);
    expect(component.isLoading()).toBe(false);
  });

  it('rend les 9 exports du plan pour un référent', () => {
    const testIds: string[] = Array.from(
      fixture.nativeElement.querySelectorAll('[data-testid]')
    ).map((el: any) => el.getAttribute('data-testid'));
    expect(testIds).toEqual(
      expect.arrayContaining([
        'plan-docx-export',
        'arbo-export-presentation',
        'fiches-actions-export',
        'fiches-actions-docx-export',
        'budget-prev-export',
        'budget-suivi-export',
        'rh-prev-export',
        'rh-suivi-export',
        'arbo-export-prefilled',
      ])
    );
  });

  it('appelle le bon endpoint pour chaque export', () => {
    const byId = (id: string) =>
      fixture.nativeElement.querySelector(`[data-testid="${id}"]`) as HTMLButtonElement;

    byId('plan-docx-export').click();
    expect(mockAdminService.downloadPlanDocx).toHaveBeenCalledWith(10);

    // #662 — fiches action au format Word
    byId('fiches-actions-docx-export').click();
    expect(mockAdminService.downloadFichesActionsDocx).toHaveBeenCalledWith(10);

    byId('rh-suivi-export').click();
    expect(mockAdminService.downloadRhSuivi).toHaveBeenCalledWith(10);

    // Export du contenu = modèle pré-rempli (empty = false).
    byId('arbo-export-prefilled').click();
    expect(mockAdminService.downloadArborescenceTemplate).toHaveBeenCalledWith(10, false);

    // #786 — actions au format réimportable.
    byId('actions-export-reimportable').click();
    expect(mockAdminService.downloadActionsTemplate).toHaveBeenCalledWith(10);
  });

  it('#727 — fiches de suivi : export de l\'année choisie', () => {
    const select = fixture.nativeElement.querySelector(
      '[data-testid="fiches-suivi-annee"]') as HTMLSelectElement;
    expect(select).toBeTruthy();
    // Années du plan proposées.
    expect(Array.from(select.options).map(o => o.textContent?.trim()))
      .toEqual(['2024', '2025', '2026', '2027']);
    component.setAnneeSuivi(2025);
    fixture.detectChanges();
    (fixture.nativeElement.querySelector('[data-testid="fiches-suivi-export"]') as HTMLButtonElement)
      .click();
    expect(mockAdminService.downloadFichesSuivi).toHaveBeenCalledWith(10, 2025);
  });

  it('#794 — planification annuelle : export de l\'année choisie', () => {
    component.setAnneeSuivi(2026);
    fixture.detectChanges();
    (fixture.nativeElement.querySelector('[data-testid="planification-annuelle-export"]') as HTMLButtonElement)
      .click();
    expect(mockAdminService.downloadPlanificationAnnuelle).toHaveBeenCalledWith(10, 2026);
  });

  it('masque les exports pour un utilisateur lié au plan mais non référent', () => {
    // #896 — c'est le serveur qui le dit (`peut_exporter`), plus la liste des référents.
    component.plan.set({ ...mockPlan, referents: [], peut_exporter: false } as any);
    fixture.detectChanges();

    expect(component.canManage()).toBe(false);
    expect(fixture.nativeElement.querySelectorAll('[data-testid]').length).toBe(0);

    // Même appelé directement, le téléchargement est refusé côté composant.
    component.download(component.groups[0].items[0]);
    expect(mockAdminService.downloadPlanDocx).not.toHaveBeenCalled();
  });

  it('libère l\'indicateur de chargement et notifie en cas d\'erreur', () => {
    mockAdminService.downloadPlanDocx.mockReturnValue(throwError(() => new Error('boom')));
    const item = component.groups[0].items[0];
    component.download(item);
    expect(component.isDownloading(item.key)).toBe(false);
    expect(mockSnackBar.open).toHaveBeenCalled();
  });

  // #896 — le droit vient du serveur, pas du rôle.
  describe('droits venus du serveur (#896)', () => {
    const recharger = (plan: Record<string, unknown>) => {
      component.plan.set({ ...mockPlan, ...plan } as any);
      fixture.detectChanges();
    };
    const cles = () => component.visibleGroups().flatMap(g => g.items.map(i => i.key));

    it('sans `peut_exporter`, aucun export, même pour un référent', () => {
      recharger({ peut_exporter: false });
      expect(component.canManage()).toBe(false);
    });

    it('sans accès aux suivis (rédacteur externe), les exports de suivi ne sont pas proposés', () => {
      recharger({ peut_voir_suivis: false });
      expect(component.canManage()).toBe(true);
      expect(cles()).toEqual(expect.arrayContaining(['docx', 'budget-prev', 'rh-prev', 'arborescence']));
      for (const cle of ['budget-suivi', 'rh-suivi', 'fiches-suivi', 'planification-annuelle']) {
        expect(cles()).not.toContain(cle);
      }
    });

    it('avec accès aux suivis, tous les exports sont proposés', () => {
      recharger({});
      expect(cles()).toEqual(expect.arrayContaining(['budget-suivi', 'rh-suivi', 'fiches-suivi', 'planification-annuelle']));
    });
  });
});
