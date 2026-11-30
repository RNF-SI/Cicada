import { Observable, Observer, Subscription } from 'rxjs';

/**
 * #861 — Seule la dernière demande compte.
 *
 * Un écran qui relance une requête à chaque changement de filtre, sans
 * annuler la précédente, peut recevoir les réponses dans le désordre (hub
 * lent, Bilan lourd) : la liste et les compteurs ne correspondent plus aux
 * filtres affichés, sans rien signaler. `lancer()` désabonne la demande
 * précédente — ce qui interrompt aussi la requête HTTP — avant de s'abonner
 * à la nouvelle : une réponse en retard ne peut plus écraser la plus récente.
 *
 * Une instance par flux (liste, compteurs…), gardée en champ du composant.
 */
export class DerniereDemande {
  private abonnement: Subscription | null = null;

  lancer<T>(requete: Observable<T>, observateur: Partial<Observer<T>>): Subscription {
    this.abonnement?.unsubscribe();
    const abonnement = requete.subscribe(observateur);
    this.abonnement = abonnement;
    return abonnement;
  }

  annuler(): void {
    this.abonnement?.unsubscribe();
    this.abonnement = null;
  }
}
