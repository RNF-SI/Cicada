/**
 * #855 — Ne pas perdre une saisie en quittant la page.
 *
 * Un écran de saisie implémente {@link AvecSaisieNonEnregistree} ; sa route
 * porte `canDeactivate: [saisieNonEnregistreeGuard]`, et l'écran appelle
 * {@link avertirAvantFermeture} pour la fermeture de l'onglet et F5.
 *
 * La confirmation est celle du navigateur (`window.confirm`), pas une fenêtre
 * Material : `AppComponent` ferme toutes les modales au début de chaque
 * navigation, une fenêtre ouverte par la garde serait refermée aussitôt.
 */
import { DestroyRef, inject } from '@angular/core';
import { CanDeactivateFn } from '@angular/router';
import { TranslateService } from '@ngx-translate/core';

export interface AvecSaisieNonEnregistree {
  /** Vrai quand la saisie affichée diffère de ce qui est enregistré. */
  aDesModificationsNonEnregistrees(): boolean;
}

/** Demande confirmation avant d'abandonner une saisie modifiée ; vrai = on peut partir. */
export function confirmerAbandonSaisie(modifiee: boolean, translate: TranslateService): boolean {
  if (!modifiee) return true;
  return window.confirm(translate.instant('common.saisieNonEnregistree.confirmer'));
}

export const saisieNonEnregistreeGuard: CanDeactivateFn<AvecSaisieNonEnregistree> = (composant) => {
  const modifiee = typeof composant?.aDesModificationsNonEnregistrees === 'function'
    && composant.aDesModificationsNonEnregistrees();
  return confirmerAbandonSaisie(modifiee, inject(TranslateService));
};

/**
 * Fermeture de l'onglet, F5, adresse saisie à la main : le navigateur affiche
 * son propre avertissement (son texte ne se personnalise pas). À appeler dans
 * le constructeur (contexte d'injection) ; l'écouteur part avec le composant.
 */
export function avertirAvantFermeture(modifiee: () => boolean): void {
  const ecouteur = (evenement: BeforeUnloadEvent) => {
    if (!modifiee()) return;
    evenement.preventDefault();
    evenement.returnValue = '';
  };
  window.addEventListener('beforeunload', ecouteur);
  inject(DestroyRef).onDestroy(() => window.removeEventListener('beforeunload', ecouteur));
}

/** État de référence d'une saisie (après chargement ou enregistrement), comparé à la saisie courante. */
export class InstantaneSaisie {
  private reference: string | null = null;

  poser(valeur: unknown): void {
    this.reference = JSON.stringify(valeur);
  }

  differe(valeur: unknown): boolean {
    return this.reference !== null && JSON.stringify(valeur) !== this.reference;
  }
}
