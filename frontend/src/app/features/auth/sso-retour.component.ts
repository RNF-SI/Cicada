import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule } from '@ngx-translate/core';

import { AuthService } from '../../core/services/auth.service';

/** Page de l'application où revenir : un chemin interne, jamais une adresse. */
export function suiteSure(suite: unknown): string {
  return typeof suite === 'string' && /^\/(?!\/)/.test(suite) && !suite.includes('\\') && !suite.startsWith('/auth/')
    ? suite
    : '/accueil';
}

/**
 * #690 — Retour d'un fournisseur d'identité (Keycloak…).
 *
 * Le backend a vérifié la réponse du fournisseur et rattaché la personne à son
 * compte CICADA ; il renvoie ici avec un ticket à usage unique, que cette page
 * échange contre la session CICADA, puis elle ouvre la page demandée.
 */
@Component({
  selector: 'app-sso-retour',
  standalone: true,
  imports: [RouterLink, MatProgressSpinnerModule, TranslateModule],
  changeDetection: ChangeDetectionStrategy.Eager,
  template: `
    <div class="sso-retour">
      @if (erreur(); as message) {
        <div class="info-block info-block-error" role="alert" data-testid="sso-retour-erreur">
          <div class="info-block-icon"></div>
          <div class="info-block-content">
            <p class="info-block-content-text">{{ message }}</p>
          </div>
        </div>
        <a routerLink="/auth/login">{{ 'auth.login.sso.retourConnexion' | translate }}</a>
      } @else {
        <mat-spinner diameter="36"></mat-spinner>
        <p class="text-mention">{{ 'auth.login.sso.enCours' | translate }}</p>
      }
    </div>
  `,
  styles: [`
    .sso-retour {
      min-height: 60vh;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 16px;
      padding: 24px;
      max-width: 520px;
      margin: 0 auto;
    }
  `],
})
export class SsoRetourComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly authService = inject(AuthService);

  readonly erreur = signal<string | null>(null);

  ngOnInit(): void {
    const params = this.route.snapshot.queryParamMap;
    const ticket = params.get('ticket');
    const suite = suiteSure(params.get('suite'));
    if (!ticket) {
      this.router.navigate(['/auth/login'], { queryParams: { sso_erreur: 'session_expiree' } });
      return;
    }
    this.authService.connexionParTicket(ticket).subscribe({
      // `replaceUrl` : le ticket ne reste pas dans l'historique du navigateur.
      next: () => this.router.navigateByUrl(suite, { replaceUrl: true }),
      error: (err: Error) => this.erreur.set(err.message),
    });
  }
}
