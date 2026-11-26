import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { FormArray, FormBuilder, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule } from '@ngx-translate/core';

import {
  ChampAdditionnel,
  SaisieChampAdditionnel,
  TYPES_CHAMP,
  TypeChamp,
} from '../../../../../core/models/champ-additionnel.model';
import { ChampsAdditionnelsService } from '../../../../../core/services/champs-additionnels.service';
import { CheckboxComponent } from '../../../../../shared/components/checkbox/checkbox.component';
import { FormFieldComponent } from '../../../../../shared/components/form-field/form-field.component';

export interface ChampDialogData {
  /** Champ à modifier, ou `null` pour en créer un. */
  champ: ChampAdditionnel | null;
  ordreSuivant: number;
}

/** Même règle que le serveur. */
export const CODE_CHAMP = /^[a-z][a-z0-9_]{0,49}$/;

/** « Identifiant GED » → `identifiant_ged` : proposition de nom technique. */
export function codeDepuisLibelle(libelle: string): string {
  return libelle
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^[^a-z]+/, '')
    .replace(/_+$/, '')
    .slice(0, 50);
}

/**
 * #126 — Création ou modification d'un champ additionnel.
 *
 * Le nom technique et le type se choisissent à la création et ne changent
 * plus : les valeurs déjà enregistrées en dépendent. Le nom technique est
 * proposé à partir du libellé tant qu'on ne l'a pas retouché.
 */
@Component({
  selector: 'app-champ-dialog',
  standalone: true,
  imports: [
    ReactiveFormsModule,
    MatDialogModule,
    MatButtonModule,
    MatProgressSpinnerModule,
    TranslateModule,
    CheckboxComponent,
    FormFieldComponent,
  ],
  templateUrl: './champ-dialog.component.html',
  styleUrl: './champ-dialog.component.scss',
  changeDetection: ChangeDetectionStrategy.Eager,
})
export class ChampDialogComponent {
  private readonly dialogRef = inject<MatDialogRef<ChampDialogComponent, ChampAdditionnel>>(MatDialogRef);
  private readonly service = inject(ChampsAdditionnelsService);
  private readonly fb = inject(FormBuilder);
  readonly data = inject<ChampDialogData>(MAT_DIALOG_DATA);

  readonly champ = this.data.champ;
  readonly types = TYPES_CHAMP;

  readonly form = this.fb.nonNullable.group({
    libelle: [this.champ?.libelle ?? '', [Validators.required, Validators.maxLength(100)]],
    code: [
      { value: this.champ?.code ?? '', disabled: !!this.champ },
      [Validators.required, Validators.pattern(CODE_CHAMP)],
    ],
    type_champ: [{ value: (this.champ?.type_champ ?? 'texte') as TypeChamp, disabled: !!this.champ }],
    aide: [this.champ?.aide ?? '', [Validators.maxLength(500)]],
    ordre: [this.champ?.ordre ?? this.data.ordreSuivant, [Validators.required, Validators.min(0)]],
    obligatoire: [this.champ?.obligatoire ?? false],
    repris_nouvelle_version: [this.champ?.repris_nouvelle_version ?? true],
    modifiable_plan_valide: [this.champ?.modifiable_plan_valide ?? false],
    api_publique: [this.champ?.api_publique ?? false],
    choix: this.fb.array<FormGroup>((this.champ?.choix ?? []).map(c => this.ligneChoix(c.code, c.libelle))),
  });

  readonly envoiEnCours = signal(false);
  /** Erreurs du serveur, par champ du formulaire. */
  readonly erreursServeur = signal<Record<string, string>>({});
  /** Le nom technique suit le libellé tant qu'il n'a pas été retouché. */
  private codeRetouche = !!this.champ;

  get choix(): FormArray<FormGroup> {
    return this.form.controls.choix;
  }

  get estListe(): boolean {
    return this.form.controls.type_champ.value === 'liste';
  }

  private ligneChoix(code = '', libelle = ''): FormGroup {
    return this.fb.nonNullable.group({
      code: [code, [Validators.required, Validators.maxLength(100)]],
      libelle: [libelle, [Validators.required, Validators.maxLength(100)]],
    });
  }

  libelleSaisi(): void {
    if (!this.codeRetouche) {
      this.form.controls.code.setValue(codeDepuisLibelle(this.form.controls.libelle.value));
    }
  }

  codeSaisi(): void {
    this.codeRetouche = true;
  }

  ajouterChoix(): void {
    this.choix.push(this.ligneChoix());
  }

  retirerChoix(index: number): void {
    this.choix.removeAt(index);
  }

  /** Le libellé d'un choix propose son code, comme pour le champ. */
  libelleChoixSaisi(index: number): void {
    const ligne = this.choix.at(index);
    const code = ligne.get('code');
    if (code && !code.dirty) {
      code.setValue(codeDepuisLibelle(ligne.get('libelle')?.value ?? ''));
    }
  }

  erreur(champ: 'libelle' | 'code' | 'ordre' | 'aide'): string | null {
    const serveur = this.erreursServeur()[champ];
    if (serveur) {
      return serveur;
    }
    const controle = this.form.controls[champ];
    if (!controle.touched || controle.valid || controle.disabled) {
      return null;
    }
    if (controle.hasError('required')) {
      return 'admin.settings.champsAdditionnels.formulaire.erreurs.requis';
    }
    return `admin.settings.champsAdditionnels.formulaire.erreurs.${champ}`;
  }

  /** Une liste sans choix, ou avec deux codes identiques, n'est pas envoyée. */
  erreurChoix(): string | null {
    const serveur = this.erreursServeur()['choix'];
    if (serveur) {
      return serveur;
    }
    if (!this.estListe || !this.choix.touched) {
      return null;
    }
    if (!this.choix.length) {
      return 'admin.settings.champsAdditionnels.formulaire.erreurs.choixVide';
    }
    const codes = this.choix.controls.map(l => (l.get('code')?.value ?? '').trim());
    if (new Set(codes).size !== codes.length) {
      return 'admin.settings.champsAdditionnels.formulaire.erreurs.choixDoublon';
    }
    return this.choix.invalid ? 'admin.settings.champsAdditionnels.formulaire.erreurs.choixIncomplet' : null;
  }

  private choixValides(): boolean {
    if (!this.estListe) {
      return true;
    }
    this.choix.markAllAsTouched();
    this.choix.markAsTouched();
    return this.erreurChoix() === null;
  }

  enregistrer(): void {
    if (this.envoiEnCours()) {
      return;
    }
    const champsValides = (['libelle', 'code', 'ordre', 'aide'] as const).every(c => {
      const controle = this.form.controls[c];
      return controle.disabled || controle.valid;
    });
    if (!champsValides || !this.choixValides()) {
      this.form.markAllAsTouched();
      return;
    }
    const v = this.form.getRawValue();
    const saisie: SaisieChampAdditionnel = {
      libelle: v.libelle.trim(),
      aide: v.aide.trim(),
      ordre: Number(v.ordre),
      obligatoire: v.obligatoire,
      repris_nouvelle_version: v.repris_nouvelle_version,
      modifiable_plan_valide: v.modifiable_plan_valide,
      api_publique: v.api_publique,
    };
    if (this.estListe) {
      saisie.choix = v.choix.map(c => ({ code: String(c['code']).trim(), libelle: String(c['libelle']).trim() }));
    }
    if (!this.champ) {
      // Fixés à la création : jamais renvoyés ensuite.
      saisie.code = v.code.trim();
      saisie.type_champ = v.type_champ;
      saisie.emplacement = 'plan';
    }
    this.envoiEnCours.set(true);
    this.erreursServeur.set({});
    const appel = this.champ ? this.service.modifier(this.champ.id, saisie) : this.service.creer(saisie);
    appel.subscribe({
      next: enregistre => {
        this.envoiEnCours.set(false);
        this.dialogRef.close(enregistre);
      },
      error: (err: HttpErrorResponse) => {
        this.envoiEnCours.set(false);
        this.erreursServeur.set(this.lireErreurs(err));
      },
    });
  }

  /** `{champ: ["message"]}` du serveur → un message par champ ; sinon un message général. */
  private lireErreurs(err: HttpErrorResponse): Record<string, string> {
    const corps = err.error;
    const erreurs: Record<string, string> = {};
    if (corps && typeof corps === 'object') {
      for (const [champ, message] of Object.entries(corps as Record<string, unknown>)) {
        const texte = Array.isArray(message) ? message.find(m => typeof m === 'string') : message;
        if (typeof texte === 'string') {
          erreurs[champ] = texte;
        }
      }
    }
    if (!Object.keys(erreurs).length) {
      erreurs['general'] = 'admin.settings.champsAdditionnels.messages.erreur';
    }
    return erreurs;
  }

  annuler(): void {
    this.dialogRef.close();
  }
}
