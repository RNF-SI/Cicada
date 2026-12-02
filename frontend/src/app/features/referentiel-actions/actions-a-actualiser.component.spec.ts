import { Component } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { ActivatedRoute, convertToParamMap, provideRouter } from '@angular/router';
import { TranslateLoader, TranslateModule } from '@ngx-translate/core';
import { of } from 'rxjs';

import { ActionsAActualiserComponent } from './actions-a-actualiser.component';
import { HeaderComponent } from '../../shared/components/header/header.component';
import {
  ActionAActualiser, ActionsAActualiserReponse, PlanAActualiser, ReferentielActionsService,
} from '../../core/services/referentiel-actions.service';

const fr = require('../../../assets/i18n/fr.json');

class FrLoader implements TranslateLoader {
  getTranslation() {
    return of(fr);
  }
}

@Component({ selector: 'app-header', standalone: true, template: '' })
class HeaderStub {}

function action(id: number, options: number): ActionAActualiser {
  return {
    id_operation: id, libelle: `Action ${id}`, code_affichage: null,
    statut: 'a_actualiser', confiance: 'a_arbitrer', ancien_code: 'CS14', ancien_libelle: 'Suivi',
    suggestion_code: '', suggestion_libelle: '', suggestion_id: null, note: '',
    type_actuel_id: 1, type_actuel_code: 'CS14', type_actuel_libelle: 'Suivi',
    options: Array.from({ length: options }, (_, i) => ({ id: 100 + i, code: `CS.1.${i}`, libelle: 'x' })) as never,
    a_un_suivi: true, actualise_par: null, actualise_le: null,
  };
}

function plan(id: number, slug: string, actions: ActionAActualiser[]): PlanAActualiser {
  return { id_pg: id, nom: `Plan ${id}`, slug, statut: 'valide', a_actualiser: actions, actualisees: [], automatiques: [] };
}

/** Lien vers le plan et acceptation des propositions plan par plan. */
describe('ActionsAActualiserComponent', () => {
  let fixture: ComponentFixture<ActionsAActualiserComponent>;
  let service: { aActualiser: jest.Mock; referentielsAActualiser: jest.Mock; accepterPropositions: jest.Mock };

  async function creer(plans: PlanAActualiser[], filtre: string | null = null): Promise<HTMLElement> {
    const donnees: ActionsAActualiserReponse = {
      passage: { id: 1, depuis: 'Eden 62', vers: 'Gestref V1', date: '2026-12-02' },
      total_a_actualiser: plans.reduce((n, p) => n + p.a_actualiser.length, 0),
      plans,
    };
    service = {
      aActualiser: jest.fn().mockReturnValue(of(donnees)),
      referentielsAActualiser: jest.fn().mockReturnValue(of({ referentiels: [] })),
      accepterPropositions: jest.fn().mockReturnValue(of({ acceptees: 1, plusieurs_options: 0, suivi_requis: 0 })),
    };
    await TestBed.configureTestingModule({
      imports: [ActionsAActualiserComponent, NoopAnimationsModule,
        TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FrLoader }, fallbackLang: 'fr' })],
      providers: [
        provideRouter([]),
        { provide: ReferentielActionsService, useValue: service },
        { provide: ActivatedRoute, useValue: { snapshot: { queryParamMap: convertToParamMap(filtre ? { plan: filtre } : {}) } } },
      ],
    })
      .overrideComponent(ActionsAActualiserComponent, { remove: { imports: [HeaderComponent] }, add: { imports: [HeaderStub] } })
      .compileComponents();
    fixture = TestBed.createComponent(ActionsAActualiserComponent);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('chaque bloc renvoie à son plan et accepte les propositions de ce seul plan', async () => {
    const el = await creer([plan(7, 'lacs', [action(1, 1), action(2, 3)]), plan(9, 'camargue', [action(3, 2)])]);

    const liens = el.querySelectorAll<HTMLAnchorElement>('[data-testid="a-actualiser-ouvrir-plan"]');
    expect([...liens].map(a => a.getAttribute('href'))).toEqual(['/plans/lacs', '/plans/camargue']);

    const boutons = el.querySelectorAll<HTMLButtonElement>('[data-testid="a-actualiser-accepter-plan"]');
    expect(boutons.length).toBe(1);  // la Camargue n'a pas d'action à un seul équivalent
    boutons[0].click();
    expect(service.accepterPropositions).toHaveBeenCalledWith(7);
    // Rechargement discret : seule la liste des types est relue, la page reste affichée.
    expect(service.aActualiser).toHaveBeenCalledTimes(2);
    expect(service.referentielsAActualiser).toHaveBeenCalledTimes(1);
    fixture.detectChanges();
    expect(el.querySelector('[data-testid="a-actualiser-ouvrir-plan"]')).not.toBeNull();
  });

  it('le bouton pour tous les plans ne paraît que si plusieurs plans attendent', async () => {
    let el = await creer([plan(7, 'lacs', [action(1, 1)]), plan(9, 'camargue', [action(3, 1)])]);
    const tous = el.querySelector<HTMLButtonElement>('[data-testid="a-actualiser-accepter-tout"]');
    expect(tous?.textContent).toContain('Accepter les propositions de tous les plans');
    tous!.click();
    expect(service.accepterPropositions).toHaveBeenCalledWith(null);

    TestBed.resetTestingModule();
    el = await creer([plan(7, 'lacs', [action(1, 1)])], '7');
    expect(el.querySelector('[data-testid="a-actualiser-accepter-tout"]')).toBeNull();
    expect(el.querySelector('[data-testid="a-actualiser-accepter-plan"]')).not.toBeNull();
  });

  it("pas de bouton dans un bloc dont aucune action n'a un seul équivalent", async () => {
    const el = await creer([plan(7, 'lacs', [action(1, 3)])]);
    expect(el.querySelector('[data-testid="a-actualiser-accepter-plan"]')).toBeNull();
  });

  it('#921 — une action qui attend depuis le passage précédent le dit', async () => {
    const ancienne = { ...action(1, 2), en_attente_depuis: '2026-10-05T10:00:00Z' };
    const el = await creer([plan(1, 'rn-a', [ancienne, action(2, 1)])]);
    const mentions = el.querySelectorAll('[data-testid="a-actualiser-depuis"]');
    expect(mentions.length).toBe(1);
    expect(mentions[0].textContent).toContain('En attente depuis le passage du 05/10/2026');
  });
});
