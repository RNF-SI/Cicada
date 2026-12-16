import { ChangeDetectionStrategy, Component, computed, inject, OnInit, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { RouterLink } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatSnackBar } from '@angular/material/snack-bar';
import { HeaderComponent } from '../../shared/components/header/header.component';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

import {
  ReferentielActionsService, ReferentielDonnees,
} from '../../core/services/referentiel-actions.service';
import { downloadBlob } from '../../shared/utils/chart-image-export';

interface GroupeReferentielsModule {
  code: string;
  name: string;
  referentiels: ReferentielDonnees[];
}

/**
 * #778 — « Référentiels de données » (bouton de l'accueil) : la version en
 * service sur l'instance de Gestref, PressRef, TaxRef, HabRef et des
 * référentiels exposés par les modules Docker installés, avec téléchargement CSV.
 */
@Component({
  selector: 'app-referentiels-donnees',
  standalone: true,
  imports: [HeaderComponent, DecimalPipe, RouterLink, MatButtonModule, TranslateModule],
  templateUrl: './referentiels-donnees.component.html',
  styleUrl: './referentiels-donnees.component.scss',
  changeDetection: ChangeDetectionStrategy.Eager,
})
export class ReferentielsDonneesComponent implements OnInit {
  private readonly service = inject(ReferentielActionsService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);

  readonly referentiels = signal<ReferentielDonnees[]>([]);
  readonly chargement = signal(true);
  readonly erreur = signal(false);
  readonly telechargement = signal<string | null>(null);

  readonly referentielsNoyau = computed(() =>
    this.referentiels().filter(r => !r.module),
  );

  readonly groupesModules = computed<GroupeReferentielsModule[]>(() => {
    const groupes: GroupeReferentielsModule[] = [];
    const parCode = new Map<string, GroupeReferentielsModule>();
    for (const r of this.referentiels()) {
      if (!r.module) continue;
      let groupe = parCode.get(r.module.code);
      if (!groupe) {
        groupe = { code: r.module.code, name: r.module.name, referentiels: [] };
        parCode.set(r.module.code, groupe);
        groupes.push(groupe);
      }
      groupe.referentiels.push(r);
    }
    return groupes;
  });

  ngOnInit(): void {
    this.service.donnees().subscribe({
      next: r => {
        this.referentiels.set(r.referentiels);
        this.chargement.set(false);
      },
      error: () => {
        this.erreur.set(true);
        this.chargement.set(false);
      },
    });
  }

  cle(r: ReferentielDonnees): string {
    return r.module ? `${r.module.code}:${r.code}` : r.code;
  }

  telecharger(r: ReferentielDonnees): void {
    const k = this.cle(r);
    this.telechargement.set(k);
    const req$ = r.module
      ? this.service.telechargerCsv(r.code, r.module.code)
      : this.service.telechargerCsv(r.code);
    req$.subscribe({
      next: blob => {
        downloadBlob(`${r.version.code.toLowerCase()}.csv`, blob);
        this.telechargement.set(null);
      },
      error: () => {
        this.telechargement.set(null);
        this.snackBar.open(this.translate.instant('referentielsDonnees.erreurTelechargement'),
          this.translate.instant('common.actions.close'), { duration: 4000 });
      },
    });
  }
}
