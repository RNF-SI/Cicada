import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';

import { ApercuEnjeu, ArboApercuComponent } from '../../arbo-apercu/arbo-apercu.component';
import { CheckboxComponent } from '../../checkbox/checkbox.component';

export interface PressionEnjeuxDialogData {
  pressionLibelle: string;
  facteurLibelle: string;
  /** Enjeux sous lesquels le facteur d'influence apparaît. */
  enjeux: { id_enjeu: number; libelle: string }[];
  /** Ceux sous lesquels la pression apparaît aujourd'hui. */
  presents: number[];
  /** Le facteur sous chacun de ses enjeux, aujourd'hui. */
  actuel: ApercuEnjeu[];
  /** L'arborescence proposée pour les enjeux cochés. */
  apercu: (enjeuIds: number[]) => ApercuEnjeu[];
  /**
   * Vrai quand la pression est aussi liée à un autre facteur d'influence
   * (#932) : elle peut quitter tous les enjeux de celui-ci sans disparaître.
   */
  peutToutDecocher?: boolean;
}

export interface PressionEnjeuxDialogResult {
  enjeuIds: number[];
}

/**
 * #953 — Enjeux sous lesquels une pression apparaît, parmi ceux de son facteur
 * d'influence. C'est la même pression sous chaque enjeu coché.
 */
@Component({
  selector: 'app-pression-enjeux-dialog',
  standalone: true,
  imports: [MatDialogModule, MatButtonModule, TranslateModule, ArboApercuComponent, CheckboxComponent],
  templateUrl: './pression-enjeux-dialog.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrls: ['../delete-operation-dialog/delete-operation-dialog.component.scss', './apercus.scss'],
})
export class PressionEnjeuxDialogComponent {
  private readonly dialogRef = inject(MatDialogRef<PressionEnjeuxDialogComponent>);
  readonly data: PressionEnjeuxDialogData = inject(MAT_DIALOG_DATA);

  readonly coches = signal<number[]>([...this.data.presents]);
  readonly propose = computed(() => this.data.apercu(this.coches()));
  readonly aucun = computed(() => !this.coches().length && !this.data.peutToutDecocher);
  readonly inchange = computed(() => {
    const avant = [...this.data.presents].sort();
    const apres = [...this.coches()].sort();
    return avant.length === apres.length && avant.every((id, i) => id === apres[i]);
  });

  estCoche(enjeuId: number): boolean {
    return this.coches().includes(enjeuId);
  }

  basculer(enjeuId: number, coche: boolean): void {
    this.coches.update((ids) => (coche
      ? [...ids.filter((id) => id !== enjeuId), enjeuId]
      : ids.filter((id) => id !== enjeuId)));
  }

  confirm(): void {
    if (this.aucun() || this.inchange()) return;
    // Dans l'ordre des enjeux du facteur, pas celui des clics.
    const enjeuIds = this.data.enjeux.map((e) => e.id_enjeu).filter((id) => this.estCoche(id));
    this.dialogRef.close({ enjeuIds } as PressionEnjeuxDialogResult);
  }

  cancel(): void {
    this.dialogRef.close();
  }
}
