/**
 * #829 — Suppression refusée parce qu'elle effacerait du suivi saisi.
 *
 * Le serveur refuse (409 `porte_du_suivi`) la suppression d'un élément de
 * l'arborescence dont le contenu porte du suivi (réalisations d'actions,
 * mesures, scores d'indicateurs). Cette fenêtre dit pourquoi et liste, pour
 * chaque élément, le suivi à effacer d'abord et l'écran où le faire.
 */
import { ChangeDetectionStrategy, Component, Inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';

export interface ElementPortantDuSuivi {
  type: 'action' | 'metrique' | 'indicateur';
  libelle: string;
  /** Ce qui est saisi (« suivi saisi en 2024, 2025 », « 2 mesures »…). */
  suivi: string;
  /** Écran et bouton où l'effacer. */
  ou: string;
}

export interface SuppressionRefuseeData {
  detail: string;
  elements: ElementPortantDuSuivi[];
  /** #901 — plan en brouillon : le suivi ne s'y efface pas, la fenêtre ne dit
   *  pas « à effacer d'abord » et n'indique pas d'écran où le faire. */
  brouillon?: boolean;
}

const ICONES: Record<ElementPortantDuSuivi['type'], string> = {
  action: 'fi-rr-list-check',
  metrique: 'fi-rr-chart-histogram',
  indicateur: 'fi-rr-stats',
};

@Component({
  selector: 'app-suppression-refusee-dialog',
  standalone: true,
  imports: [MatButtonModule, MatDialogModule, TranslateModule],
  template: `
    <h2 mat-dialog-title>
      <i class="fi fi-rr-lock title-icon"></i>
      {{ 'modals.suppressionRefusee.title' | translate }}
    </h2>
    <mat-dialog-content>
      <p class="message" data-testid="suppression-refusee-detail">{{ data.detail }}</p>
      <p class="liste-titre">
        {{ (data.brouillon ? 'modals.suppressionRefusee.portentDuSuivi' : 'modals.suppressionRefusee.aEffacer') | translate }}
      </p>
      <ul class="elements" data-testid="suppression-refusee-elements">
        @for (el of data.elements; track $index) {
          <li class="element">
            <i class="fi" [class]="icone(el)"></i>
            <div class="element-texte">
              <span class="element-libelle">{{ el.libelle }}</span>
              <span class="element-suivi">{{ el.suivi }}</span>
              @if (el.ou) {
                <span class="element-ou">{{ 'modals.suppressionRefusee.ou' | translate }} {{ el.ou }}</span>
              }
            </div>
          </li>
        }
      </ul>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-flat-button color="primary" mat-dialog-close>
        {{ 'common.actions.close' | translate }}
      </button>
    </mat-dialog-actions>
  `,
  styleUrl: './suppression-refusee-dialog.component.scss',
  changeDetection: ChangeDetectionStrategy.Eager,
})
export class SuppressionRefuseeDialogComponent {
  constructor(@Inject(MAT_DIALOG_DATA) public data: SuppressionRefuseeData) {}

  icone(el: ElementPortantDuSuivi): string {
    return ICONES[el.type] ?? 'fi-rr-info';
  }
}

/**
 * Ouvre la fenêtre si l'erreur HTTP est un refus « porte du suivi » (#829) ;
 * rend `false` sinon, pour que l'appelant garde son message habituel.
 */
export function ouvrirSiSuppressionRefusee(dialog: MatDialog, err: unknown): boolean {
  const corps = (err as { status?: number; error?: Record<string, unknown> } | null);
  const e = corps?.error;
  if (corps?.status !== 409 || !e || e['code'] !== 'porte_du_suivi') return false;
  dialog.open(SuppressionRefuseeDialogComponent, {
    data: {
      detail: String(e['detail'] ?? ''),
      elements: Array.isArray(e['elements']) ? e['elements'] as ElementPortantDuSuivi[] : [],
      // #901 — le serveur dit le statut du plan (`statut_plan`).
      brouillon: e['statut_plan'] === 'draft',
    } satisfies SuppressionRefuseeData,
    width: '1300px', maxWidth: '95vw', maxHeight: '90vh',
  });
  return true;
}
