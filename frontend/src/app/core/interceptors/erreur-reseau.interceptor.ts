/**
 * #860 — Filet global : un échec que l'écran ne saurait pas expliquer est
 * signalé à l'utilisateur, en français, par un message court.
 *
 * - statut 0 (coupure réseau, serveur injoignable), toute requête ;
 * - 5xx sur une **écriture** (les lectures ont leur propre état d'erreur dans
 *   la page) ;
 * - 413 (envoi trop volumineux) et 429 (trop de demandes).
 *
 * L'erreur continue son chemin : l'écran garde sa propre gestion (motif
 * de l'API, formulaire conservé). Le message n'est pas répété à chaque
 * requête d'une rafale. Les appels de `/api/system/` (suivi de la mise à jour,
 * qui s'appuie justement sur leurs échecs) passent tels quels ; pendant une
 * mise à jour, `updateInterceptor`, placé à l'intérieur, a déjà absorbé les
 * erreurs « serveur indisponible ».
 */

import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateService } from '@ngx-translate/core';
import { catchError, throwError } from 'rxjs';

const LECTURES = new Set(['GET', 'HEAD', 'OPTIONS']);
const SILENCE_MS = 8000;
let dernier: { cle: string; quand: number } | null = null;

/** Pour les tests : oublie le dernier message signalé. */
export function oublierDernierMessageReseau(): void {
  dernier = null;
}

export function cleMessageReseau(statut: number, methode: string): string | null {
  if (statut === 0) return 'errors.reseau.connexionPerdue';
  if (statut === 413) return 'errors.reseau.tropVolumineux';
  if (statut === 429) return 'errors.reseau.tropDeRequetes';
  if (statut >= 500 && !LECTURES.has(methode.toUpperCase())) return 'errors.reseau.serveur';
  return null;
}

export const erreurReseauInterceptor: HttpInterceptorFn = (req, next) => {
  if (req.url.includes('/api/system/') || req.url.includes('/assets/')) {
    return next(req);
  }
  const snackBar = inject(MatSnackBar);
  const translate = inject(TranslateService);
  return next(req).pipe(
    catchError((error: unknown) => {
      if (error instanceof HttpErrorResponse) {
        const cle = cleMessageReseau(error.status, req.method);
        const maintenant = Date.now();
        if (cle && !(dernier && dernier.cle === cle && maintenant - dernier.quand < SILENCE_MS)) {
          dernier = { cle, quand: maintenant };
          try {
            snackBar.open(translate.instant(cle), translate.instant('common.actions.close'), { duration: 8000 });
          } catch {
            // Le message ne doit jamais masquer l'erreur d'origine.
          }
        }
      }
      return throwError(() => error);
    }),
  );
};
