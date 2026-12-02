/**
 * #829 — Suppression qui effacerait du suivi saisi.
 *
 * Le serveur refuse (409 `porte_du_suivi`) la suppression d'un élément de
 * l'arborescence dont le contenu porte du suivi (réalisations d'actions,
 * mesures, scores d'indicateurs). Cette fenêtre liste ce suivi, élément par
 * élément. Deux modes :
 *
 * - **confirmation** (#919) : la suppression peut se faire ; la fenêtre montre
 *   le suivi qui sera effacé et n'active son bouton qu'une fois la case
 *   « Je comprends… » cochée. Ouverte par `suiviEmporteInterceptor`, elle se
 *   ferme sur `true` (confirmé) ou `false` ;
 * - **refus** : la suppression ne se confirme pas (remplacement de toute
 *   l'arborescence par import) ; la fenêtre dit pourquoi.
 */
import { ChangeDetectionStrategy, Component, Inject, Optional } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';
import { Observable, map } from 'rxjs';
import { CheckboxComponent } from '../../checkbox/checkbox.component';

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
  /** #919 — la suppression se confirme : la fenêtre demande l'accord au lieu
   *  d'annoncer un refus. */
  confirmation?: boolean;
}

const ICONES: Record<ElementPortantDuSuivi['type'], string> = {
  action: 'fi-rr-list-check',
  metrique: 'fi-rr-chart-histogram',
  indicateur: 'fi-rr-stats',
};

@Component({
  selector: 'app-suppression-refusee-dialog',
  standalone: true,
  imports: [MatButtonModule, MatDialogModule, TranslateModule, CheckboxComponent],
  template: `
    <h2 mat-dialog-title>
      <i class="fi title-icon" [class]="data.confirmation ? 'fi-rr-exclamation' : 'fi-rr-lock'"></i>
      {{ (data.confirmation ? 'modals.suppressionRefusee.titreConfirmation' : 'modals.suppressionRefusee.title') | translate }}
    </h2>
    <mat-dialog-content>
      <p class="message" data-testid="suppression-refusee-detail">{{ data.detail }}</p>
      <p class="liste-titre">
        {{ (data.confirmation ? 'modals.suppressionRefusee.seraEfface'
            : data.brouillon ? 'modals.suppressionRefusee.portentDuSuivi'
            : 'modals.suppressionRefusee.aEffacer') | translate }}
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
      @if (data.confirmation) {
        <app-checkbox class="compris" data-testid="suppression-compris"
                      [(checked)]="compris"
                      [label]="'modals.suppressionRefusee.compris' | translate"></app-checkbox>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      @if (data.confirmation) {
        <button mat-stroked-button data-testid="suppression-annuler" (click)="fermer(false)">
          {{ 'common.actions.cancel' | translate }}
        </button>
        <button mat-flat-button class="confirmer-suppression" data-testid="suppression-confirmer"
                [disabled]="!compris" (click)="fermer(true)">
          {{ 'modals.suppressionRefusee.confirmer' | translate }}
        </button>
      } @else {
        <button mat-flat-button color="primary" mat-dialog-close>
          {{ 'common.actions.close' | translate }}
        </button>
      }
    </mat-dialog-actions>
  `,
  styleUrl: './suppression-refusee-dialog.component.scss',
  changeDetection: ChangeDetectionStrategy.Eager,
})
export class SuppressionRefuseeDialogComponent {
  /** #919 — case « Je comprends que ce suivi sera définitivement effacé ». */
  compris = false;

  constructor(
    @Inject(MAT_DIALOG_DATA) public data: SuppressionRefuseeData,
    @Optional() private readonly dialogRef: MatDialogRef<SuppressionRefuseeDialogComponent, boolean> | null,
  ) {}

  fermer(confirme: boolean): void {
    this.dialogRef?.close(confirme);
  }

  icone(el: ElementPortantDuSuivi): string {
    return ICONES[el.type] ?? 'fi-rr-info';
  }
}

type ErreurHttp = { status?: number; error?: Record<string, unknown> } | null;

function refusPorteDuSuivi(err: unknown): Record<string, unknown> | null {
  const corps = err as ErreurHttp;
  const e = corps?.error;
  return corps?.status === 409 && e && e['code'] === 'porte_du_suivi' ? e : null;
}

function donnees(e: Record<string, unknown>, confirmation: boolean): SuppressionRefuseeData {
  return {
    detail: String(e['detail'] ?? ''),
    elements: Array.isArray(e['elements']) ? e['elements'] as ElementPortantDuSuivi[] : [],
    // #901 — le serveur dit le statut du plan (`statut_plan`).
    brouillon: e['statut_plan'] === 'draft',
    confirmation,
  };
}

const TAILLE = { width: '1300px', maxWidth: '95vw', maxHeight: '90vh' };

/**
 * Ouvre la fenêtre si l'erreur HTTP est un refus « porte du suivi » (#829) ;
 * rend `false` sinon, pour que l'appelant garde son message habituel.
 */
export function ouvrirSiSuppressionRefusee(dialog: MatDialog, err: unknown): boolean {
  const e = refusPorteDuSuivi(err);
  if (!e) return false;
  dialog.open(SuppressionRefuseeDialogComponent, { data: donnees(e, false), ...TAILLE });
  return true;
}

/**
 * #919 — Nom du paramètre d'URL qui confirme la suppression, quand le refus
 * « porte du suivi » se confirme ; `null` sinon.
 */
export function parametreDeConfirmation(err: unknown): string | null {
  const parametre = refusPorteDuSuivi(err)?.['confirmation'];
  return typeof parametre === 'string' && parametre ? parametre : null;
}

/**
 * #919 — Demande de confirmer une suppression qui effacera du suivi : la
 * fenêtre liste ce suivi et rend `true` si l'utilisateur confirme.
 */
export function confirmerSuppressionAvecSuivi(dialog: MatDialog, err: unknown): Observable<boolean> {
  const e = refusPorteDuSuivi(err) ?? {};
  return dialog
    .open<SuppressionRefuseeDialogComponent, SuppressionRefuseeData, boolean>(
      SuppressionRefuseeDialogComponent,
      { data: donnees(e, true), ...TAILLE, disableClose: true })
    .afterClosed()
    .pipe(map(confirme => confirme === true));
}
