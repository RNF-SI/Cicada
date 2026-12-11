/**
 * #919 — Supprimer un élément qui porte du suivi se confirme.
 *
 * Le serveur refuse (409 `porte_du_suivi`) la suppression d'un élément de
 * l'arborescence dont le contenu porte du suivi saisi. Sur un brouillon, sa
 * réponse dit comment confirmer : `confirmation` donne le nom du paramètre
 * d'URL à renvoyer. La fenêtre montre le suivi qui sera effacé ; confirmée,
 * la requête est rejouée telle quelle avec ce paramètre, et l'appelant reçoit
 * la réponse comme si la suppression avait réussi d'emblée. Annulée, l'appel
 * se termine sans valeur ni erreur : rien n'a été supprimé.
 *
 * Fait ici plutôt que dans chaque écran : toute suppression de l'arborescence
 * (DELETE d'un élément, « Retirer d'ici » qui supprime) passe par la même
 * confirmation, celles à venir comprises. Un refus sans `confirmation` — le
 * remplacement de toute l'arborescence par import — reste une erreur, que
 * l'écran affiche (`ouvrirSiSuppressionRefusee()`).
 *
 * L'intercepteur est chargé au démarrage : la fenêtre, elle, ne l'est qu'au
 * moment de s'ouvrir (import à la demande), pour ne pas alourdir le paquet
 * initial de l'application.
 */
import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { EMPTY, catchError, from, switchMap, throwError } from 'rxjs';
import { parametreDeConfirmation } from '../../shared/utils/suivi-emporte';

export const suiviEmporteInterceptor: HttpInterceptorFn = (req, next) => {
  const dialog = inject(MatDialog);

  return next(req).pipe(
    catchError((error: unknown) => {
      const parametre = error instanceof HttpErrorResponse ? parametreDeConfirmation(error) : null;
      // Déjà confirmée et encore refusée : ne pas redemander sans fin.
      if (!parametre || req.params.has(parametre)) return throwError(() => error);
      return from(import(
        '../../shared/components/modals/suppression-refusee-dialog/suppression-refusee-dialog.component'
      )).pipe(
        switchMap(fenetre => fenetre.confirmerSuppressionAvecSuivi(dialog, error)),
        switchMap(confirme => confirme
          ? next(req.clone({ setParams: { [parametre]: '1' } }))
          : EMPTY),
      );
    }),
  );
};
