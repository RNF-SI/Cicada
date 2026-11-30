/**
 * Dialog pour afficher le detail d'une demande de validation.
 */
import { Component, inject, signal, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatDialogModule, MatDialogRef, MAT_DIALOG_DATA } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatChipsModule } from '@angular/material/chips';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

import { ValidationService } from '../../../core/services/validation.service';
import { ValidationRequest, ValidationStatus, ValidationRequestType } from '../../../core/models/notification.model';

interface DialogData {
  validationId: number;
}

@Component({
  selector: 'app-validation-detail-dialog',
  standalone: true,
  imports: [
    CommonModule,
    FormsModule,
    MatDialogModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatChipsModule,
    MatProgressSpinnerModule,
    MatSnackBarModule,
    MatTooltipModule,
    TranslateModule
  ],
  template: `
    <h2 mat-dialog-title>
      <i class="fi" [ngClass]="getTypeIcon($safeNavigationMigration(validation()?.request_type))"></i>
      {{ 'admin.validations.detail.title' | translate }}
    </h2>

    <mat-dialog-content>
      @if (loading()) {
        <div class="loading-container">
          <mat-spinner diameter="40"></mat-spinner>
        </div>
      } @else if (validation()) {
        <div class="detail-content">
          <!-- Type et statut -->
          <div class="detail-row">
            <span class="detail-label">{{ 'admin.validations.detail.type' | translate }}</span>
            <span class="detail-value">
              <span class="type-badge">
                <i class="fi" [ngClass]="getTypeIcon(validation()!.request_type)"></i>
                {{ validation()!.request_type_display }}
              </span>
            </span>
          </div>

          <div class="detail-row">
            <span class="detail-label">{{ 'admin.validations.detail.status' | translate }}</span>
            <span class="detail-value">
              <mat-chip [ngClass]="getStatusClass(validation()!.status)">
                {{ validation()!.status_display }}
              </mat-chip>
            </span>
          </div>

          <!-- Demandeur -->
          @if (validation()!.requester) {
            <div class="detail-row">
              <span class="detail-label">{{ 'admin.validations.detail.requester' | translate }}</span>
              <span class="detail-value">
                {{ validation()!.requester!.nom_complet }}
                <span class="email">({{ validation()!.requester!.email }})</span>
              </span>
            </div>
          }

          <!-- Cible selon le type -->
          @if (validation()!.target_site) {
            <div class="detail-row">
              <span class="detail-label">{{ 'admin.validations.detail.site' | translate }}</span>
              <span class="detail-value">{{ validation()!.target_site!.nom_site }}</span>
            </div>
          }

          <!-- Avertissement pour les demandes de creation de site -->
          @if (validation()!.request_type === 'site_creation') {
            <div class="duplicate-warning">
              <i class="fi fi-rr-exclamation-triangle"></i>
              <span>{{ 'admin.validations.warnings.checkDuplicateSite' | translate }}</span>
            </div>
          }

          @if (validation()!.target_plan) {
            <div class="detail-row">
              <span class="detail-label">{{ 'admin.validations.detail.plan' | translate }}</span>
              <span class="detail-value">{{ validation()!.target_plan!.nom }}</span>
            </div>
          }

          @if (validation()!.target_user) {
            <div class="detail-row">
              <span class="detail-label">{{ 'admin.validations.detail.targetUser' | translate }}</span>
              <span class="detail-value">
                {{ validation()!.target_user!.nom_complet }}
                <span class="email">({{ validation()!.target_user!.email }})</span>
              </span>
            </div>
          }

          @if (validation()!.requested_organisme) {
            <div class="detail-row">
              <span class="detail-label">{{ 'admin.validations.detail.requestedOrganisme' | translate }}</span>
              <span class="detail-value">{{ validation()!.requested_organisme!.nom_organisme }}</span>
            </div>
          }

          <!-- Détail du nouvel organisme proposé (demande organisme_creation) -->
          @if (validation()!.request_type === 'organisme_creation' && validation()!.requested_data; as org) {
            <div class="detail-row full-width">
              <span class="detail-label">{{ 'admin.validations.detail.organismeToCreate' | translate }}</span>
              <div class="detail-value org-proposal">
                <div class="org-name"><strong>{{ org.nom_organisme }}</strong></div>
                @if (org.adresse_organisme) {
                  <div>{{ org.adresse_organisme }}</div>
                }
                @if (org.cp_organisme || org.ville_organisme) {
                  <div>{{ org.cp_organisme }} {{ org.ville_organisme }}</div>
                }
                @if (org.tel_organisme) {
                  <div><i class="fi fi-rr-phone-call"></i> {{ org.tel_organisme }}</div>
                }
                @if (org.email_organisme) {
                  <div><i class="fi fi-rr-envelope"></i> {{ org.email_organisme }}</div>
                }
                @if (org.url_organisme) {
                  <div><i class="fi fi-rr-link"></i> {{ org.url_organisme }}</div>
                }
              </div>
            </div>
            <div class="referent-request-info">
              <i class="fi fi-rr-info"></i>
              <div class="info-content">
                {{ 'admin.validations.detail.linkedToRegistration' | translate }}
              </div>
            </div>
          }

          <!-- #653 — L'organisme a-t-il déjà un administrateur ? Sans cette
               information, le validateur ne peut pas décider s'il faut promouvoir
               ce compte en administrateur d'organisme. -->
          @if (validation()!.organisme_admins; as orgAdmins) {
            <div class="info-block org-admins" [class.info-block-warning]="orgAdmins.count === 0">
              <span class="info-block-icon"></span>
              <div class="info-block-content">
                <p class="info-block-content-title">
                  @if (orgAdmins.is_new_organisme) {
                    {{ 'admin.validations.organismeAdmins.newOrganisme' | translate }}
                  } @else if (orgAdmins.count === 0) {
                    {{ 'admin.validations.organismeAdmins.none' | translate }}
                  } @else {
                    {{ 'admin.validations.organismeAdmins.some' | translate:{ count: orgAdmins.count } }}
                  }
                </p>
                <p class="info-block-content-text">
                  @if (orgAdmins.count === 0) {
                    {{ 'admin.validations.organismeAdmins.noneHint' | translate }}
                  } @else {
                    {{ formatAdmins(orgAdmins.admins) }}
                  }
                </p>
              </div>
            </div>
          }

          <!-- Justification -->
          @if (validation()!.justification) {
            <div class="detail-row full-width">
              <span class="detail-label">{{ 'admin.validations.detail.justification' | translate }}</span>
              <span class="detail-value justification">{{ validation()!.justification }}</span>
            </div>
          }

          <!-- Dates -->
          <div class="detail-row">
            <span class="detail-label">{{ 'admin.validations.detail.requestDate' | translate }}</span>
            <span class="detail-value">{{ formatDate(validation()!.created_at) }}</span>
          </div>

          @if (validation()!.validated_at) {
            <div class="detail-row">
              <span class="detail-label">{{ 'admin.validations.detail.processedDate' | translate }}</span>
              <span class="detail-value">{{ formatDate(validation()!.validated_at!) }}</span>
            </div>
          }

          @if (validation()!.validator) {
            <div class="detail-row">
              <span class="detail-label">{{ 'admin.validations.detail.processedBy' | translate }}</span>
              <span class="detail-value">
                {{ validation()!.validator!.nom_complet }}
              </span>
            </div>
          }

          @if (validation()!.validation_comment) {
            <div class="detail-row full-width">
              <span class="detail-label">{{ 'admin.validations.detail.comment' | translate }}</span>
              <span class="detail-value justification">{{ validation()!.validation_comment }}</span>
            </div>
          }

          <!-- Info sur la demande de référent -->
          @if (showApproveAsUserOption()) {
            <div class="referent-request-info">
              <i class="fi fi-rr-info"></i>
              <div class="info-content">
                {{ (validation()!.request_type === 'plan_access'
                    ? 'admin.validations.referentRequest.plan'
                    : 'admin.validations.referentRequest.site') | translate }}
              </div>
            </div>
          }

          <!-- Avertissement: site_access bloqué par site_org_link -->
          @if (validation()!.blocked_by_org_link) {
            <div class="blocked-warning">
              <i class="fi fi-rr-exclamation-triangle"></i>
              <span>{{ 'admin.validations.warnings.blockedByOrgLink' | translate }}</span>
            </div>
          }

          <!-- #679 — Inscription bloquée par la création de l'organisme demandé -->
          @if (validation()!.blocked_by_organisme_creation; as orgName) {
            <div class="blocked-warning">
              <i class="fi fi-rr-exclamation-triangle"></i>
              <span>{{ 'admin.validations.warnings.blockedByOrganismeCreation' | translate:{ organisme: orgName } }}</span>
            </div>
          }

          <!-- Formulaire action si en attente -->
          @if (validation()!.status === 'pending' && !actionSuccess()) {
            <div class="action-section">
              <h3>{{ 'admin.validations.detail.processTitle' | translate }}</h3>

              @if (processing()) {
                <div class="processing-overlay">
                  <mat-spinner diameter="32"></mat-spinner>
                  <span>{{ 'admin.validations.detail.processing' | translate }}</span>
                </div>
              } @else {
                <mat-form-field appearance="outline" class="comment-field">
                  <mat-label>{{ 'admin.validations.detail.commentLabel' | translate }}</mat-label>
                  <textarea
                    matInput
                    [(ngModel)]="comment"
                    rows="3"
                    [placeholder]="'admin.validations.detail.commentPlaceholder' | translate"
                  ></textarea>
                </mat-form-field>

                <div class="action-buttons">
                  @if (showApproveAsUserOption()) {
                    <!-- Demande avec demande de référent: deux options d'approbation -->
                    <button
                      mat-raised-button
                      color="primary"
                      (click)="approveWithReferent(true)"
                      [disabled]="processing() || isBlocked()"
                    >
                      <i class="fi fi-rr-user-check"></i>
                      {{ 'admin.validations.actions.approveAsReferent' | translate }}
                    </button>
                    <button
                      mat-stroked-button
                      (click)="approveWithReferent(false)"
                      [disabled]="processing() || isBlocked()"
                    >
                      <i class="fi fi-rr-user"></i>
                      {{ 'admin.validations.actions.approveAsUser' | translate }}
                    </button>
                  } @else {
                    <!-- Demande standard: un seul bouton d'approbation -->
                    <button
                      mat-raised-button
                      color="primary"
                      (click)="approve()"
                      [disabled]="processing() || isBlocked()"
                    >
                      <i class="fi fi-rr-check"></i>
                      {{ 'admin.validations.actions.approve' | translate }}
                    </button>
                  }
                  <button
                    mat-raised-button
                    color="warn"
                    (click)="reject()"
                    [disabled]="processing() || !comment.trim()"
                    [matTooltip]="'admin.validations.detail.commentRequired' | translate"
                  >
                    <i class="fi fi-rr-cross"></i>
                    {{ 'admin.validations.actions.reject' | translate }}
                  </button>
                </div>
              }
            </div>
          }

          <!-- Message de succes -->
          @if (actionSuccess()) {
            <div class="success-message">
              <i class="fi fi-rr-check-circle"></i>
              <span>{{ actionSuccess() }}</span>
            </div>
          }
        </div>
      } @else {
        <div class="error-state">
          <i class="fi fi-rr-exclamation error-icon"></i>
          <p>{{ 'admin.validations.detail.loadError' | translate }}</p>
        </div>
      }
    </mat-dialog-content>

    <mat-dialog-actions align="end">
      <button mat-button (click)="close()">{{ 'admin.validations.detail.close' | translate }}</button>
    </mat-dialog-actions>
  `,
  changeDetection: ChangeDetectionStrategy.Eager,
  styles: [`
    @use '../admin-validations.component.scss' as v;

    h2 {
      display: flex;
      align-items: center;
      gap: 12px;

      i {
        font-size: 20px;
        color: v.$primary-color;
      }
    }

    mat-dialog-content {
      min-width: 420px;
      max-height: 65vh;
    }

    .loading-container {
      display: flex;
      justify-content: center;
      padding: 48px;
    }

    .detail-content {
      display: flex;
      flex-direction: column;
      gap: 10px;
    }

    .org-admins {
      margin: 4px 0;
    }

    .detail-row {
      display: flex;
      align-items: flex-start;

      &.full-width {
        flex-direction: column;
        gap: 8px;
      }

      .detail-label {
        flex: 0 0 150px;
        font-weight: 600;
        color: #666;
      }

      .detail-value {
        flex: 1;

        .email {
          color: v.$gray;
          font-size: 13px;
        }

        &.justification {
          background: v.$gray-light;
          padding: 6px 10px;
          border-radius: 6px;
          white-space: pre-wrap;
          font-size: 12px;
          max-height: 50px;
          overflow-y: auto;
        }
      }
    }

    .type-badge {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 4px 8px;
      background-color: v.$gray-light;
      border-radius: 4px;
      font-size: 13px;

      i {
        font-size: 14px;
        color: v.$primary-color;
      }
    }

    .action-section {
      margin-top: 16px;
      padding-top: 16px;
      border-top: 1px solid v.$gray-light;

      h3 {
        margin: 0 0 12px 0;
        font-size: 15px;
        color: v.$primary-color;
      }

      .comment-field {
        width: 100%;
      }

      .action-buttons {
        display: flex;
        gap: 12px;

        button {
          display: flex;
          align-items: center;
          gap: 8px;

          i {
            font-size: 14px;
          }
        }
      }

      .processing-overlay {
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 16px;
        padding: 32px;
        background: rgba(v.$primary-color, 0.05);
        border-radius: 8px;

        span {
          color: v.$primary-color;
          font-weight: 500;
        }
      }
    }

    .success-message {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 12px;
      padding: 24px;
      margin-top: 24px;
      background: rgba(v.$success-color, 0.1);
      border: 1px solid rgba(v.$success-color, 0.3);
      border-radius: 8px;
      color: v.$success-color;

      i {
        font-size: 24px;
      }

      span {
        font-size: 16px;
        font-weight: 600;
      }
    }

    .error-state {
      display: flex;
      flex-direction: column;
      align-items: center;
      padding: 48px;
      text-align: center;

      .error-icon {
        font-size: 48px;
        color: v.$error-color;
        margin-bottom: 16px;
      }

      p {
        color: v.$gray;
      }
    }

    // Status classes from parent
    .status-success {
      background-color: rgba(v.$success-color, 0.15) !important;
      color: v.$success-color !important;
    }

    .status-error {
      background-color: rgba(v.$error-color, 0.15) !important;
      color: v.$error-color !important;
    }

    .status-warning {
      background-color: rgba(v.$warning-color, 0.15) !important;
      color: darken(v.$warning-color, 15%) !important;
    }

    .status-neutre {
      background-color: v.$gray-light !important;
      color: v.$gray !important;
    }

    .org-proposal {
      background: v.$gray-light;
      padding: 8px 12px;
      border-radius: 6px;
      font-size: 13px;
      line-height: 1.6;

      .org-name {
        font-size: 14px;
        margin-bottom: 2px;
      }

      i {
        color: v.$primary-color;
        font-size: 12px;
        margin-right: 4px;
      }
    }

    .referent-request-info {
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 10px 12px;
      margin-top: 8px;
      background: rgba(v.$info-color, 0.1);
      border: 1px solid rgba(v.$info-color, 0.3);
      border-radius: 6px;
      font-size: 13px;

      > i {
        font-size: 16px;
        color: v.$info-color;
        flex-shrink: 0;
      }

      .info-content {
        strong {
          color: v.$primary-color;
        }
      }
    }

    .blocked-warning {
      display: flex;
      align-items: flex-start;
      gap: 8px;
      padding: 12px 14px;
      margin-top: 8px;
      background: rgba(v.$warning-color, 0.12);
      border: 1px solid rgba(v.$warning-color, 0.4);
      border-radius: 6px;
      font-size: 14px;
      line-height: 1.5;

      > i {
        font-size: 18px;
        color: darken(v.$warning-color, 10%);
        flex-shrink: 0;
        margin-top: 2px;
      }

      > span {
        color: darken(v.$warning-color, 20%);
        font-weight: 700;
      }
    }

    .duplicate-warning {
      display: flex;
      align-items: flex-start;
      gap: 8px;
      padding: 10px 12px;
      margin-top: 8px;
      background: rgba(v.$warning-color, 0.12);
      border: 1px solid rgba(v.$warning-color, 0.4);
      border-radius: 6px;
      font-size: 12px;
      line-height: 1.4;

      > i {
        font-size: 16px;
        color: darken(v.$warning-color, 10%);
        flex-shrink: 0;
      }

      > span {
        color: darken(v.$warning-color, 20%);
        font-weight: 500;
      }
    }
  `]
})
export class ValidationDetailDialogComponent implements OnInit {
  private readonly validationService = inject(ValidationService);
  private readonly dialogRef = inject(MatDialogRef<ValidationDetailDialogComponent>);
  private readonly data: DialogData = inject(MAT_DIALOG_DATA);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);

  readonly loading = signal(false);
  readonly processing = signal(false);
  readonly validation = signal<ValidationRequest | null>(null);
  readonly actionSuccess = signal<string | null>(null);

  comment = '';

  ngOnInit(): void {
    this.loadValidation();
  }

  /**
   * Charge les details de la demande.
   */
  loadValidation(): void {
    this.loading.set(true);

    this.validationService.getValidationRequest(this.data.validationId).subscribe({
      next: (validation: ValidationRequest) => {
        this.validation.set(validation);
        this.loading.set(false);
      },
      error: (error: unknown) => {
        console.error('Erreur chargement validation:', error);
        this.loading.set(false);
      }
    });
  }

  /**
   * La demande attend l'approbation d'une autre demande : lien organisme-site,
   * ou création de l'organisme d'une inscription (#679).
   */
  isBlocked(): boolean {
    const v = this.validation();
    return !!v && (!!v.blocked_by_org_link || !!v.blocked_by_organisme_creation);
  }

  /**
   * Vérifie si l'option d'approbation avec choix référent/utilisateur doit être affichée.
   * Affiche les deux boutons si c'est une demande de création de site, d'accès site
   * ou d'accès plan (#700) avec request_as_referent=true.
   */
  showApproveAsUserOption(): boolean {
    const v = this.validation();
    if (!v) return false;
    return ['site_creation', 'site_access', 'plan_access'].includes(v.request_type)
           && v.request_as_referent === true;
  }

  /**
   * Approuve la demande (version standard sans choix de référent).
   */
  approve(): void {
    this.processing.set(true);

    const data = this.comment ? { comment: this.comment } : undefined;

    this.validationService.approveRequest(this.data.validationId, data).subscribe({
      next: () => {
        this.processing.set(false);
        this.actionSuccess.set(this.translate.instant('admin.validations.detail.approved'));
        // Fermer le dialog apres un court delai pour montrer le succes
        setTimeout(() => {
          this.dialogRef.close(true);
        }, 1500);
      },
      error: (error: { error?: { error?: string } }) => {
        this.snackBar.open(error.error?.error || this.translate.instant('admin.validations.messages.approveError'), this.translate.instant('common.actions.close'), {
          duration: 5000
        });
        this.processing.set(false);
      }
    });
  }

  /**
   * Approuve la demande avec choix explicite du statut référent.
   * @param asReferent true pour approuver comme référent, false pour utilisateur simple
   */
  approveWithReferent(asReferent: boolean): void {
    this.processing.set(true);

    const data: { comment?: string; approve_as_referent?: boolean } = {};
    if (this.comment) data.comment = this.comment;
    data.approve_as_referent = asReferent;

    this.validationService.approveRequest(this.data.validationId, data).subscribe({
      next: () => {
        this.processing.set(false);
        this.actionSuccess.set(this.translate.instant(
          asReferent ? 'admin.validations.detail.approvedAsReferent' : 'admin.validations.detail.approvedAsUser'));
        // Fermer le dialog apres un court delai pour montrer le succes
        setTimeout(() => {
          this.dialogRef.close(true);
        }, 1500);
      },
      error: (error: { error?: { error?: string } }) => {
        this.snackBar.open(error.error?.error || this.translate.instant('admin.validations.messages.approveError'), this.translate.instant('common.actions.close'), {
          duration: 5000
        });
        this.processing.set(false);
      }
    });
  }

  /**
   * Rejette la demande.
   */
  reject(): void {
    if (!this.comment.trim()) {
      this.snackBar.open(this.translate.instant('admin.validations.detail.commentRequired'), this.translate.instant('common.actions.close'), {
        duration: 3000
      });
      return;
    }

    this.processing.set(true);

    this.validationService.rejectRequest(this.data.validationId, { comment: this.comment }).subscribe({
      next: () => {
        this.processing.set(false);
        this.actionSuccess.set(this.translate.instant('admin.validations.detail.rejected'));
        // Fermer le dialog apres un court delai pour montrer le succes
        setTimeout(() => {
          this.dialogRef.close(true);
        }, 1500);
      },
      error: (error: { error?: { error?: string } }) => {
        this.snackBar.open(error.error?.error || this.translate.instant('admin.validations.detail.rejectError'), this.translate.instant('common.actions.close'), {
          duration: 5000
        });
        this.processing.set(false);
      }
    });
  }

  /**
   * Ferme le dialog. Renvoie true si une action a ete effectuee pour rafraichir la liste.
   */
  close(): void {
    this.dialogRef.close(!!this.actionSuccess());
  }

  /**
   * Obtient la classe CSS du statut.
   */
  getStatusClass(status: ValidationStatus): string {
    const classes: Record<string, string> = {
      'pending': 'status-warning',
      'approved': 'status-success',
      'rejected': 'status-error',
      'cancelled': 'status-neutre',
      'expired': 'status-neutre',
    };
    return classes[status] || 'status-neutre';
  }

  /**
   * Obtient l'icone du type de demande.
   */
  getTypeIcon(type?: ValidationRequestType): string {
    if (!type) return 'fi-rr-check-circle';

    const icons: Record<string, string> = {
      'user_registration': 'fi-rr-user-add',
      'site_creation': 'fi-rr-marker-plus',
      'site_access': 'fi-rr-marker',
      'plan_access': 'fi-rr-document',
      'module_access': 'fi-rr-apps',
      'admin_deactivation': 'fi-rr-user-slash',
      'admin_promotion': 'fi-rr-user-crown',
      'admin_demotion': 'fi-rr-user-minus',
      'referent_validation': 'fi-rr-badge-check',
      'site_org_link': 'fi-rr-link',
      'invite_org_to_site': 'fi-rr-building',
      'invite_user_to_site': 'fi-rr-user-add',
      'organisme_creation': 'fi-rr-building',
    };
    return icons[type] || 'fi-rr-check-circle';
  }

  /**
   * Formate la date.
   */
  /** Liste lisible des administrateurs de l'organisme (#653). */
  formatAdmins(admins: Array<{ nom_complet: string; email: string }>): string {
    return admins.map(a => `${a.nom_complet} (${a.email})`).join(', ');
  }

  formatDate(dateString: string): string {
    const date = new Date(dateString);
    return date.toLocaleDateString('fr-FR', {
      day: 'numeric',
      month: 'long',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    });
  }
}
