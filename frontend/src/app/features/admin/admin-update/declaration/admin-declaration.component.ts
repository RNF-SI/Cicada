import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

import { RappelDeclarationService } from '../../../../core/services/rappel-declaration.service';
import { DeclarationStructure, SystemUpdateService } from '../../../../core/services/system-update.service';
import { CheckboxComponent } from '../../../../shared/components/checkbox/checkbox.component';
import { FormFieldComponent } from '../../../../shared/components/form-field/form-field.component';
import { messageErreur } from '../../../../shared/utils/erreur-api';

/**
 * Dire au service de suivi RNF quel organisme exploite l'instance, et qui
 * prévenir. Deux informations de nature différente : le nom de l'organisme ne
 * désigne pas une personne et se donne sans condition ; la personne à prévenir
 * (nom, adresse) ne part qu'avec l'accord donné par la case, et se retire en la
 * décochant. Bloc de la page *Administration › Mise à jour* ; l'état se lit au
 * suivi, rien n'est gardé ici.
 */
@Component({
  selector: 'app-admin-declaration',
  standalone: true,
  imports: [FormsModule, MatButtonModule, TranslateModule, CheckboxComponent, FormFieldComponent],
  templateUrl: './admin-declaration.component.html',
  styleUrl: './admin-declaration.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class AdminDeclarationComponent implements OnInit {
  private readonly systemUpdate = inject(SystemUpdateService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);
  private readonly rappel = inject(RappelDeclarationService);

  readonly etat = signal<DeclarationStructure | null>(null);
  readonly chargement = signal(true);
  /** Le serveur de l'instance n'a pas répondu (à ne pas confondre avec le suivi injoignable). */
  readonly erreurChargement = signal(false);
  readonly enCours = signal(false);
  readonly erreur = signal<string | null>(null);

  readonly structure = signal('');
  /** Accord pour que RNF conserve la personne à prévenir. */
  readonly contactAutorise = signal(false);
  readonly contactNom = signal('');
  readonly contactEmail = signal('');

  ngOnInit(): void {
    this.charger();
  }

  charger(): void {
    this.chargement.set(true);
    this.erreurChargement.set(false);
    this.systemUpdate.getDeclaration().subscribe({
      next: etat => {
        this.chargement.set(false);
        this.poser(etat);
      },
      error: () => {
        this.chargement.set(false);
        this.erreurChargement.set(true);
      },
    });
  }

  enregistrer(): void {
    this.erreur.set(null);
    const avecContact = this.contactAutorise();
    const demande = {
      structure: this.structure().trim(),
      contact_nom: avecContact ? this.contactNom().trim() : '',
      contact_email: avecContact ? this.contactEmail().trim() : '',
    };
    if (!demande.structure) {
      this.erreur.set(this.translate.instant('admin.update.declaration.organismeRequis'));
      return;
    }
    if (avecContact && !demande.contact_email) {
      this.erreur.set(this.translate.instant('admin.update.declaration.emailRequis'));
      return;
    }
    // Décocher la case retire une personne que RNF connaît : le dire avant.
    const retrait = !avecContact && !!this.etat()?.contact_autorise;
    if (retrait && !confirm(this.translate.instant('admin.update.declaration.confirmerRetrait'))) return;

    this.enCours.set(true);
    this.systemUpdate.declarerStructure(demande).subscribe({
      next: etat => {
        this.enCours.set(false);
        this.poser(etat);
        // Le bandeau de rappel n'a plus lieu d'être dès que RNF connaît le nom.
        if (etat.declaree) this.rappel.organismeDeclare();
        this.notifier(retrait ? 'admin.update.declaration.contactRetire' : 'admin.update.declaration.enregistree');
      },
      error: err => {
        this.enCours.set(false);
        this.erreur.set(messageErreur(err, this.translate.instant('admin.update.declaration.erreur'), {
          structure: this.translate.instant('admin.update.declaration.champs.structure'),
          contact_nom: this.translate.instant('admin.update.declaration.champs.contactNom'),
          contact_email: this.translate.instant('admin.update.declaration.champs.contactEmail'),
        }));
      },
    });
  }

  /**
   * Ce que le suivi connaît déjà ; à défaut ce qu'on propose (nom de
   * l'instance, compte connecté). Le contact proposé reste derrière la case,
   * décochée tant que l'accord n'a pas été donné.
   */
  private poser(etat: DeclarationStructure): void {
    this.etat.set(etat);
    this.structure.set(etat.structure || etat.proposition.structure || '');
    this.contactAutorise.set(etat.contact_autorise);
    const contact = etat.contact_autorise ? etat : etat.proposition;
    this.contactNom.set(contact.contact_nom ?? '');
    this.contactEmail.set(contact.contact_email ?? '');
  }

  private notifier(cle: string): void {
    this.snackBar.open(this.translate.instant(cle),
      this.translate.instant('common.actions.close'), { duration: 6000 });
  }
}
