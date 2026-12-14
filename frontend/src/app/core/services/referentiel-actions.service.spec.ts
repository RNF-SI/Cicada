import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';

import { EtatReferentiel, ReferentielActionsService } from './referentiel-actions.service';

/** #956 — pastille « Référentiels » du menu d'administration. */
describe('ReferentielActionsService — versions livrées à décider (#956)', () => {
  let service: ReferentielActionsService;
  let http: HttpTestingController;

  const version = (code: string, applicable: boolean) => ({
    nom: code.toLowerCase(), code, libelle: code, depuis: '', applicable, en_service: !applicable,
    sans_table: false,
  });
  const ref = (code: string, ...versions: ReturnType<typeof version>[]): EtatReferentiel => ({
    code, libelle: code, en_service: { code: 'X', libelle: 'X' }, versions, passage: null,
  });

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    service = TestBed.inject(ReferentielActionsService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('lit le total des versions à décider', () => {
    service.rafraichirVersionsADecider();
    http.expectOne('/api/plans/referentiels/admin/a-decider/').flush({ total: 2, versions: [] });
    expect(service.versionsADecider()).toBe(2);
  });

  it('retombe à zéro si l\'appel échoue', () => {
    service.versionsADecider.set(3);
    service.rafraichirVersionsADecider();
    http.expectOne('/api/plans/referentiels/admin/a-decider/')
      .flush('', { status: 500, statusText: 'Erreur' });
    expect(service.versionsADecider()).toBe(0);
  });

  it('suit la page « Référentiels » : état chargé puis passage appliqué', () => {
    service.etatAdmin().subscribe();
    http.expectOne('/api/plans/referentiels/admin/').flush({ referentiels: [
      ref('TYPE_ACTION', version('GESTREF_V1', true)),
      ref('PRESSREF', version('PRESSREF_V1', false)),
    ] });
    expect(service.versionsADecider()).toBe(1);

    service.passageAdmin('TYPE_ACTION', 'appliquer', 'gestref_v1').subscribe();
    http.expectOne('/api/plans/referentiels/admin/TYPE_ACTION/appliquer/').flush({ referentiels: [
      ref('TYPE_ACTION', version('GESTREF_V1', false)),
    ] });
    http.match('/api/plans/referentiel-actions/a-actualiser/compte/');
    expect(service.versionsADecider()).toBe(0);
  });
});
