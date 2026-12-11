import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule } from '@ngx-translate/core';

import {
  FournisseurIdentite,
  FournisseursIdentiteService,
  SaisieFournisseur,
} from '../../../../../core/services/fournisseurs-identite.service';
import { CheckboxComponent } from '../../../../../shared/components/checkbox/checkbox.component';
import { FormFieldComponent } from '../../../../../shared/components/form-field/form-field.component';

export interface FournisseurDialogData {
  fournisseur: FournisseurIdentite | null;
  /** Adresse de l'application, pour montrer l'adresse de retour avant l'enregistrement. */
  racine: string;
}

const CODE = /^[a-z0-9][a-z0-9-]{0,49}$/;

/** #690 — Ajouter ou modifier un fournisseur d'identité. */
@Component({
  selector: 'app-fournisseur-dialog',
  standalone: true,
  imports: [ReactiveFormsModule, MatDialogModule, MatButtonModule, MatProgressSpinnerModule,
            TranslateModule, CheckboxComponent, FormFieldComponent],
  templateUrl: './fournisseur-dialog.component.html',
  styleUrl: './fournisseur-dialog.component.scss',
  changeDetection: ChangeDetectionStrategy.Eager,
})
export class FournisseurDialogComponent {
  private readonly dialogRef = inject<MatDialogRef<FournisseurDialogComponent, FournisseurIdentite>>(MatDialogRef);
  private readonly service = inject(FournisseursIdentiteService);
  readonly data = inject<FournisseurDialogData>(MAT_DIALOG_DATA);
  readonly f = this.data.fournisseur;

  readonly form = inject(FormBuilder).nonNullable.group({
    libelle: [this.f?.libelle ?? '', [Validators.required, Validators.maxLength(100)]],
    code: [{ value: this.f?.code ?? '', disabled: !!this.f?.comptes_lies },
           [Validators.required, Validators.pattern(CODE)]],
    issuer: [this.f?.issuer ?? '', [Validators.required, Validators.pattern(/^https?:\/\/\S+$/)]],
    client_id: [this.f?.client_id ?? '', [Validators.required, Validators.maxLength(200)]],
    client_secret: ['', this.f ? [] : [Validators.required]],
    scopes: [this.f?.scopes ?? 'openid email profile', [Validators.required]],
    role_requis: [this.f?.role_requis ?? ''],
    creer: [this.f ? this.f.nouveaux_comptes === 'creer' : false],
    reprendre_organisme: [this.f?.reprendre_organisme ?? false],
    creer_organismes: [this.f?.creer_organismes ?? false],
    reprendre_sites: [this.f?.reprendre_sites ?? false],
    revendication_sites: [this.f?.revendication_sites ?? 'groups'],
    modele_site: [this.f?.modele_site ?? '/reserves/{code}'],
    modele_site_referent: [this.f?.modele_site_referent ?? '/reserves/{code}/referent'],
    champ_site: [this.f?.champ_site ?? 'id_local' as FournisseurIdentite['champ_site']],
    deconnexion_fournisseur: [this.f?.deconnexion_fournisseur ?? true],
    actif: [this.f?.actif ?? false],
  });

  readonly envoi = signal(false);
  readonly erreurs = signal<Record<string, string>>({});

  /** Adresse de retour à déclarer chez le fournisseur, calculée en direct. */
  adresseRetour(): string {
    return this.f?.adresse_retour
      ?? `${this.data.racine}/api/auth/oidc/${this.form.controls.code.value || '<code>'}/retour/`;
  }

  adresseApresDeconnexion(): string {
    return this.f?.adresse_apres_deconnexion ?? `${this.data.racine}/auth/login`;
  }

  erreur(champ: string): string | null {
    const serveur = this.erreurs()[champ];
    if (serveur) {
      return serveur;
    }
    const c = this.form.get(champ);
    if (!c || !c.touched || c.valid || c.disabled) {
      return null;
    }
    return c.hasError('required') ? 'admin.settings.fournisseurs.erreurs.requis'
                                  : `admin.settings.fournisseurs.erreurs.${champ}`;
  }

  enregistrer(): void {
    if (this.envoi()) {
      return;
    }
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    const v = this.form.getRawValue();
    const saisie: SaisieFournisseur = {
      libelle: v.libelle.trim(), issuer: v.issuer.trim(), client_id: v.client_id.trim(),
      scopes: v.scopes.trim(), role_requis: v.role_requis.trim(),
      nouveaux_comptes: v.creer ? 'creer' : 'refuser',
      reprendre_organisme: v.reprendre_organisme,
      creer_organismes: v.reprendre_organisme && v.creer_organismes,
      reprendre_sites: v.reprendre_sites,
      deconnexion_fournisseur: v.deconnexion_fournisseur, actif: v.actif,
    };
    // Décochée, la façon de lire les sites n'est pas envoyée : elle reste telle qu'enregistrée.
    if (v.reprendre_sites) {
      saisie.revendication_sites = v.revendication_sites.trim();
      saisie.modele_site = v.modele_site.trim();
      saisie.modele_site_referent = v.modele_site_referent.trim();
      saisie.champ_site = v.champ_site;
    }
    if (!this.form.controls.code.disabled) {
      saisie.code = v.code.trim();
    }
    if (v.client_secret.trim()) {
      saisie.client_secret = v.client_secret.trim();
    }
    this.envoi.set(true);
    this.erreurs.set({});
    const appel = this.f ? this.service.modifier(this.f.id, saisie) : this.service.creer(saisie);
    appel.subscribe({
      next: r => {
        this.envoi.set(false);
        this.dialogRef.close(r);
      },
      error: (err: HttpErrorResponse) => {
        this.envoi.set(false);
        const lues: Record<string, string> = {};
        if (err.error && typeof err.error === 'object') {
          for (const [champ, message] of Object.entries(err.error as Record<string, unknown>)) {
            const texte = Array.isArray(message) ? message[0] : message;
            if (typeof texte === 'string') {
              lues[champ === 'nouveaux_comptes' ? 'creer' : champ] = texte;
            }
          }
        }
        this.erreurs.set(Object.keys(lues).length ? lues : { general: 'admin.settings.fournisseurs.messages.erreur' });
      },
    });
  }

  annuler(): void {
    this.dialogRef.close();
  }
}
