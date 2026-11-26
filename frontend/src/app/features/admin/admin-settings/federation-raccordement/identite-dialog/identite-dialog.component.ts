import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule } from '@ngx-translate/core';

import {
  CleErreurRaccordement,
  ConfigurationRaccordement,
  EtatRaccordement,
  FederationRaccordementService,
  SaisieIdentite,
  cleErreurRaccordement,
} from '../../../../../core/services/federation-raccordement.service';
import { FormFieldComponent } from '../../../../../shared/components/form-field/form-field.component';

export interface IdentiteDialogData {
  configuration: ConfigurationRaccordement;
  /** Adresse proposée quand l'instance n'en a pas : celle du navigateur. */
  url_proposee: string;
}

/** Même règle que le serveur, l'installeur et le hub. */
export const IDENTIFIANT_INSTANCE = /^[a-z0-9][a-z0-9-]{0,49}$/;

type ChampIdentite = 'instance_id' | 'instance_libelle' | 'url_publique';

/**
 * Identité de l'instance : identifiant, nom de la structure, adresse publique.
 *
 * Une instance installée sans l'exploration fédérée n'en a pas, et ne pouvait
 * la poser qu'en éditant un fichier sur le serveur. Elle se saisit ici.
 *
 * Un champ fixé par la configuration du serveur est affiché mais non
 * modifiable (et non envoyé) ; l'identifiant ne l'est plus une fois engagé
 * dans une demande d'adhésion.
 */
@Component({
  selector: 'app-identite-dialog',
  standalone: true,
  imports: [
    ReactiveFormsModule,
    MatDialogModule,
    MatButtonModule,
    MatProgressSpinnerModule,
    TranslateModule,
    FormFieldComponent,
  ],
  templateUrl: './identite-dialog.component.html',
  styleUrl: '../raccordement-dialog.scss',
  changeDetection: ChangeDetectionStrategy.Eager,
})
export class IdentiteDialogComponent {
  private readonly dialogRef = inject<MatDialogRef<IdentiteDialogComponent, EtatRaccordement>>(MatDialogRef);
  private readonly service = inject(FederationRaccordementService);
  readonly data = inject<IdentiteDialogData>(MAT_DIALOG_DATA);

  private readonly c = this.data.configuration;

  /** Champs que le serveur fixe par son `.env`. */
  readonly fige: Record<ChampIdentite, boolean> = {
    instance_id: this.c.origines.instance_id === 'environnement',
    instance_libelle: this.c.origines.instance_libelle === 'environnement',
    url_publique: this.c.origines.url_publique === 'environnement',
  };
  /** L'identifiant est engagé dans une adhésion : il ne se change plus. */
  readonly identifiantVerrouille = this.c.identifiant_verrouille && !this.fige.instance_id;

  readonly form = inject(FormBuilder).nonNullable.group({
    instance_id: [
      { value: this.c.instance_id === 'local' ? '' : this.c.instance_id, disabled: this.fige.instance_id || this.identifiantVerrouille },
      [Validators.required, Validators.pattern(IDENTIFIANT_INSTANCE), IdentiteDialogComponent.pasLocal],
    ],
    instance_libelle: [
      { value: this.c.instance_libelle, disabled: this.fige.instance_libelle },
      [Validators.required, Validators.maxLength(200)],
    ],
    url_publique: [
      { value: this.c.url_publique || this.data.url_proposee, disabled: this.fige.url_publique },
      [Validators.pattern(/^https?:\/\/\S+$/), Validators.maxLength(500)],
    ],
  });

  readonly envoiEnCours = signal(false);
  readonly erreur = signal<CleErreurRaccordement | null>(null);

  private static pasLocal(controle: { value: string }): { local: true } | null {
    return controle.value === 'local' ? { local: true } : null;
  }

  /** Clé i18n de l'erreur d'un champ, affichée une fois le champ touché. */
  erreurChamp(champ: ChampIdentite): string | null {
    const controle = this.form.controls[champ];
    if (!controle.touched || controle.valid || controle.disabled) {
      return null;
    }
    if (controle.hasError('required')) {
      return 'admin.settings.federation.etat.formulaire.requis';
    }
    return `admin.settings.federation.etat.identite.erreurs.${champ}`;
  }

  enregistrer(): void {
    if (this.envoiEnCours()) {
      return;
    }
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    // `value` et non `getRawValue()` : un champ désactivé (fixé par le serveur
    // ou verrouillé) n'est pas envoyé, le serveur le refuserait.
    const valeur = this.form.value;
    const saisie: SaisieIdentite = {};
    if (valeur.instance_id !== undefined) {
      saisie.instance_id = valeur.instance_id.trim();
    }
    if (valeur.instance_libelle !== undefined) {
      saisie.instance_libelle = valeur.instance_libelle.trim();
    }
    if (valeur.url_publique !== undefined) {
      saisie.url_publique = valeur.url_publique.trim();
    }
    this.envoiEnCours.set(true);
    this.erreur.set(null);
    this.service.definirIdentite(saisie).subscribe({
      next: etat => {
        this.envoiEnCours.set(false);
        this.dialogRef.close(etat);
      },
      error: err => {
        this.envoiEnCours.set(false);
        this.erreur.set(cleErreurRaccordement(err));
      },
    });
  }

  annuler(): void {
    this.dialogRef.close();
  }
}
