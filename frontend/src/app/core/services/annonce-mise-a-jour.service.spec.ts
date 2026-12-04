import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';

import {
  AnnonceMiseAJour, AnnonceMiseAJourService, DELAI_EN_COURS_MS, DELAI_REPOS_MS, EtatAnnonceMiseAJour,
} from './annonce-mise-a-jour.service';

const URL = '/api/system/annonce/';
const MINUTE = 60_000;

function annonceDans(minutes: number, duree = 20): AnnonceMiseAJour {
  const debut = new Date(Date.now() + minutes * MINUTE);
  return {
    debut: debut.toISOString(),
    fin: new Date(debut.getTime() + duree * MINUTE).toISOString(),
    duree_minutes: duree, message: '', commencee: minutes <= 0,
  };
}

function etat(annonce: AnnonceMiseAJour | null, version = '0.1.80', lancee = false): EtatAnnonceMiseAJour {
  return { annonce, version, mise_a_jour_lancee: lancee };
}

/** #938 — suivi de l'annonce de mise à jour par chaque onglet. */
describe('AnnonceMiseAJourService (#938)', () => {
  let service: AnnonceMiseAJourService;
  let backend: HttpTestingController;

  beforeEach(() => {
    jest.useFakeTimers();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    service = TestBed.inject(AnnonceMiseAJourService);
    backend = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    service.ngOnDestroy();
    jest.useRealTimers();
  });

  function repondre(e: EtatAnnonceMiseAJour): void {
    backend.expectOne(URL).flush(e);
  }

  function serveurMuet(statut = 502): void {
    const req = backend.expectOne(URL);
    if (statut === 0) req.error(new ProgressEvent('error'), { status: 0 });
    else req.flush(null, { status: statut, statusText: 'Bad Gateway' });
  }

  it('sans annonce : pas de bandeau', () => {
    service.demarrer();
    repondre(etat(null));
    expect(service.etape()).toBeNull();
  });

  it('annonce à venir : « prévue », puis imminente à moins de 15 minutes', () => {
    service.demarrer();
    repondre(etat(annonceDans(120)));
    expect(service.etape()).toBe('prevue');
    expect(service.imminente()).toBe(false);

    service.rafraichir();
    repondre(etat(annonceDans(10)));
    expect(service.imminente()).toBe(true);
    expect(service.minutesAvantDebut()).toBe(10);
  });

  it('l\'heure passe : « en cours » sans nouvel appel', () => {
    service.demarrer();
    repondre(etat(annonceDans(1)));
    expect(service.etape()).toBe('prevue');
    service.maintenant.set(Date.now() + 2 * MINUTE);
    expect(service.etape()).toBe('en_cours');
  });

  it('serveur muet pendant une annonce commencée : reste « en cours », l\'annonce est gardée', () => {
    service.demarrer();
    repondre(etat(annonceDans(0)));
    jest.advanceTimersByTime(DELAI_EN_COURS_MS);
    serveurMuet(502);
    expect(service.injoignable()).toBe(true);
    expect(service.etape()).toBe('en_cours');
    expect(service.annonce()).not.toBeNull();
  });

  it('serveur muet juste avant l\'heure : « en cours » ; longtemps avant : une coupure n\'est pas une mise à jour', () => {
    service.demarrer();
    repondre(etat(annonceDans(5)));
    service.rafraichir();
    serveurMuet(0);
    expect(service.etape()).toBe('en_cours');

    service.rafraichir();
    repondre(etat(annonceDans(600)));
    service.rafraichir();
    serveurMuet(0);
    expect(service.etape()).toBe('prevue');
  });

  it('une autre version répond : « faite », même sans annonce', () => {
    service.demarrer();
    repondre(etat(annonceDans(0), '0.1.80'));
    service.rafraichir();
    repondre(etat(null, '1.0.0'));
    expect(service.etape()).toBe('faite');
    expect(service.nouvelleVersion()).toBe('1.0.0');
  });

  it('mise à jour lancée sans annonce : « en cours »', () => {
    service.demarrer();
    repondre(etat(null, '0.1.80', true));
    expect(service.etape()).toBe('en_cours');
  });

  it('rythme : rare au repos, serré pendant la mise à jour', () => {
    service.demarrer();
    repondre(etat(null));
    jest.advanceTimersByTime(DELAI_REPOS_MS - 1);
    backend.expectNone(URL);
    jest.advanceTimersByTime(1);
    repondre(etat(annonceDans(0)));
    jest.advanceTimersByTime(DELAI_EN_COURS_MS);
    backend.expectOne(URL);
  });

  it('démarrer deux fois ne double pas les appels', () => {
    service.demarrer();
    service.demarrer();
    repondre(etat(null));
    backend.verify();
  });
});
