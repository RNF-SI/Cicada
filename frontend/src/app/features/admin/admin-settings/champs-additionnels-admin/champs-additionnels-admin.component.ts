import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

import { ChampAdditionnel } from '../../../../core/models/champ-additionnel.model';
import { ChampsAdditionnelsService } from '../../../../core/services/champs-additionnels.service';
import { ConfirmDialogComponent, ConfirmDialogData } from '../../../../shared/components/confirm-dialog/confirm-dialog.component';
import { TagComponent } from '../../../../shared/components/tag/tag.component';
import { ChampDialogComponent, ChampDialogData } from './champ-dialog/champ-dialog.component';

/**
 * #126 — Administration des champs additionnels de l'instance.
 *
 * Le super administrateur y définit les champs que sa structure ajoute au
 * formulaire du plan. Un champ qui porte des valeurs ne se supprime pas : il
 * se désactive (ses valeurs sont gardées, et reviennent s'il est réactivé).
 */
@Component({
  selector: 'app-champs-additionnels-admin',
  standalone: true,
  imports: [
    MatButtonModule,
    MatDialogModule,
    MatProgressSpinnerModule,
    MatSnackBarModule,
    TranslateModule,
    TagComponent,
  ],
  templateUrl: './champs-additionnels-admin.component.html',
  styleUrl: './champs-additionnels-admin.component.scss',
  changeDetection: ChangeDetectionStrategy.Eager,
})
export class ChampsAdditionnelsAdminComponent implements OnInit {
  private readonly service = inject(ChampsAdditionnelsService);
  private readonly dialog = inject(MatDialog);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);

  readonly champs = signal<ChampAdditionnel[]>([]);
  readonly chargement = signal(true);
  readonly erreurChargement = signal(false);

  ngOnInit(): void {
    this.charger();
  }

  charger(): void {
    this.chargement.set(true);
    this.erreurChargement.set(false);
    this.service.tous().subscribe({
      next: champs => {
        this.champs.set(champs);
        this.chargement.set(false);
      },
      error: () => {
        this.chargement.set(false);
        this.erreurChargement.set(true);
      },
    });
  }

  /** Crée un champ (sans argument) ou modifie celui donné. */
  ouvrir(champ?: ChampAdditionnel): void {
    const data: ChampDialogData = {
      champ: champ ?? null,
      // Proposé à la suite des champs existants.
      ordreSuivant: this.champs().reduce((max, c) => Math.max(max, c.ordre), 0) + 1,
    };
    this.dialog
      .open<ChampDialogComponent, ChampDialogData, ChampAdditionnel>(ChampDialogComponent, {
        width: '1300px', maxWidth: '95vw', maxHeight: '90vh', data,
      })
      .afterClosed()
      .subscribe(enregistre => {
        if (enregistre) {
          this.notifier(champ ? 'modifie' : 'cree');
          this.charger();
        }
      });
  }

  basculer(champ: ChampAdditionnel): void {
    this.service.modifier(champ.id, { actif: !champ.actif }).subscribe({
      next: () => {
        this.notifier(champ.actif ? 'desactive' : 'active');
        this.charger();
      },
      error: () => this.notifier('erreur'),
    });
  }

  supprimer(champ: ChampAdditionnel): void {
    const data: ConfirmDialogData = {
      title: this.translate.instant('admin.settings.champsAdditionnels.suppression.titre'),
      message: this.translate.instant('admin.settings.champsAdditionnels.suppression.message', { libelle: champ.libelle }),
      confirmText: this.translate.instant('common.actions.delete'),
      cancelText: this.translate.instant('common.actions.cancel'),
    };
    this.dialog
      .open<ConfirmDialogComponent, ConfirmDialogData, boolean>(ConfirmDialogComponent, { data })
      .afterClosed()
      .subscribe(confirme => {
        if (!confirme) {
          return;
        }
        this.service.supprimer(champ.id).subscribe({
          next: () => {
            this.notifier('supprime');
            this.charger();
          },
          error: (err: HttpErrorResponse) => {
            // Des valeurs ont été saisies entre-temps : le serveur refuse.
            this.notifier(err.error?.erreur === 'porte_des_valeurs' ? 'porteDesValeurs' : 'erreur');
            this.charger();
          },
        });
      });
  }

  private notifier(cle: string): void {
    this.snackBar.open(
      this.translate.instant(`admin.settings.champsAdditionnels.messages.${cle}`),
      this.translate.instant('common.actions.close'),
      { duration: 4000 },
    );
  }
}
