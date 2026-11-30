import { TestBed, fakeAsync, tick } from '@angular/core/testing';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { TranslateModule } from '@ngx-translate/core';
import { of, throwError } from 'rxjs';

import { TaxonAutocompleteComponent } from './taxon-autocomplete/taxon-autocomplete.component';
import { HabitatAutocompleteComponent } from './habitat-autocomplete/habitat-autocomplete.component';
import { TaxonomyService } from '../../core/services/taxonomy.service';
import { HabitatService } from '../../core/services/habitat.service';

/**
 * #860 — Une recherche répond encore après une erreur : l'erreur HTTP est
 * absorbée dans le `switchMap`, au lieu de terminer le flux jusqu'au
 * rechargement de la page ; l'indicateur de chargement s'éteint.
 */
describe('Autocomplétions : une erreur ne tue pas la recherche (#860)', () => {
  const cas = [
    { nom: 'taxon', composant: TaxonAutocompleteComponent, service: TaxonomyService },
    { nom: 'habitat', composant: HabitatAutocompleteComponent, service: HabitatService },
  ] as const;

  for (const c of cas) {
    it(`${c.nom} : après un échec, la saisie suivante affiche des résultats`, fakeAsync(() => {
      const autocomplete = jest.fn()
        .mockReturnValueOnce(throwError(() => ({ status: 500 })))
        .mockReturnValue(of([{ cd_nom: 1, cd_hab: 1, nom_complet: 'Résultat', lb_hab_fr: 'Résultat' }]));
      TestBed.configureTestingModule({
        imports: [c.composant, NoopAnimationsModule, TranslateModule.forRoot()],
        providers: [{ provide: c.service, useValue: { autocomplete } }],
      });
      const fixture = TestBed.createComponent(c.composant as any);
      const composant = fixture.componentInstance as any;
      fixture.detectChanges();

      composant.searchControl.setValue('lou');
      tick(400);
      expect(composant.isLoading()).toBe(false);
      expect(composant.results()).toEqual([]);

      composant.searchControl.setValue('loup');
      tick(400);
      expect(autocomplete).toHaveBeenCalledTimes(2);
      expect(composant.results().length).toBe(1);
      fixture.destroy();
    }));
  }
});
