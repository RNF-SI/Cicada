import { Subject } from 'rxjs';
import { DerniereDemande } from './derniere-demande';

describe('DerniereDemande (#861)', () => {
  it('réponses inversées : seule la dernière demandée est retenue', () => {
    const demande = new DerniereDemande();
    const premiere = new Subject<string>();
    const seconde = new Subject<string>();
    const recues: string[] = [];

    demande.lancer(premiere, { next: (v) => recues.push(v) });
    demande.lancer(seconde, { next: (v) => recues.push(v) });
    seconde.next('filtres B');
    premiere.next('filtres A (en retard)');

    expect(recues).toEqual(['filtres B']);
    expect(premiere.observed).toBe(false);   // requête précédente interrompue
  });

  it('annuler() coupe la demande en cours', () => {
    const demande = new DerniereDemande();
    const flux = new Subject<number>();
    const recues: number[] = [];
    demande.lancer(flux, { next: (v) => recues.push(v) });
    demande.annuler();
    flux.next(1);
    expect(recues).toEqual([]);
  });
});
