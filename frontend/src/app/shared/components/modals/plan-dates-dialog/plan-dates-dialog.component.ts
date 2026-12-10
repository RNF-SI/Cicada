/**
 * #954 — Changer les dates d'un plan qui a déjà des actions.
 *
 * Ouverte par le formulaire du plan quand les dates changent et que cela a
 * un effet sur les actions (aperçu du serveur, `apercu-dates`) :
 *
 * - la première année change et des actions ont de la programmation saisie :
 *   choix « Décaler la programmation » / « Ne pas décaler » (rien de coché
 *   d'avance) ;
 * - pour le choix fait, la programmation qui sera effacée (années hors des
 *   nouvelles dates) et le suivi qui sera effacé ;
 * - suivi effacé : double validation — case « Je comprends… », puis
 *   « Êtes-vous sûr ? » (retour de Sophie, #954).
 *
 * Se ferme sur le choix (`ChoixDatesPlan`) ou `undefined` (annulé).
 */
import { Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatRadioModule } from '@angular/material/radio';
import { TranslateModule } from '@ngx-translate/core';
import { Observable } from 'rxjs';
import { CheckboxComponent } from '../../checkbox/checkbox.component';
import {
  ApercuDatesPlan, ChoixDatesPlan, EffetDatesPlan, ElementSuiviEfface, ModeDatesPlan,
} from '../../../../core/models/dates-plan.model';

export interface PlanDatesDialogData {
  avant: { debut: number; fin: number };
  apres: { debut: number; fin: number };
  apercu: ApercuDatesPlan;
}

const ICONES: Record<ElementSuiviEfface['type'], string> = {
  action: 'fi-rr-list-check',
  planification: 'fi-rr-calendar',
  metrique: 'fi-rr-chart-histogram',
  indicateur: 'fi-rr-stats',
};

@Component({
  selector: 'app-plan-dates-dialog',
  standalone: true,
  imports: [MatButtonModule, MatDialogModule, MatRadioModule, TranslateModule, CheckboxComponent],
  templateUrl: './plan-dates-dialog.component.html',
  styleUrl: './plan-dates-dialog.component.scss',
})
export class PlanDatesDialogComponent {
  readonly data = inject<PlanDatesDialogData>(MAT_DIALOG_DATA);
  private readonly dialogRef = inject<MatDialogRef<PlanDatesDialogComponent, ChoixDatesPlan>>(MatDialogRef);

  readonly mode = signal<ModeDatesPlan | null>(null);
  readonly compris = signal(false);
  readonly etape = signal<'choix' | 'confirmation'>('choix');

  readonly effet = computed<EffetDatesPlan | null>(() => {
    const mode = this.mode();
    return mode ? this.data.apercu.modes[mode] ?? null : null;
  });

  /** Décalage proposé (première année) : celui du choix « décaler ». */
  readonly decalage = this.data.apercu.modes.decaler?.decalage ?? 0;

  readonly peutValider = computed(() => {
    const effet = this.effet();
    if (!effet || effet.suivi_masque) return false;
    return !effet.porte_du_suivi || this.compris();
  });

  constructor() {
    // Sans choix à faire, l'effet affiché est celui du seul choix possible.
    if (!this.data.apercu.choix_requis) this.mode.set('conserver');
  }

  choisir(mode: ModeDatesPlan): void {
    this.mode.set(mode);
    this.compris.set(false);  // la liste change : la case se recoche en connaissance de cause
  }

  valider(): void {
    const effet = this.effet();
    if (!this.peutValider() || !effet) return;
    if (effet.porte_du_suivi && this.etape() === 'choix') {
      this.etape.set('confirmation');
      return;
    }
    this.dialogRef.close({ mode: this.mode()!, effacerSuivi: effet.porte_du_suivi });
  }

  retour(): void {
    this.etape.set('choix');
  }

  annuler(): void {
    this.dialogRef.close(undefined);
  }

  icone(el: ElementSuiviEfface): string {
    return ICONES[el.type] ?? 'fi-rr-info';
  }
}

/** Ouvre la fenêtre ; rend le choix, ou `undefined` si l'utilisateur annule. */
export function choisirEffetDatesPlan(
  dialog: MatDialog, data: PlanDatesDialogData,
): Observable<ChoixDatesPlan | undefined> {
  return dialog.open<PlanDatesDialogComponent, PlanDatesDialogData, ChoixDatesPlan>(
    PlanDatesDialogComponent,
    { data, width: '1300px', maxWidth: '95vw', maxHeight: '90vh', disableClose: true },
  ).afterClosed();
}
