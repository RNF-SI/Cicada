import { ChangeDetectionStrategy, Component, computed, effect, inject, untracked } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink } from '@angular/router';
import { filter, map, startWith } from 'rxjs';
import { TranslateModule } from '@ngx-translate/core';

import { AuthService } from '../../../core/services/auth.service';
import { NouveautesService } from '../../../core/services/nouveautes.service';

/**
 * #974 — « Quoi de neuf dans la version X.Y.Z ? » : après une mise à jour, au
 * premier chargement de chaque compte, un bandeau mène à la page
 * « Nouveautés ». Refermé (ou la page ouverte), il ne revient qu'à la
 * version suivante.
 *
 * Sans dépendance Material : il est dans le bundle initial.
 */
@Component({
  selector: 'app-nouveautes-bandeau',
  standalone: true,
  imports: [RouterLink, TranslateModule],
  templateUrl: './nouveautes-bandeau.component.html',
  styleUrl: './nouveautes-bandeau.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class NouveautesBandeauComponent {
  private readonly auth = inject(AuthService);
  private readonly nouveautes = inject(NouveautesService);
  private readonly router = inject(Router);

  private readonly url = toSignal(
    this.router.events.pipe(
      filter(e => e instanceof NavigationEnd),
      map(() => this.router.url),
      startWith(this.router.url),
    ),
    { initialValue: '' },
  );

  /** Pages d'administration : le bandeau s'écarte de leur barre latérale fixe. */
  readonly dansAdministration = computed(() => this.url().startsWith('/administration'));

  readonly version = this.nouveautes.versionEnService;

  /**
   * Pas sur la page « Nouveautés » elle-même, ni sur les pages de connexion,
   * ni pendant une impersonation (le compte visualisé le verra lui-même).
   */
  readonly visible = computed(() => this.auth.isAuthenticated() && !this.auth.isImpersonating()
    && this.nouveautes.aVoir() && !this.url().startsWith('/nouveautes') && !this.url().startsWith('/auth'));

  private readonly compte = computed(() => this.auth.currentUser()?.id ?? null);

  constructor() {
    // Le compte se connaît après le chargement, et change à la connexion ou
    // à l'impersonation : on relit pour le nouveau.
    effect(() => {
      const compte = this.compte();
      untracked(() => {
        this.nouveautes.oublier();
        if (compte !== null) this.nouveautes.charger();
      });
    });
  }

  fermer(): void {
    this.nouveautes.marquerVues();
  }
}
