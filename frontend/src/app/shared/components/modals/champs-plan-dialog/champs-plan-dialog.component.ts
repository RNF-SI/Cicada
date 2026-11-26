import { ChangeDetectionStrategy, Component, ViewChild, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule } from '@ngx-translate/core';

import { ChampAdditionnel, ErreursChamps, ValeursChamps } from '../../../../core/models/champ-additionnel.model';
import { ChampsAdditionnelsService } from '../../../../core/services/champs-additionnels.service';
import { ChampsAdditionnelsFormComponent } from '../../champs-additionnels-form/champs-additionnels-form.component';

export interface ChampsPlanDialogData {
  planId: number;
  /** Champs que ce plan permet de renseigner maintenant. */
  definitions: ChampAdditionnel[];
  valeurs: ValeursChamps | undefined;
}

/**
 * #126 — Renseigner les champs additionnels d'un plan validé.
 *
 * Un plan validé est verrouillé, mais certains champs ne se connaissent
 * qu'après sa validation (l'identifiant qu'un outil tiers attribue au
 * document). L'instance déclare lesquels ; cette fenêtre ne montre qu'eux.
 */
@Component({
  selector: 'app-champs-plan-dialog',
  standalone: true,
  imports: [MatDialogModule, MatButtonModule, MatProgressSpinnerModule, TranslateModule, ChampsAdditionnelsFormComponent],
  templateUrl: './champs-plan-dialog.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
})
export class ChampsPlanDialogComponent {
  private readonly dialogRef = inject<MatDialogRef<ChampsPlanDialogComponent, boolean>>(MatDialogRef);
  private readonly service = inject(ChampsAdditionnelsService);
  readonly data = inject<ChampsPlanDialogData>(MAT_DIALOG_DATA);

  @ViewChild(ChampsAdditionnelsFormComponent) private formulaire?: ChampsAdditionnelsFormComponent;

  readonly envoiEnCours = signal(false);
  readonly erreurs = signal<ErreursChamps | null>(null);
  readonly erreurGenerale = signal(false);

  enregistrer(): void {
    if (this.envoiEnCours() || !this.formulaire?.valide()) {
      return;
    }
    this.envoiEnCours.set(true);
    this.erreurs.set(null);
    this.erreurGenerale.set(false);
    this.service.enregistrerSurPlan(this.data.planId, this.formulaire.valeursSaisies()).subscribe({
      next: () => {
        this.envoiEnCours.set(false);
        this.dialogRef.close(true);
      },
      error: (err: HttpErrorResponse) => {
        this.envoiEnCours.set(false);
        const parChamp = err.error?.champs_additionnels;
        if (parChamp && typeof parChamp === 'object') {
          this.erreurs.set(parChamp as ErreursChamps);
        } else {
          this.erreurGenerale.set(true);
        }
      },
    });
  }

  annuler(): void {
    this.dialogRef.close();
  }
}
