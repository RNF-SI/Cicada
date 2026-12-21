import { Component, inject, signal, computed, ChangeDetectionStrategy } from '@angular/core';
import { LowerCasePipe } from '@angular/common';

import { FormsModule } from '@angular/forms';
import { MatDialogModule, MatDialogRef, MAT_DIALOG_DATA, MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatButtonModule } from '@angular/material/button';
import { MatChipsModule } from '@angular/material/chips';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatDividerModule } from '@angular/material/divider';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { CheckboxComponent } from '../../checkbox/checkbox.component';
import { catchError, debounceTime, forkJoin, of, Subject } from 'rxjs';

import { AdminService } from '../../../../core/services/admin.service';
import { ValidationService } from '../../../../core/services/validation.service';
import { AuthService } from '../../../../core/services/auth.service';
import { AdminSite } from '../../../../core/models/admin.model';
import { SiteFormModalComponent, SiteFormModalData } from '../site-form-modal/site-form-modal.component';
import { FormFieldComponent } from '../../form-field/form-field.component';
import { toutesLesPages } from '../../../../shared/utils/toutes-les-pages';

export interface FindOrCreateSiteModalData {
  // Données optionnelles
}

interface SearchableSite extends AdminSite {
  canRequestAccess: boolean;
  hasAccess: boolean;
  hasPendingRequest: boolean;
  // Pour les sites d'autres organismes
  canRequestOrgLink: boolean;
  hasPendingOrgLink: boolean;
  isOtherOrg: boolean;
}

@Component({
  selector: 'app-find-or-create-site-modal',
  standalone: true,
  imports: [
    LowerCasePipe,
    FormsModule,
    MatDialogModule,
    MatFormFieldModule,
    MatInputModule,
    MatButtonModule,
    MatChipsModule,
    MatProgressSpinnerModule,
    MatDividerModule,
    CheckboxComponent,
    TranslateModule,
    FormFieldComponent
],
  templateUrl: './find-or-create-site-modal.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './find-or-create-site-modal.component.scss'
})
export class FindOrCreateSiteModalComponent {
  private readonly adminService = inject(AdminService);
  private readonly validationService = inject(ValidationService);
  private readonly authService = inject(AuthService);
  private readonly translate = inject(TranslateService);
  private readonly dialogRef = inject(MatDialogRef<FindOrCreateSiteModalComponent>);
  private readonly dialog = inject(MatDialog);
  readonly data = inject<FindOrCreateSiteModalData>(MAT_DIALOG_DATA, { optional: true });

  // État
  readonly searchTerm = signal('');
  readonly isSearching = signal(false);
  readonly isSubmitting = signal(false);
  readonly allSites = signal<SearchableSite[]>([]);
  readonly errorMessage = signal<string | null>(null);
  readonly successMessage = signal<string | null>(null);

  // État pour le formulaire de demande de lien
  readonly expandedOrgLinkSite = signal<number | null>(null);
  readonly orgLinkJustification = signal('');
  readonly orgLinkWithAccess = signal(true);
  readonly orgLinkAsReferent = signal(false);

  // Map pour stocker le choix "référent" par site
  readonly referentRequests = new Map<number, boolean>();

  // Subject pour le debounce de la recherche
  private searchSubject = new Subject<string>();

  // Sites filtrés par la recherche
  readonly filteredSites = computed(() => {
    const term = this.searchTerm().toLowerCase().trim();
    if (term.length < 2) return [];

    return this.allSites()
      .filter(s => s.nom_site.toLowerCase().includes(term))
      .slice(0, 20); // Augmenté à 20 résultats
  });

  // Sites de mon organisme (filtrés)
  readonly mySites = computed(() => {
    return this.filteredSites().filter(s => !s.isOtherOrg);
  });

  // Sites d'autres organismes (filtrés)
  readonly otherOrgSites = computed(() => {
    return this.filteredSites().filter(s => s.isOtherOrg);
  });

  // Indique si on peut créer un nouveau site (toujours possible si l'utilisateur a un organisme)
  readonly canCreateNew = computed(() => {
    return this.hasOrganisme();
  });

  // L'utilisateur a un organisme
  readonly hasOrganisme = computed(() => {
    return !!this.authService.currentUser()?.organisme?.id_organisme;
  });

  constructor() {
    this.loadAllSites();

    // Configurer le debounce pour la recherche
    this.searchSubject.pipe(debounceTime(300)).subscribe(term => {
      this.searchTerm.set(term);
    });
  }

  /**
   * Charge tous les sites accessibles (y compris ceux d'autres organismes)
   */
  private loadAllSites(): void {
    this.isSearching.set(true);
    const currentUser = this.authService.currentUser();
    const userOrgId = currentUser?.organisme?.id_organisme;

    // Utiliser search_all pour avoir accès à tous les sites
    toutesLesPages((p) => this.adminService.searchAllSites(p), {}).subscribe({
      next: (response) => {
        // Enrichir les sites avec les informations d'accès
        const enrichedSites: SearchableSite[] = response.results.map(site => {
          const isUserLinked = (site as any).users?.some(
            (u: any) => u.id_role === currentUser?.id
          );
          // L'accès transitif (via plan, organisme, etc.) est calculé côté backend
          const hasBackendAccess = site.current_user_access?.has_access === true;
          const hasAccess = isUserLinked || hasBackendAccess;
          const isOrgSite = site.organismes?.some(o => o.id_organisme === userOrgId);
          const isOtherOrg = !isOrgSite && userOrgId !== undefined;

          return {
            ...site,
            hasAccess: hasAccess || false,
            hasPendingRequest: false, // Sera mis à jour avec les demandes
            // Ne proposer la demande d'accès que si l'utilisateur n'a pas déjà accès
            canRequestAccess: !hasAccess && isOrgSite,
            // Site d'un autre organisme - peut demander le lien
            isOtherOrg,
            canRequestOrgLink: isOtherOrg && !hasAccess && !!userOrgId,
            hasPendingOrgLink: false
          } as SearchableSite;
        });

        // Charger les demandes en cours pour mettre à jour hasPendingRequest
        this.validationService.getMyRequests().subscribe({
          next: (requests) => {
            const pendingAccessRequests = requests.filter(
              r => r.request_type === 'site_access' && r.status === 'pending'
            );
            const pendingOrgLinkRequests = requests.filter(
              r => r.request_type === 'site_org_link' && r.status === 'pending'
            );

            enrichedSites.forEach(site => {
              // Demandes d'accès - matcher par ID du site
              const hasPendingAccess = pendingAccessRequests.some(
                r => r.target_site_id === site.id_site
              );
              site.hasPendingRequest = hasPendingAccess;
              if (hasPendingAccess) {
                site.canRequestAccess = false;
              }

              // Demandes de lien site-organisme - matcher par ID du site
              const hasPendingOrgLink = pendingOrgLinkRequests.some(
                r => r.target_site_id === site.id_site
              );
              site.hasPendingOrgLink = hasPendingOrgLink;
              if (hasPendingOrgLink) {
                site.canRequestOrgLink = false;
              }
            });

            this.allSites.set(enrichedSites);
            this.isSearching.set(false);
          },
          error: () => {
            this.allSites.set(enrichedSites);
            this.isSearching.set(false);
          }
        });
      },
      error: () => {
        this.isSearching.set(false);
        this.errorMessage.set(this.translate.instant('common.messages.error'));
      }
    });
  }

  /**
   * Gère le changement de recherche
   */
  onSearchChange(event: Event): void {
    const value = (event.target as HTMLInputElement).value;
    this.searchSubject.next(value);
    this.errorMessage.set(null);
    this.successMessage.set(null);
    // Fermer le formulaire de lien si ouvert
    this.cancelOrgLinkRequest();
  }

  /**
   * Gère le changement de la checkbox référent
   */
  onReferentChange(site: SearchableSite, checked: boolean): void {
    this.referentRequests.set(site.id_site, checked);
  }

  /**
   * Vérifie si la demande comme référent est cochée pour un site
   */
  isReferentRequest(site: SearchableSite): boolean {
    return this.referentRequests.get(site.id_site) || false;
  }

  /**
   * Demande l'accès à un site existant
   */
  requestAccess(site: SearchableSite): void {
    if (!site.canRequestAccess) return;

    this.isSubmitting.set(true);
    this.errorMessage.set(null);

    const asReferent = this.referentRequests.get(site.id_site) || false;

    this.validationService.requestSiteAccess(site.slug, {
      justification: this.translate.instant('sites.findOrCreate.autoMessage'),
      request_as_referent: asReferent
    }).subscribe({
      next: () => {
        this.isSubmitting.set(false);
        const messageKey = asReferent
          ? 'sites.findOrCreate.accessRequestedAsReferent'
          : 'sites.findOrCreate.accessRequested';
        this.successMessage.set(
          this.translate.instant(messageKey, { name: site.nom_site })
        );
        // Recharger les données pour actualiser l'affichage
        this.loadAllSites();
      },
      error: (err: { message?: string }) => {
        this.isSubmitting.set(false);
        this.errorMessage.set(err.message || this.translate.instant('common.messages.error'));
      }
    });
  }

  /**
   * Ouvre le formulaire de demande de lien site-organisme
   */
  startOrgLinkRequest(site: SearchableSite): void {
    this.expandedOrgLinkSite.set(site.id_site);
    this.orgLinkJustification.set('');
    this.orgLinkWithAccess.set(true);
    this.orgLinkAsReferent.set(false);
    this.errorMessage.set(null);
    this.successMessage.set(null);
  }

  /**
   * Annule la demande de lien site-organisme
   */
  cancelOrgLinkRequest(): void {
    this.expandedOrgLinkSite.set(null);
    this.orgLinkJustification.set('');
    this.orgLinkWithAccess.set(true);
    this.orgLinkAsReferent.set(false);
  }

  /**
   * Gère le changement de texte de justification
   */
  onOrgLinkJustificationChange(event: Event): void {
    const value = (event.target as HTMLTextAreaElement).value;
    this.orgLinkJustification.set(value);
  }

  /**
   * Soumet la demande de lien site-organisme
   */
  submitOrgLinkRequest(site: SearchableSite): void {
    if (!site.canRequestOrgLink) return;
    const justification = this.orgLinkJustification().trim();
    if (!justification) return;

    this.isSubmitting.set(true);
    this.errorMessage.set(null);

    const withAccess = this.orgLinkWithAccess();
    const asReferent = this.orgLinkAsReferent();

    // Toujours demander le lien organisme
    const orgLink$ = this.validationService.requestSiteOrgLink(site.slug, { justification });

    // Chaque requête tolère un 409 (demande déjà en attente) sans bloquer l'autre
    const safeOrgLink$ = orgLink$.pipe(
      catchError(err => of({ error: true, status: err.status } as const))
    );

    if (withAccess) {
      const access$ = this.validationService.requestSiteAccess(site.slug, {
        justification,
        request_as_referent: asReferent
      }).pipe(
        catchError(err => of({ error: true, status: err.status } as const))
      );

      forkJoin([safeOrgLink$, access$]).subscribe({
        next: ([orgResult, accessResult]) => {
          this.isSubmitting.set(false);
          const orgOk = !('error' in orgResult);
          const accessOk = !('error' in accessResult);

          if (orgOk || accessOk) {
            // Au moins une demande a réussi
            const messageKey = orgOk && accessOk
              ? (asReferent
                ? 'sites.findOrCreate.orgLinkAndAccessAsReferentRequested'
                : 'sites.findOrCreate.orgLinkAndAccessRequested')
              : orgOk
                ? 'sites.findOrCreate.orgLinkRequested'
                : 'sites.findOrCreate.accessRequested';
            this.successMessage.set(
              this.translate.instant(messageKey, { name: site.nom_site })
            );
            this.updateSiteAfterOrgLinkRequest(site, accessOk);
            this.cancelOrgLinkRequest();
          } else {
            this.errorMessage.set(this.translate.instant('common.messages.error'));
          }
        }
      });
    } else {
      safeOrgLink$.subscribe({
        next: (result) => {
          this.isSubmitting.set(false);
          if (!('error' in result)) {
            this.successMessage.set(
              this.translate.instant('sites.findOrCreate.orgLinkRequested', { name: site.nom_site })
            );
            this.updateSiteAfterOrgLinkRequest(site, false);
            this.cancelOrgLinkRequest();
          } else {
            this.errorMessage.set(this.translate.instant('common.messages.error'));
          }
        }
      });
    }
  }

  /**
   * Met à jour le site localement après une demande de lien pour un feedback immédiat
   */
  private updateSiteAfterOrgLinkRequest(site: SearchableSite, withAccess: boolean): void {
    const updatedSites = this.allSites().map(s => {
      if (s.id_site === site.id_site) {
        return {
          ...s,
          hasPendingOrgLink: true,
          canRequestOrgLink: false,
          ...(withAccess ? { hasPendingRequest: true, canRequestAccess: false } : {})
        };
      }
      return s;
    });
    this.allSites.set(updatedSites);
  }

  /**
   * Ouvre le modal de création de site
   */
  createNewSite(): void {
    const currentUser = this.authService.currentUser();
    if (!currentUser?.organisme?.id_organisme) {
      this.errorMessage.set(this.translate.instant('sites.createSite.noOrganisme'));
      return;
    }

    // Ouvrir le dialogue de création de site
    const createDialogRef = this.dialog.open(SiteFormModalComponent, {
      width: '1300px',
      maxWidth: '95vw',
      maxHeight: '90vh',
      data: {
        organismeId: currentUser.organisme.id_organisme,
        principal: false
      } as SiteFormModalData
    });

    createDialogRef.afterClosed().subscribe(result => {
      if (!result) {
        // L'utilisateur a annulé la création, rester dans le dialog find-or-create
        return;
      }
      // Propager le résultat complet (site créé OU action sur doublon)
      // pour que le parent puisse traiter les demandes d'accès/lien
      this.dialogRef.close(result);
    });
  }

  /**
   * Ferme le dialogue
   */
  close(): void {
    this.dialogRef.close(this.successMessage() ? true : false);
  }
}
