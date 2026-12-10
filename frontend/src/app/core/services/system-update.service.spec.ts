import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';

import { SystemUpdateService } from './system-update.service';

/** #957 — pastille « Mise à jour » du menu d'administration. */
describe('SystemUpdateService — version plus récente publiée (#957)', () => {
  let service: SystemUpdateService;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    service = TestBed.inject(SystemUpdateService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('retient la version publiée quand elle est plus récente', () => {
    service.rafraichirMiseAJourDisponible();
    http.expectOne('/api/system/mise-a-jour-disponible/')
      .flush({ update_available: true, current_version: '1.0.5', latest_version: '1.1.0' });
    expect(service.miseAJourDisponible()).toBe('1.1.0');
  });

  it('rien quand l\'application est à jour ou que l\'appel échoue', () => {
    service.rafraichirMiseAJourDisponible();
    http.expectOne('/api/system/mise-a-jour-disponible/')
      .flush({ update_available: false, current_version: '1.0.5', latest_version: '1.0.5' });
    expect(service.miseAJourDisponible()).toBeNull();

    service.miseAJourDisponible.set('1.1.0');
    service.rafraichirMiseAJourDisponible();
    http.expectOne('/api/system/mise-a-jour-disponible/').flush('', { status: 500, statusText: 'Erreur' });
    expect(service.miseAJourDisponible()).toBeNull();
  });

  it('suit la page « Mise à jour » (« Vérifier les mises à jour » relit la version)', () => {
    service.getVersion().subscribe();
    http.expectOne('/api/system/version/')
      .flush({ update_available: true, current_version: '1.0.5', latest_version: '1.2.0', last_check: null });
    expect(service.miseAJourDisponible()).toBe('1.2.0');
  });
});
