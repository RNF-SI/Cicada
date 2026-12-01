import { TestBed } from '@angular/core/testing';
import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Router } from '@angular/router';

import { planDistantInterceptor, referenceDistante } from './plan-distant.interceptor';

/**
 * #870 — L'intercepteur réécrit TOUS les appels `/api/plans/` quand la page est
 * celle d'un plan distant (`/plans/<instance>:<slug>/…`) : une erreur ici
 * enverrait les écrans d'un plan local vers l'instantané d'un autre, ou
 * l'inverse.
 */
describe('planDistantInterceptor (#870)', () => {
  let http: HttpClient;
  let backend: HttpTestingController;
  let url: string;

  beforeEach(() => {
    url = '/plans/camargue/enjeux';
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([planDistantInterceptor])),
        provideHttpClientTesting(),
        { provide: Router, useValue: { get url() { return url; } } },
      ],
    });
    http = TestBed.inject(HttpClient);
    backend = TestBed.inject(HttpTestingController);
  });

  afterEach(() => backend.verify());

  it('plan local (slug) : les appels ne sont pas réécrits', () => {
    http.get('/api/plans/enjeux/by-plan/10/').subscribe();
    backend.expectOne('/api/plans/enjeux/by-plan/10/').flush({});
  });

  it('plan distant (instance:slug) : /api/plans/… → /api/exploration/distant/<ref>/…', () => {
    url = '/plans/rnf:camargue/enjeux?onglet=fcr';
    http.get('/api/plans/enjeux/by-plan/10/').subscribe();
    backend.expectOne('/api/exploration/distant/rnf%3Acamargue/enjeux/by-plan/10/').flush({});
  });

  it('les écritures sont réécrites aussi (le serveur les refuse pour un instantané)', () => {
    url = '/plans/rnf:camargue';
    http.post('/api/plans/enjeux/', { libelle: 'x' }).subscribe({ error: () => undefined });
    const req = backend.expectOne('/api/exploration/distant/rnf%3Acamargue/enjeux/');
    expect(req.request.method).toBe('POST');
    req.flush({}, { status: 405, statusText: 'Method Not Allowed' });
  });

  it('les autres API (validations, notifications) ne sont jamais touchées', () => {
    url = '/plans/rnf:camargue';
    http.get('/api/notifications/').subscribe();
    backend.expectOne('/api/notifications/').flush({});
  });

  it('referenceDistante : seules les références « instance:slug » sous /plans/', () => {
    expect(referenceDistante('/plans/rnf:camargue/enjeux')).toBe('rnf:camargue');
    expect(referenceDistante('/plans/camargue')).toBeNull();
    expect(referenceDistante('/exploration/plans/rnf:camargue')).toBeNull();
    expect(referenceDistante('/plans/rnf:camargue#fiche')).toBe('rnf:camargue');
  });
});
