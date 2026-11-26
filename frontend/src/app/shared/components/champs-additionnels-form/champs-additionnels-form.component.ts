import { ChangeDetectionStrategy, Component, Input, OnChanges, SimpleChanges } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { TranslateModule } from '@ngx-translate/core';

import {
  ChampAdditionnel,
  ErreursChamps,
  ValeurChamp,
  ValeursChamps,
} from '../../../core/models/champ-additionnel.model';
import { FormFieldComponent } from '../form-field/form-field.component';

/**
 * #126 — Champs additionnels d'un formulaire.
 *
 * Dessine, à partir de leurs définitions, les champs que l'instance a ajoutés
 * (texte, nombre, date, oui / non, liste, lien). Le formulaire parent ne
 * connaît pas ces champs : il lit `valeurs()` au moment d'enregistrer, après
 * avoir vérifié `valide()`.
 *
 * ```html
 * <app-champs-additionnels-form #champs [definitions]="definitions()" [valeurs]="plan.champs_additionnels" />
 * ```
 *
 * Le serveur recontrôle tout : `erreurs` reçoit ce qu'il refuse, par champ.
 */
@Component({
  selector: 'app-champs-additionnels-form',
  standalone: true,
  imports: [ReactiveFormsModule, TranslateModule, FormFieldComponent],
  templateUrl: './champs-additionnels-form.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
})
export class ChampsAdditionnelsFormComponent implements OnChanges {
  /** Définitions à afficher, dans l'ordre. */
  @Input() definitions: ChampAdditionnel[] = [];
  /** Valeurs déjà enregistrées. */
  @Input() valeurs: ValeursChamps | null | undefined = null;
  /** Erreurs renvoyées par le serveur, par code de champ. */
  @Input() erreurs: ErreursChamps | null = null;
  @Input() disabled = false;

  form = new FormGroup<Record<string, FormControl<string>>>({});

  ngOnChanges(changements: SimpleChanges): void {
    if (changements['definitions'] || changements['valeurs']) {
      this.construire();
    }
    if (changements['disabled']) {
      if (this.disabled) {
        this.form.disable({ emitEvent: false });
      } else {
        this.form.enable({ emitEvent: false });
      }
    }
  }

  private construire(): void {
    const controles: Record<string, FormControl<string>> = {};
    for (const champ of this.definitions) {
      // Une saisie en cours n'est pas perdue quand les définitions arrivent après.
      const enCours = this.form.controls[champ.code];
      const initiale = enCours?.dirty ? enCours.value : this.versSaisie(champ, this.valeurs?.[champ.code]);
      const validateurs = champ.obligatoire ? [Validators.required] : [];
      if (champ.type_champ === 'lien') {
        validateurs.push(Validators.pattern(/^https?:\/\/\S+$/));
      }
      const controle = new FormControl<string>(initiale, { nonNullable: true, validators: validateurs });
      if (enCours?.dirty) {
        controle.markAsDirty();
      }
      controles[champ.code] = controle;
    }
    this.form = new FormGroup(controles);
    if (this.disabled) {
      this.form.disable({ emitEvent: false });
    }
  }

  /** Les champs de saisie manipulent tous du texte ; oui / non vaut 'oui' / 'non'. */
  private versSaisie(champ: ChampAdditionnel, valeur: ValeurChamp | undefined): string {
    if (valeur === null || valeur === undefined) {
      return '';
    }
    if (champ.type_champ === 'booleen') {
      return valeur ? 'oui' : 'non';
    }
    return String(valeur);
  }

  /** Vrai si la saisie passe les contrôles de l'écran ; sinon montre les erreurs. */
  valide(): boolean {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return false;
    }
    return true;
  }

  /**
   * Ce qu'il faut envoyer : une valeur par champ affiché, `null` pour un champ
   * vidé (le serveur efface alors la valeur enregistrée).
   */
  valeursSaisies(): ValeursChamps {
    const resultat: ValeursChamps = {};
    for (const champ of this.definitions) {
      // `String(...)` : un champ numérique rend un nombre, pas du texte.
      const brute = String(this.form.controls[champ.code]?.value ?? '').trim();
      if (brute === '') {
        resultat[champ.code] = null;
      } else if (champ.type_champ === 'booleen') {
        resultat[champ.code] = brute === 'oui';
      } else if (champ.type_champ === 'nombre') {
        // Laissé au serveur s'il n'est pas lisible : il dira pourquoi.
        const nombre = Number(brute.replace(',', '.'));
        resultat[champ.code] = Number.isFinite(nombre) ? nombre : brute;
      } else {
        resultat[champ.code] = brute;
      }
    }
    return resultat;
  }

  /** Erreur à afficher sous un champ : celle du serveur, sinon celle de l'écran. */
  erreur(champ: ChampAdditionnel): string | null {
    const serveur = this.erreurs?.[champ.code];
    const controle = this.form.controls[champ.code];
    if (serveur && !controle?.dirty) {
      return serveur;
    }
    if (!controle || !controle.touched || controle.valid) {
      return null;
    }
    return controle.hasError('required') ? 'champsAdditionnels.erreurs.requis' : 'champsAdditionnels.erreurs.lien';
  }
}
