/**
 * Composant pour la page "Mon profil".
 * Affiche les informations de l'utilisateur et les options RGPD.
 */
import { Component, inject, signal, ChangeDetectionStrategy } from '@angular/core';

import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { MatCardModule } from '@angular/material/card';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';

import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { AuthService } from '../../core/services/auth.service';
import { DeleteAccountModalComponent, DeleteAccountModalData, DeleteAccountModalResult } from '../../shared/components/modals';
import { TagComponent } from '../../shared/components/tag/tag.component';
import { FormFieldComponent } from '../../shared/components/form-field/form-field.component';
import { TagAppearance, NEUTRAL_TAG, getUserRoleTag } from '../../shared/utils/tag-icons';

@Component({
  selector: 'app-profile',
  standalone: true,
  imports: [
    FormsModule,
    RouterLink,
    MatCardModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressSpinnerModule,
    TagComponent,
    FormFieldComponent,
    TranslateModule
],
  templateUrl: './profile.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './profile.component.scss'
})
export class ProfileComponent {
  private readonly authService = inject(AuthService);
  private readonly dialog = inject(MatDialog);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);

  // Utilisateur courant
  readonly currentUser = this.authService.currentUser;

  // State for RGPD actions
  readonly isDeleting = signal(false);
  readonly isCancelling = signal(false);

  // State for identifiant edit
  readonly editingIdentifiant = signal(false);
  readonly identifiantInput = signal('');
  readonly identifiantError = signal<string | null>(null);
  readonly isSavingIdentifiant = signal(false);

  // #902 — changer son mot de passe (connexion locale seulement)
  readonly motDePasseModifiable = signal(false);
  readonly editionMotDePasse = signal(false);
  readonly enregistrementMotDePasse = signal(false);
  readonly erreursMotDePasse = signal<{ old_password?: string; password?: string; password_confirm?: string; global?: string }>({});
  motDePasse = { ancien: '', nouveau: '', confirmation: '' };

  constructor() {
    this.authService.peutChangerSonMotDePasse().subscribe(ok => this.motDePasseModifiable.set(ok));
  }

  ouvrirMotDePasse(): void {
    this.motDePasse = { ancien: '', nouveau: '', confirmation: '' };
    this.erreursMotDePasse.set({});
    this.editionMotDePasse.set(true);
  }

  fermerMotDePasse(): void {
    this.motDePasse = { ancien: '', nouveau: '', confirmation: '' };
    this.erreursMotDePasse.set({});
    this.editionMotDePasse.set(false);
  }

  enregistrerMotDePasse(): void {
    const { ancien, nouveau, confirmation } = this.motDePasse;
    if (nouveau !== confirmation) {
      this.erreursMotDePasse.set({ password_confirm: this.translate.instant('profile.password.mismatch') });
      return;
    }
    this.erreursMotDePasse.set({});
    this.enregistrementMotDePasse.set(true);
    this.authService.changerSonMotDePasse(ancien, nouveau, confirmation).subscribe({
      next: () => {
        this.enregistrementMotDePasse.set(false);
        this.fermerMotDePasse();
        this.snackBar.open(this.translate.instant('profile.password.success'),
          this.translate.instant('common.actions.close'), { duration: 5000 });
      },
      error: (err: { error?: Record<string, string[] | string> }) => {
        this.enregistrementMotDePasse.set(false);
        const corps = err?.error ?? {};
        const premier = (v: string[] | string | undefined) => Array.isArray(v) ? v.join(' ') : v;
        const erreurs = {
          old_password: premier(corps['old_password']),
          password: premier(corps['password']),
          password_confirm: premier(corps['password_confirm']),
          global: premier(corps['detail']),
        };
        if (!erreurs.old_password && !erreurs.password && !erreurs.password_confirm && !erreurs.global) {
          erreurs.global = this.translate.instant('profile.password.error');
        }
        this.erreursMotDePasse.set(erreurs);
      },
    });
  }

  /**
   * Retourne le nom complet de l'utilisateur.
   */
  getFullName(): string {
    const user = this.currentUser();
    if (!user) return '';
    if (user.prenom_role && user.nom_role) {
      return `${user.prenom_role} ${user.nom_role}`;
    }
    return user.email;
  }

  /**
   * Retourne le libelle du niveau de role.
   */
  getRoleLevelLabel(): string {
    const user = this.currentUser();
    if (!user) return '';

    const labels: Record<string, string> = {
      'super_admin': 'Super Administrateur',
      'redacteur_principal': 'Rédacteur Général',
      'admin_og': 'Administrateur Organisme',
      'utilisateur': 'Utilisateur',
      'redacteur': 'Rédacteur externe'
    };

    // If user is a referent (via is_referent), show that
    if (user.is_referent && user.niveau_role === 'utilisateur') {
      return 'Referent';
    }

    return labels[user.niveau_role] || user.niveau_role;
  }

  /**
   * Retourne l'apparence du tag de rôle (couleur + icône).
   * Mapping centralisé dans `shared/utils/tag-icons.ts`.
   */
  getRoleTag(): TagAppearance {
    const user = this.currentUser();
    if (!user) return NEUTRAL_TAG;
    return getUserRoleTag(user.niveau_role, user.is_referent);
  }

  /**
   * Formate une date.
   */
  formatDate(dateString: string | null | undefined): string {
    if (!dateString) return '-';
    const date = new Date(dateString);
    return date.toLocaleDateString('fr-FR', {
      day: 'numeric',
      month: 'short',
      year: 'numeric'
    });
  }

  /**
   * Formate une date avec l'heure.
   */
  formatDateTime(dateString: string | null | undefined): string {
    if (!dateString) return '-';
    const date = new Date(dateString);
    return date.toLocaleDateString('fr-FR', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    });
  }

  // ==================== RGPD METHODS ====================

  /**
   * Verifie si l'utilisateur a une demande de suppression en cours.
   */
  hasPendingDeletion(): boolean {
    const user = this.currentUser();
    return user?.deletion_requested_at != null;
  }

  /**
   * Retourne la date de demande de suppression formatee.
   */
  getDeletionRequestDate(): string {
    const user = this.currentUser();
    if (!user?.deletion_requested_at) return '';
    return this.formatDate(user.deletion_requested_at);
  }

  /**
   * Ouvre le dialogue de confirmation de suppression de compte.
   */
  openDeleteAccountDialog(): void {
    const user = this.currentUser();
    if (!user) return;

    const dialogRef = this.dialog.open(DeleteAccountModalComponent, {
      width: '550px',
      maxWidth: '95vw',
      data: {
        userEmail: user.email
      } as DeleteAccountModalData
    });

    dialogRef.afterClosed().subscribe((result: DeleteAccountModalResult | undefined) => {
      if (result?.confirmed) {
        this.requestAccountDeletion();
      }
    });
  }

  /**
   * Demande la suppression du compte.
   */
  private requestAccountDeletion(): void {
    this.isDeleting.set(true);

    this.authService.requestAccountDeletion().subscribe({
      next: () => {
        this.isDeleting.set(false);
        this.snackBar.open(
          this.translate.instant('profile.rgpd.messages.deletionRequested'),
          this.translate.instant('common.actions.close'),
          { duration: 5000 }
        );
        // Logout the user since account is deactivated
        this.authService.logout().subscribe();
      },
      error: (err) => {
        this.isDeleting.set(false);
        this.snackBar.open(
          err.message || this.translate.instant('profile.rgpd.messages.error'),
          this.translate.instant('common.actions.close'),
          { duration: 5000 }
        );
      }
    });
  }

  // ==================== IDENTIFIANT METHODS ====================

  startEditIdentifiant(): void {
    this.identifiantInput.set('');
    this.identifiantError.set(null);
    this.editingIdentifiant.set(true);
  }

  cancelEditIdentifiant(): void {
    this.editingIdentifiant.set(false);
    this.identifiantInput.set('');
    this.identifiantError.set(null);
  }

  saveIdentifiant(): void {
    const value = this.identifiantInput().trim();
    if (!value) {
      this.identifiantError.set(this.translate.instant('profile.identifier.errors.required'));
      return;
    }

    this.isSavingIdentifiant.set(true);
    this.identifiantError.set(null);

    this.authService.setIdentifiant(value).subscribe({
      next: () => {
        this.isSavingIdentifiant.set(false);
        this.editingIdentifiant.set(false);
        this.identifiantInput.set('');
        this.snackBar.open(
          this.translate.instant('profile.identifier.messages.success'),
          this.translate.instant('common.actions.close'),
          { duration: 4000 }
        );
      },
      error: (err) => {
        this.isSavingIdentifiant.set(false);
        const backendMessage = err?.error?.identifiant || err?.error?.error;
        this.identifiantError.set(
          backendMessage || this.translate.instant('profile.identifier.errors.generic')
        );
      }
    });
  }

  /**
   * Annule la demande de suppression du compte.
   */
  cancelAccountDeletion(): void {
    this.isCancelling.set(true);

    this.authService.cancelAccountDeletion().subscribe({
      next: () => {
        this.isCancelling.set(false);
        this.snackBar.open(
          this.translate.instant('profile.rgpd.messages.deletionCancelled'),
          this.translate.instant('common.actions.close'),
          { duration: 5000 }
        );
      },
      error: (err) => {
        this.isCancelling.set(false);
        this.snackBar.open(
          err.message || this.translate.instant('profile.rgpd.messages.error'),
          this.translate.instant('common.actions.close'),
          { duration: 5000 }
        );
      }
    });
  }
}
