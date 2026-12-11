import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { MatDialog } from '@angular/material/dialog';
import { provideRouter } from '@angular/router';
import { TranslateLoader, TranslateModule } from '@ngx-translate/core';
import { Observable, of } from 'rxjs';

import { EtatReferentiel, ReferentielActionsService } from '../../../core/services/referentiel-actions.service';
import { AdminReferentielsComponent } from './admin-referentiels.component';

class FakeTranslateLoader implements TranslateLoader {
  getTranslation(_lang: string): Observable<any> {
    return of({});
  }
}

const ETAT: EtatReferentiel[] = [{
  code: 'TYPE_ACTION', libelle: "Types d'action (Gestref)",
  en_service: { code: 'EDEN62', libelle: 'Codification unique Eden 62' },
  versions: [{ nom: 'gestref_v1', code: 'GESTREF_V1', libelle: 'Gestref V1', depuis: 'EDEN62',
               applicable: true, en_service: false, sans_table: false }],
  passage: null,
}];

describe('AdminReferentielsComponent (#777)', () => {
  let fixture: ComponentFixture<AdminReferentielsComponent>;
  let component: AdminReferentielsComponent;
  let service: { etatAdmin: jest.Mock; simulerAdmin: jest.Mock; passageAdmin: jest.Mock;
                 attenteAdmin: jest.Mock; relancerAdmin: jest.Mock };
  let dialog: { open: jest.Mock };

  beforeEach(async () => {
    service = {
      etatAdmin: jest.fn(() => of({ referentiels: ETAT })),
      simulerAdmin: jest.fn(() => of({ rapport: { depuis: 'EDEN62', vers: 'GESTREF_V1',
        actions: { sure: 45, probable: 74, a_arbitrer: 12 }, a_arbitrer_par_code: [], plans: [],
        plans_sans_destinataire: [] } })),
      passageAdmin: jest.fn(() => of({ referentiels: ETAT })),
      attenteAdmin: jest.fn(() => of({ passage: { id: 1 }, total: 3, plans: [
        { id_pg: 7, nom: 'RN des Marais', slug: 'rn-marais', statut: 'valide', en_attente: 2,
          destinataires: ['Alice Martin'], sans_destinataire: false },
        { id_pg: 8, nom: 'RN du Lac', slug: 'rn-lac', statut: 'valide', en_attente: 1,
          destinataires: [], sans_destinataire: true },
      ] })),
      relancerAdmin: jest.fn(() => of({ destinataires: 1 })),
    };
    dialog = { open: jest.fn(() => ({ afterClosed: () => of(true) })) };
    await TestBed.configureTestingModule({
      imports: [AdminReferentielsComponent, NoopAnimationsModule,
        TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FakeTranslateLoader } })],
      providers: [provideRouter([]), { provide: ReferentielActionsService, useValue: service },
                  { provide: MatDialog, useValue: dialog }],
    }).compileComponents();
    fixture = TestBed.createComponent(AdminReferentielsComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('#854 — un référentiel non chargé est signalé', () => {
    expect(fixture.nativeElement.querySelector('[data-testid="referentiel-non-charge"]')).toBeNull();
    service.etatAdmin.mockReturnValue(of({ referentiels: [{ ...ETAT[0], code: 'TAXREF', charge: false }] }));
    component.ngOnInit();
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('[data-testid="referentiel-non-charge"]')).not.toBeNull();
  });

  it('appliquer n\'est possible qu\'après la simulation, puis demande confirmation', () => {
    const bouton = () => fixture.nativeElement.querySelector('[data-testid="referentiel-appliquer"]');
    expect(bouton().disabled).toBe(true);
    component.simuler(ETAT[0], ETAT[0].versions[0]);
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('[data-testid="referentiel-rapport"]')).not.toBeNull();
    expect(bouton().disabled).toBe(false);
    component.sansEmail.set(true);
    component.appliquer(ETAT[0], ETAT[0].versions[0]);
    expect(dialog.open).toHaveBeenCalled();
    expect(service.passageAdmin).toHaveBeenCalledWith('TYPE_ACTION', 'appliquer', 'gestref_v1', true);
  });

  it('#791 — instance en retard : avertissement, passage toujours possible', () => {
    const avertissement = () => fixture.nativeElement.querySelector('[data-testid="referentiel-sans-table"]');
    expect(avertissement()).toBeNull();
    service.etatAdmin.mockReturnValue(of({ referentiels: [{
      ...ETAT[0], en_service: { code: 'EDEN61', libelle: 'Eden 61' },
      versions: [{ ...ETAT[0].versions[0], sans_table: true }],
    }] }));
    fixture = TestBed.createComponent(AdminReferentielsComponent);
    fixture.detectChanges();
    expect(avertissement()).not.toBeNull();
    expect(fixture.nativeElement.querySelector('[data-testid="referentiel-simuler"]')).not.toBeNull();
  });

  it('#920 — la simulation annonce les choix d\'un passage annulé repris ou devenus caducs', () => {
    const reprise = () => fixture.nativeElement.querySelector('[data-testid="referentiel-reprise"]');
    component.simuler(ETAT[0], ETAT[0].versions[0]);
    fixture.detectChanges();
    expect(reprise()).toBeNull();
    service.simulerAdmin.mockReturnValue(of({ rapport: { depuis: 'EDEN62', vers: 'GESTREF_V1',
      actions: { sure: 1 }, choix_repris: 3, choix_non_repris: 1, a_arbitrer_par_code: [], plans: [],
      plans_sans_destinataire: [] } }));
    component.simuler(ETAT[0], ETAT[0].versions[0]);
    fixture.detectChanges();
    expect(reprise()).not.toBeNull();
    expect(reprise().textContent).toContain('admin.referentiels.choixRepris');
    expect(reprise().textContent).toContain('admin.referentiels.choixNonRepris');
  });

  it('#921 — la simulation annonce les actions qui attendent encore un choix', () => {
    service.simulerAdmin.mockReturnValue(of({ rapport: { depuis: 'GESTREF_V1', vers: 'GESTREF_V2',
      actions: { a_arbitrer: 3 }, a_arbitrer_par_code: [], plans: [], plans_sans_destinataire: [],
      attente: { total: 3, vers: 'Gestref V1', depuis: '2026-10-05T10:00:00Z', options_gardees: 3,
                 suggestions_perdues: 1, plans: [{ plan: 'RN des Marais', n: 2 }, { plan: 'RN du Lac', n: 1 }] } } }));
    component.simuler(ETAT[0], ETAT[0].versions[0]);
    fixture.detectChanges();
    const bloc = fixture.nativeElement.querySelector('[data-testid="referentiel-simulation-attente"]');
    expect(bloc).not.toBeNull();
    expect(bloc.textContent).toContain('admin.referentiels.enAttente.titre');
    expect(bloc.textContent).toContain('admin.referentiels.enAttente.suggestionsPerdues');
    expect(bloc.textContent).toContain('RN des Marais');
  });

  it('#921 — vue de suivi : plans en attente, plans sans destinataire, relance', () => {
    const passage = { id: 1, depuis: 'Eden 62', vers: 'Gestref V1', vers_code: 'GESTREF_V1',
                      date: '2026-12-02', a_actualiser: 3, automatiques: 5, actualises: 0 };
    component.referentiels.set([{ ...ETAT[0], passage }]);
    fixture.detectChanges();
    const bouton = fixture.nativeElement.querySelector('[data-testid="referentiel-voir-attente"]');
    expect(bouton).not.toBeNull();
    bouton.click();
    fixture.detectChanges();
    expect(service.attenteAdmin).toHaveBeenCalledWith('TYPE_ACTION');
    const lignes = fixture.nativeElement.querySelectorAll('[data-testid="referentiel-attente"] tbody tr');
    expect(lignes.length).toBe(2);
    expect(lignes[0].textContent).toContain('RN des Marais');
    expect(lignes[0].querySelector('a').getAttribute('href')).toContain('/actions-a-actualiser?plan=7');
    expect(lignes[1].textContent).toContain('admin.referentiels.attente.personne');

    fixture.nativeElement.querySelector('[data-testid="referentiel-relancer"]').click();
    expect(dialog.open).toHaveBeenCalled();
    expect(service.relancerAdmin).toHaveBeenCalledWith('TYPE_ACTION', null);
  });

  it('annuler : la case « J\'ai compris » n\'est demandée que si des choix seraient perdus', () => {
    const passage = { id: 1, depuis: 'Eden 62', vers: 'Gestref V1', vers_code: 'GESTREF_V1',
                      date: '2026-12-02', a_actualiser: 3, automatiques: 5, actualises: 0 };
    component.annuler({ ...ETAT[0], passage });
    let data = dialog.open.mock.calls.at(-1)[1].data;
    expect(data.acknowledgeText).toBeUndefined();
    expect(data.warningText).toBeUndefined();

    component.annuler({ ...ETAT[0], passage: { ...passage, actualises: 4 } });
    data = dialog.open.mock.calls.at(-1)[1].data;
    expect(data.acknowledgeText).toBeTruthy();
    expect(data.warningText).toContain('admin.referentiels.confirmerAnnuler.perteSuivis');
  });
});
