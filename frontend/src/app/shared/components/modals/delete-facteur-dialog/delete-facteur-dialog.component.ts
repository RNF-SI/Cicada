import { Component, computed, inject, signal, ChangeDetectionStrategy } from '@angular/core';
import { MatDialogModule, MatDialogRef, MAT_DIALOG_DATA } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { TranslateModule } from '@ngx-translate/core';
import { ApercuEnjeu, ArboApercuComponent } from '../../arbo-apercu/arbo-apercu.component';

export interface DeleteFacteurDialogData {
  /** Libellé du facteur d'influence. */
  libelle: string;
  /** Libellé de l'enjeu (ou FCR) affiché, dont on peut retirer le facteur. */
  enjeuLibelle: string;
  /** Nombre d'enjeux sous lesquels le facteur est partagé (≥ 2). */
  nbEnjeux: number;
  /**
   * #932, #953 — Racine des libellés : le même choix sert à une pression
   * présente à plusieurs endroits (`enjeux.pression.deleteDialog`).
   * `enjeuLibelle` et `facteurLibelle` désignent alors l'endroit affiché,
   * `nbEnjeux` le nombre d'endroits où la pression apparaît.
   */
  cle?: string;
  /** Facteur d'influence affiché (pression seulement). */
  facteurLibelle?: string;
  /**
   * #953 — Rappel de l'arborescence : ce qu'elle est, et ce qu'elle devient
   * selon le choix (retrait de l'endroit affiché, ou suppression partout).
   */
  apercu?: { actuel: ApercuEnjeu[]; unlink: ApercuEnjeu[]; delete: ApercuEnjeu[] };
}

export interface DeleteFacteurDialogResult {
  action: 'delete' | 'unlink' | 'cancel';
}

/**
 * #730 — Choix à la suppression d'un facteur d'influence partagé entre
 * plusieurs enjeux (#552) :
 *   - « Retirer de cet enjeu » → unlink (le facteur et ses pressions restent
 *     sous les autres enjeux),
 *   - « Supprimer partout » → DELETE du facteur et de tout son sous-arbre.
 */
@Component({
  selector: 'app-delete-facteur-dialog',
  standalone: true,
  imports: [MatDialogModule, MatButtonModule, TranslateModule, ArboApercuComponent],
  templateUrl: './delete-facteur-dialog.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  // Même présentation que le choix de suppression d'une action (#457).
  styleUrls: [
    '../delete-operation-dialog/delete-operation-dialog.component.scss',
    '../pression-enjeux-dialog/apercus.scss',
  ],
})
export class DeleteFacteurDialogComponent {
  private readonly dialogRef = inject(MatDialogRef<DeleteFacteurDialogComponent>);
  readonly data: DeleteFacteurDialogData = inject(MAT_DIALOG_DATA);

  readonly cle = this.data.cle ?? 'enjeux.facteurInfluence.deleteDialog';

  /** Par défaut : l'option non destructive. */
  mode = signal<'delete' | 'unlink'>('unlink');

  /** L'arborescence que donnerait le choix en cours. */
  readonly propose = computed<ApercuEnjeu[]>(() => this.data.apercu?.[this.mode()] ?? []);

  setMode(mode: 'delete' | 'unlink'): void {
    this.mode.set(mode);
  }

  confirm(): void {
    this.dialogRef.close({ action: this.mode() } as DeleteFacteurDialogResult);
  }

  cancel(): void {
    this.dialogRef.close({ action: 'cancel' } as DeleteFacteurDialogResult);
  }
}
