/**
 * Composant de dialogue de confirmation réutilisable.
 *
 * Supporte une liste d'impact pour les suppressions en cascade (revue design Amandine) :
 * passer `impactList` pour afficher explicitement les entités qui seront supprimées.
 */
import { Component, Inject, ChangeDetectionStrategy } from '@angular/core';

import { MatButtonModule } from '@angular/material/button';
import { MatDialogModule, MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';
import { CheckboxComponent } from '../checkbox/checkbox.component';

export interface CascadeImpactGroup {
  /** Nom du type d'entité au pluriel (ex: "Pressions", "Objectifs à long terme") */
  label: string;
  /** Nombre d'entités impactées de ce type */
  count: number;
  /** Icône Flaticon (ex: "fi-rr-mountains") */
  icon?: string;
}

export interface ConfirmDialogData {
  title: string;
  message: string;
  /** Liste structurée des entités qui seront supprimées en cascade */
  impactList?: CascadeImpactGroup[];
  /** Texte d'avertissement complémentaire (ex: "Cette action est irréversible") */
  warningText?: string;
  confirmText?: string;
  cancelText?: string;
  confirmColor?: 'primary' | 'accent' | 'warn';
  /** Variante destructive : icône d'alerte + couleur rouge */
  destructive?: boolean;
  /**
   * Case à cocher obligatoire avant de confirmer (« J'ai compris que… ») :
   * pour un geste qui fait perdre le travail d'autres personnes.
   */
  acknowledgeText?: string;
  /**
   * Case à cocher optionnelle (ne bloque pas la confirmation, ex. « Supprimer
   * également la base de données du module »). Lorsqu'elle est renseignée,
   * le dialogue se ferme avec `{ confirmed: true, optionChecked: boolean }`.
   */
  optionCheckboxLabel?: string;
  optionCheckboxMention?: string;
  optionCheckboxDefault?: boolean;
  optionCheckboxWarning?: string;
}

export interface ConfirmDialogOptionResult {
  confirmed: true;
  optionChecked: boolean;
}

@Component({
  selector: 'app-confirm-dialog',
  standalone: true,
  imports: [
    MatButtonModule,
    MatDialogModule,
    TranslateModule,
    CheckboxComponent
],
  template: `
    <h2 mat-dialog-title>
      @if (data.destructive) {
        <i class="fi fi-rr-exclamation title-icon"></i>
      }
      {{ data.title }}
    </h2>
    <mat-dialog-content>
      <p class="message">{{ data.message }}</p>

      @if (data.impactList && data.impactList.length > 0) {
        <div class="impact-block">
          <p class="impact-title">{{ 'common.cascadeDelete.impactTitle' | translate }}</p>
          <ul class="impact-list">
            @for (group of data.impactList; track group.label) {
              <li class="impact-item">
                @if (group.icon) {
                  <i class="fi" [class]="group.icon"></i>
                }
                <span class="impact-count">{{ group.count }}</span>
                <span class="impact-label">{{ group.label }}</span>
              </li>
            }
          </ul>
        </div>
      }

      @if (data.warningText) {
        <p class="warning-text">
          <i class="fi fi-rr-triangle-warning"></i>
          {{ data.warningText }}
        </p>
      }

      @if (data.optionCheckboxLabel) {
        <div class="option-checkbox-block">
          <app-checkbox
            [checked]="optionChecked"
            (checkedChange)="optionChecked = $event"
            [label]="data.optionCheckboxLabel"
            [mention]="data.optionCheckboxMention || ''"
            data-testid="confirm-option-checkbox">
          </app-checkbox>
          @if (optionChecked && data.optionCheckboxWarning) {
            <p class="warning-text option-warning-text" data-testid="confirm-option-warning">
              <i class="fi fi-rr-exclamation"></i>
              {{ data.optionCheckboxWarning }}
            </p>
          }
        </div>
      }

      @if (data.acknowledgeText) {
        <app-checkbox [checked]="compris" (checkedChange)="compris = $event"
                      [label]="data.acknowledgeText" data-testid="confirm-acknowledge"></app-checkbox>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-stroked-button (click)="onCancel()">
        {{ data.cancelText || ('common.actions.cancel' | translate) }}
      </button>
      <button mat-flat-button
              [color]="data.confirmColor || (data.destructive ? 'warn' : 'primary')"
              [disabled]="!!data.acknowledgeText && !compris"
              (click)="onConfirm()">
        {{ data.confirmText || ('common.actions.confirm' | translate) }}
      </button>
    </mat-dialog-actions>
  `,
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './confirm-dialog.component.scss'
})
export class ConfirmDialogComponent {
  /** Case « J'ai compris » cochée (`acknowledgeText`). */
  compris = false;
  /** Case optionnelle cochée (`optionCheckboxLabel`). */
  optionChecked = false;

  constructor(
    public dialogRef: MatDialogRef<ConfirmDialogComponent>,
    @Inject(MAT_DIALOG_DATA) public data: ConfirmDialogData
  ) {
    this.optionChecked = !!data.optionCheckboxDefault;
  }

  onCancel(): void {
    this.dialogRef.close(false);
  }

  onConfirm(): void {
    if (this.data.optionCheckboxLabel) {
      this.dialogRef.close({
        confirmed: true,
        optionChecked: this.optionChecked,
      } satisfies ConfirmDialogOptionResult);
      return;
    }
    this.dialogRef.close(true);
  }
}
