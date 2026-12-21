import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';

import { ApercuEnjeu, ArboApercuComponent } from '../../arbo-apercu/arbo-apercu.component';

export interface FacteurPorteeDialogData {
  /** Intitulé actuel du facteur d'influence. */
  libelle: string;
  /** Enjeu (ou FCR) affiché : celui pour lequel le facteur peut être dupliqué. */
  enjeuLibelle: string;
  /** Nombre d'enjeux sous lesquels le facteur apparaît (≥ 2). */
  nbEnjeux: number;
  /** Le facteur sous chacun de ses enjeux, aujourd'hui. */
  actuel: ApercuEnjeu[];
  /** Proposé : le même facteur, modifié sous tous ses enjeux. */
  meme: ApercuEnjeu[];
  /** Proposé : un facteur à part sous l'enjeu affiché, les autres inchangés. */
  duplique: ApercuEnjeu[];
}

export interface FacteurPorteeDialogResult {
  action: 'meme' | 'dupliquer';
}

/**
 * #953 — À la modification d'un facteur d'influence lié à plusieurs enjeux :
 * garder le même facteur (modifié partout) ou le dupliquer pour l'enjeu
 * affiché. L'arborescence actuelle et celle du choix retenu sont côte à côte.
 */
@Component({
  selector: 'app-facteur-portee-dialog',
  standalone: true,
  imports: [MatDialogModule, MatButtonModule, TranslateModule, ArboApercuComponent],
  templateUrl: './facteur-portee-dialog.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrls: [
    // Même présentation que les autres choix à deux options (#457, #730).
    '../delete-operation-dialog/delete-operation-dialog.component.scss',
    '../pression-enjeux-dialog/apercus.scss',
  ],
})
export class FacteurPorteeDialogComponent {
  private readonly dialogRef = inject(MatDialogRef<FacteurPorteeDialogComponent>);
  readonly data: FacteurPorteeDialogData = inject(MAT_DIALOG_DATA);

  /** Par défaut : ce que faisait déjà la modification d'un facteur lié. */
  readonly mode = signal<'meme' | 'dupliquer'>('meme');
  readonly propose = computed(() => (this.mode() === 'meme' ? this.data.meme : this.data.duplique));

  confirm(): void {
    this.dialogRef.close({ action: this.mode() } as FacteurPorteeDialogResult);
  }

  cancel(): void {
    this.dialogRef.close();
  }
}
