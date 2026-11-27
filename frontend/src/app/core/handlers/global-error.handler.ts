/**
 * Global Error Handler pour Angular.
 *
 * Ce handler capture toutes les erreurs non-catchees dans l'application
 * et les envoie au LoggingService.
 */

import { ErrorHandler, Injectable, Injector, inject, NgZone } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateService } from '@ngx-translate/core';
import { LoggingService } from '../services/logging.service';

@Injectable()
export class GlobalErrorHandler implements ErrorHandler {
  private loggingService = inject(LoggingService);
  private ngZone = inject(NgZone);
  // Résolus à l'usage : le gestionnaire d'erreurs est créé avant le reste de
  // l'application, les injecter d'emblée fermerait une boucle de dépendances.
  private injector = inject(Injector);
  /** Le message « nouvelle version » est déjà à l'écran (#863). */
  private nouvelleVersionSignalee = false;

  /**
   * Gere les erreurs non-catchees.
   */
  handleError(error: Error | HttpErrorResponse): void {
    // Executer dans la zone Angular pour eviter les problemes de detection de changements
    this.ngZone.run(() => {
      this.processError(error);
    });
  }

  /**
   * Traite l'erreur selon son type.
   */
  private processError(error: Error | HttpErrorResponse): void {
    // Les erreurs HTTP sont deja gerees par l'interceptor
    if (error instanceof HttpErrorResponse) {
      // Ne pas re-logger, deja fait par l'interceptor
      return;
    }

    // Erreurs de chunk loading (lazy loading echoue)
    if (this.isChunkLoadError(error)) {
      this.loggingService.error('Chunk loading failed - application may need refresh', error, {
        type: 'chunk_load_error',
      });
      this.signalerNouvelleVersion();
      return;
    }

    // Erreurs de rejection de promesse non geree
    if (this.isUnhandledRejection(error)) {
      this.loggingService.error('Unhandled promise rejection', error, {
        type: 'unhandled_rejection',
      });
      return;
    }

    // Autres erreurs JavaScript
    this.loggingService.error('Unhandled error', error, {
      type: 'javascript_error',
      component: this.extractComponentName(error),
    });

    // En dev, re-throw pour voir l'erreur dans la console
    // En prod, l'erreur est loggee mais l'app continue
    if (typeof console !== 'undefined') {
      console.error('GlobalErrorHandler caught:', error);
    }
  }

  /**
   * #863 — Une page chargée à la demande est introuvable : après une mise à
   * jour, les fichiers de l'ancienne version n'existent plus, et un onglet
   * resté ouvert ne pouvait plus naviguer, sans un mot. On le dit, avec un
   * bouton « Recharger ». Pas de rechargement d'office : une saisie en cours
   * serait perdue. Un seul message, même si plusieurs clics échouent.
   */
  private signalerNouvelleVersion(): void {
    if (this.nouvelleVersionSignalee) return;
    this.nouvelleVersionSignalee = true;
    try {
      const translate = this.injector.get(TranslateService);
      this.injector
        .get(MatSnackBar)
        .open(
          translate.instant('errors.nouvelleVersion.message'),
          translate.instant('errors.nouvelleVersion.recharger'),
        )
        .onAction()
        .subscribe(() => this.recharger());
    } catch {
      // L'affichage du message ne doit jamais faire échouer le gestionnaire d'erreurs.
      this.nouvelleVersionSignalee = false;
    }
  }

  /** Isolé pour les tests : `window.location.reload` ne se remplace pas. */
  protected recharger(): void {
    window.location.reload();
  }

  /**
   * Detecte les erreurs de chargement d'un fichier de route (libellés de
   * Chromium, Firefox et Safari, y compris enveloppés dans un rejet de promesse).
   */
  private isChunkLoadError(error: Error): boolean {
    const message = error.message ?? '';
    return (
      error.name === 'ChunkLoadError' ||
      message.includes('Loading chunk') ||
      message.includes('Failed to fetch dynamically imported module') ||
      message.includes('error loading dynamically imported module') ||
      message.includes('Importing a module script failed')
    );
  }

  /**
   * Detecte les rejections de promesse non gerees.
   */
  private isUnhandledRejection(error: unknown): boolean {
    return error instanceof PromiseRejectionEvent;
  }

  /**
   * Extrait le nom du composant de la stack trace si possible.
   */
  private extractComponentName(error: Error): string | undefined {
    const stack = error.stack;
    if (!stack) return undefined;

    // Chercher un pattern comme "at MyComponent.ngOnInit"
    const match = stack.match(/at (\w+Component)\./);
    return match ? match[1] : undefined;
  }
}
