import { ChangeDetectionStrategy, Component, OnInit, computed, inject } from '@angular/core';
import { TranslateModule } from '@ngx-translate/core';

import { AnnonceMiseAJourService } from '../../../core/services/annonce-mise-a-jour.service';

/**
 * #938 — Bandeau d'une mise à jour annoncée, sur toutes les pages (connexion
 * comprise) : prévue, en cours, faite. Non refermable : il dit quand
 * enregistrer, et qu'une saisie restée à l'écran n'est pas perdue.
 *
 * Sans dépendance Material : il est dans le bundle initial.
 */
@Component({
  selector: 'app-annonce-mise-a-jour',
  standalone: true,
  imports: [TranslateModule],
  templateUrl: './annonce-mise-a-jour.component.html',
  styleUrl: './annonce-mise-a-jour.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class AnnonceMiseAJourComponent implements OnInit {
  readonly service = inject(AnnonceMiseAJourService);

  readonly etape = this.service.etape;
  readonly annonce = this.service.annonce;
  readonly imminente = this.service.imminente;
  readonly minutes = this.service.minutesAvantDebut;
  readonly nouvelleVersion = this.service.nouvelleVersion;

  /** Date et heure du début, en clair (« jeudi 10 décembre à 12 h 30 »). */
  readonly quand = computed(() => {
    const a = this.annonce();
    if (!a) return '';
    const d = new Date(a.debut);
    const jour = d.toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' });
    const h = String(d.getHours()).padStart(2, '0');
    const m = String(d.getMinutes()).padStart(2, '0');
    return `${jour} à ${h} h ${m}`;
  });

  ngOnInit(): void {
    this.service.demarrer();
  }

  recharger(): void {
    this.service.recharger();
  }
}
