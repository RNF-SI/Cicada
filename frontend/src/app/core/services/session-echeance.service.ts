import { Injectable, OnDestroy, inject } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateService } from '@ngx-translate/core';
import { Subscription, interval } from 'rxjs';

import { AuthService } from './auth.service';

/** Prévenir à partir de 10 minutes avant l'échéance. */
export const SEUIL_AVERTISSEMENT_MS = 10 * 60 * 1000;

/**
 * #856 — Prévient avant la fin de la session (durée absolue, 7 jours par
 * défaut) : au-delà, le serveur refuse le rafraîchissement et l'utilisateur
 * repart vers la connexion. Une saisie non enregistrée serait perdue ; le
 * message laisse le temps de l'enregistrer.
 *
 * Une seule fois par session (de nouveau après une reconnexion), jamais en
 * impersonation (session d'une heure, tenue par le serveur).
 */
@Injectable({ providedIn: 'root' })
export class SessionEcheanceService implements OnDestroy {
  private readonly auth = inject(AuthService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);

  private abonnement?: Subscription;
  /** Échéance déjà annoncée (une fois par session). */
  private prevenuePour: number | null = null;

  demarrer(): void {
    if (this.abonnement) return;
    this.abonnement = interval(60_000).subscribe(() => this.verifier());
    this.verifier();
  }

  verifier(maintenant = Date.now()): void {
    if (!this.auth.isAuthenticated() || this.auth.isImpersonating()) return;
    const fin = this.auth.finDeSession();
    if (fin === null) return;
    const reste = fin - maintenant;
    if (reste <= 0 || reste > SEUIL_AVERTISSEMENT_MS || this.prevenuePour === fin) return;
    this.prevenuePour = fin;
    this.snackBar.open(
      this.translate.instant('session.echeance', { minutes: Math.max(1, Math.ceil(reste / 60_000)) }),
      this.translate.instant('common.actions.close'),
    );
  }

  ngOnDestroy(): void {
    this.abonnement?.unsubscribe();
  }
}
