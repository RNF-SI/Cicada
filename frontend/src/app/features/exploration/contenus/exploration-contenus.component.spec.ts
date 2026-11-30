import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, convertToParamMap, ParamMap, provideRouter } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';
import { BehaviorSubject, Subject } from 'rxjs';

import { ExplorationContenusComponent } from './exploration-contenus.component';
import { ExplorationService } from '../../../core/services/exploration.service';

/**
 * #861 — Deux filtres cochés coup sur coup, réponses du hub reçues dans le
 * désordre : l'écran affiche la dernière recherche demandée.
 */
describe('ExplorationContenusComponent — réponses dans le désordre (#861)', () => {
  it('la réponse en retard de la première recherche n\'écrase pas la seconde', () => {
    const reponses: Subject<any>[] = [];
    const chercherContenus = jest.fn(() => {
      const s = new Subject<any>();
      reponses.push(s);
      return s.asObservable();
    });
    const vide = () => new BehaviorSubject<any[]>([]).asObservable();
    const params = new BehaviorSubject<ParamMap>(convertToParamMap({ q: 'loutre' }));
    TestBed.configureTestingModule({
      imports: [ExplorationContenusComponent, TranslateModule.forRoot()],
      providers: [
        { provide: ExplorationService, useValue: new Proxy({ chercherContenus } as any, {
          get: (cible, nom) => cible[nom] ?? vide,
        }) },
        provideRouter([]),
        // Après provideRouter, qui fournit sa propre route racine.
        { provide: ActivatedRoute, useValue: { queryParamMap: params.asObservable() } },
      ],
    });
    const composant = TestBed.createComponent(ExplorationContenusComponent).componentInstance;
    params.next(convertToParamMap({ q: 'castor' }));
    expect(chercherContenus).toHaveBeenCalledTimes(2);

    const page = (titre: string) => ({
      results: [{ titre }], compteurs: { enjeu: 1 },
      pagination: { count: 1, current_page: 1, total_pages: 1 },
    });
    reponses[1].next(page('castor'));
    reponses[0].next(page('loutre (en retard)'));

    expect(composant.resultats()).toEqual([{ titre: 'castor' }]);
  });
});
