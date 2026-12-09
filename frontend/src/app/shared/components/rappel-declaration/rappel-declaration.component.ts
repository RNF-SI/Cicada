import { ChangeDetectionStrategy, Component, effect, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink } from '@angular/router';
import { filter, map, startWith } from 'rxjs';
import { TranslateModule } from '@ngx-translate/core';

import { AuthService } from '../../../core/services/auth.service';
import { RappelDeclarationService } from '../../../core/services/rappel-declaration.service';

/**
 * Bandeau du super administrateur, sur toutes les pages : RNF ne sait pas quel
 * organisme utilise l'instance. Il mène au bloc « Faire connaître votre
 * structure à RNF » d'*Administration › Mise à jour* et disparaît dès que le
 * nom est enregistré. « Plus tard » le remet à la prochaine session : il
 * rappelle, il ne bloque pas.
 *
 * Sans dépendance Material : il est dans le bundle initial.
 */
@Component({
  selector: 'app-rappel-declaration',
  standalone: true,
  imports: [RouterLink, TranslateModule],
  templateUrl: './rappel-declaration.component.html',
  styleUrl: './rappel-declaration.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class RappelDeclarationComponent {
  private readonly auth = inject(AuthService);
  private readonly rappel = inject(RappelDeclarationService);

  private readonly router = inject(Router);

  readonly visible = this.rappel.visible;

  /**
   * Pages d'administration : leur barre latérale, fixe, recouvre le bord gauche
   * de l'écran. Le bandeau s'en écarte, sinon son texte commence dessous.
   */
  readonly dansAdministration = toSignal(
    this.router.events.pipe(
      filter(e => e instanceof NavigationEnd),
      map(() => this.router.url),
      startWith(this.router.url),
      map(url => url.startsWith('/administration')),
    ),
    { initialValue: false },
  );

  constructor() {
    // Le compte se connaît après le chargement, et change à la connexion.
    effect(() => {
      if (this.auth.isSuperAdmin()) this.rappel.verifier();
      else this.rappel.oublier();
    });
  }

  reporter(): void {
    this.rappel.reporter();
  }
}
