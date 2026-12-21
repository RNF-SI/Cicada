/**
 * #961 — Archiver un site : il a cessé d'exister (classement échu, convention
 * terminée), ses plans de gestion restent consultables.
 *
 * Demande la date de fin (obligatoire, pas dans le futur) et un motif
 * facultatif. Se ferme sur la saisie (`SiteArchiveDialogResult`) ou
 * `undefined` (annulé) : c'est l'appelant qui enregistre.
 */
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { TranslateModule } from '@ngx-translate/core';
import { FormFieldComponent } from '../../form-field/form-field.component';

export interface SiteArchiveDialogData {
  siteName: string;
  /** Nombre de plans de gestion du site : ils restent consultables. */
  plansCount: number;
}

export interface SiteArchiveDialogResult {
  /** AAAA-MM-JJ */
  date_fin: string;
  motif: string;
}

/** Date du jour au format des champs `type="date"` (heure locale). */
export function aujourdhuiIso(maintenant = new Date()): string {
  const mois = String(maintenant.getMonth() + 1).padStart(2, '0');
  const jour = String(maintenant.getDate()).padStart(2, '0');
  return `${maintenant.getFullYear()}-${mois}-${jour}`;
}

@Component({
  selector: 'app-site-archive-dialog',
  standalone: true,
  imports: [FormsModule, MatButtonModule, MatDialogModule, TranslateModule, FormFieldComponent],
  templateUrl: './site-archive-dialog.component.html',
  styleUrl: './site-archive-dialog.component.scss',
})
export class SiteArchiveDialogComponent {
  readonly data = inject<SiteArchiveDialogData>(MAT_DIALOG_DATA);
  private readonly dialogRef =
    inject<MatDialogRef<SiteArchiveDialogComponent, SiteArchiveDialogResult>>(MatDialogRef);

  readonly aujourdhui = aujourdhuiIso();
  readonly dateFin = signal(this.aujourdhui);
  readonly motif = signal('');

  /** Clé du message d'erreur de la date, ou `null` si elle est valable. */
  readonly erreurDate = computed<string | null>(() => {
    const date = this.dateFin();
    if (!date) return 'sites.archive.dialog.dateRequired';
    if (date > this.aujourdhui) return 'sites.archive.dialog.dateFuture';
    return null;
  });

  valider(): void {
    if (this.erreurDate()) return;
    this.dialogRef.close({ date_fin: this.dateFin(), motif: this.motif().trim() });
  }

  annuler(): void {
    this.dialogRef.close(undefined);
  }
}
