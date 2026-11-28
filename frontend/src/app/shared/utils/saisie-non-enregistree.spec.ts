import { TestBed } from '@angular/core/testing';
import { TranslateService } from '@ngx-translate/core';

import {
  AvecSaisieNonEnregistree, InstantaneSaisie, confirmerAbandonSaisie, saisieNonEnregistreeGuard,
} from './saisie-non-enregistree';

/** #855 — quitter une saisie modifiée demande confirmation ; une saisie intacte se quitte. */
describe('Saisie non enregistrée (#855)', () => {
  let confirmer: jest.SpyInstance;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [{ provide: TranslateService, useValue: { instant: (cle: string) => cle } }],
    });
    confirmer = jest.spyOn(window, 'confirm');
  });

  afterEach(() => confirmer.mockRestore());

  const garde = (composant: AvecSaisieNonEnregistree | null) =>
    TestBed.runInInjectionContext(() => saisieNonEnregistreeGuard(composant as any, null as any, null as any, null as any));

  it('laisse partir sans question quand rien n\'a changé', () => {
    expect(garde({ aDesModificationsNonEnregistrees: () => false })).toBe(true);
    expect(confirmer).not.toHaveBeenCalled();
  });

  it('demande confirmation quand la saisie a changé, avec le texte traduit', () => {
    confirmer.mockReturnValue(false);
    expect(garde({ aDesModificationsNonEnregistrees: () => true })).toBe(false);
    expect(confirmer).toHaveBeenCalledWith('common.saisieNonEnregistree.confirmer');

    confirmer.mockReturnValue(true);
    expect(garde({ aDesModificationsNonEnregistrees: () => true })).toBe(true);
  });

  it('ne bloque pas un composant qui ne dit rien de sa saisie', () => {
    expect(garde(null)).toBe(true);
    expect(garde({} as AvecSaisieNonEnregistree)).toBe(true);
  });

  it('confirmerAbandonSaisie ne demande rien sans modification', () => {
    const translate = { instant: (cle: string) => cle } as TranslateService;
    expect(confirmerAbandonSaisie(false, translate)).toBe(true);
    expect(confirmer).not.toHaveBeenCalled();
  });

  it('l\'instantané compare la saisie à son état de référence', () => {
    const i = new InstantaneSaisie();
    expect(i.differe({ a: 1 })).toBe(false);      // sans référence : rien à protéger
    i.poser({ a: 1, b: [1, 2] });
    expect(i.differe({ a: 1, b: [1, 2] })).toBe(false);
    expect(i.differe({ a: 2, b: [1, 2] })).toBe(true);
    i.poser({ a: 2, b: [1, 2] });                   // après enregistrement
    expect(i.differe({ a: 2, b: [1, 2] })).toBe(false);
  });
});
