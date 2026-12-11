import { TestBed } from '@angular/core/testing';
import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateModule } from '@ngx-translate/core';

import { signal } from '@angular/core';

import { AnnonceMiseAJourService, EtapeMiseAJour } from '../services/annonce-mise-a-jour.service';
import { erreurReseauInterceptor, oublierDernierMessageReseau } from './erreur-reseau.interceptor';

/** #860 — coupure réseau ou refus du serveur pendant une écriture : message explicite. */
describe('erreurReseauInterceptor (#860)', () => {
  let http: HttpClient;
  let backend: HttpTestingController;
  let ouvrir: jest.Mock;
  const etape = signal<EtapeMiseAJour | null>(null);

  beforeEach(() => {
    etape.set(null);
    oublierDernierMessageReseau();
    ouvrir = jest.fn();
    TestBed.configureTestingModule({
      imports: [TranslateModule.forRoot()],
      providers: [
        provideHttpClient(withInterceptors([erreurReseauInterceptor])),
        provideHttpClientTesting(),
        { provide: MatSnackBar, useValue: { open: ouvrir } },
        { provide: AnnonceMiseAJourService, useValue: { etape } },
      ],
    });
    http = TestBed.inject(HttpClient);
    backend = TestBed.inject(HttpTestingController);
  });

  afterEach(() => backend.verify());

  function echouer(methode: 'GET' | 'POST', url: string, statut: number): unknown {
    let recue: unknown;
    const appel = methode === 'GET' ? http.get(url) : http.post(url, {});
    appel.subscribe({ error: (e) => (recue = e) });
    const req = backend.expectOne(url);
    if (statut === 0) req.error(new ProgressEvent('error'), { status: 0 });
    else req.flush({ detail: 'refus' }, { status: statut, statusText: 'x' });
    return recue;
  }

  it('coupure réseau pendant une écriture : message « connexion perdue », l\'erreur suit son chemin', () => {
    const recue = echouer('POST', '/api/plans/enjeux/', 0);
    expect(ouvrir).toHaveBeenCalledWith('errors.reseau.connexionPerdue', 'common.actions.close', expect.anything());
    expect(recue).toBeTruthy();
  });

  it('5xx sur une écriture : message ; sur une lecture : rien (la page a son état d\'erreur)', () => {
    echouer('GET', '/api/plans/plans/', 500);
    expect(ouvrir).not.toHaveBeenCalled();
    echouer('POST', '/api/plans/plans/', 500);
    expect(ouvrir).toHaveBeenCalledWith('errors.reseau.serveur', 'common.actions.close', expect.anything());
  });

  it('413 et 429 : message dédié ; 400 : rien (l\'écran montre le motif)', () => {
    echouer('POST', '/api/plans/documents/', 400);
    expect(ouvrir).not.toHaveBeenCalled();
    echouer('POST', '/api/plans/documents/', 413);
    expect(ouvrir).toHaveBeenLastCalledWith('errors.reseau.tropVolumineux', 'common.actions.close', expect.anything());
    echouer('GET', '/api/plans/plans/', 429);
    expect(ouvrir).toHaveBeenLastCalledWith('errors.reseau.tropDeRequetes', 'common.actions.close', expect.anything());
  });

  it('une rafale d\'échecs ne répète pas le message', () => {
    echouer('GET', '/api/a/', 0);
    echouer('GET', '/api/b/', 0);
    expect(ouvrir).toHaveBeenCalledTimes(1);
  });

  it('le suivi de la mise à jour passe tel quel', () => {
    echouer('GET', '/api/system/update/status/', 0);
    expect(ouvrir).not.toHaveBeenCalled();
  });

  it('#938 — pendant une mise à jour annoncée : message « mise à jour en cours », saisie conservée', () => {
    etape.set('en_cours');
    echouer('POST', '/api/plans/enjeux/', 502);
    expect(ouvrir).toHaveBeenCalledWith('errors.reseau.miseAJour', 'common.actions.close', expect.anything());
  });

  it('#938 — mise à jour seulement prévue : message habituel', () => {
    etape.set('prevue');
    echouer('POST', '/api/plans/enjeux/', 0);
    expect(ouvrir).toHaveBeenCalledWith('errors.reseau.connexionPerdue', 'common.actions.close', expect.anything());
  });
});
