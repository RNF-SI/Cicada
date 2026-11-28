import { Component, inject, signal, OnInit, OnDestroy, ViewChild, ChangeDetectionStrategy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormBuilder, FormGroup, Validators, ReactiveFormsModule } from '@angular/forms';
import { MatDialogModule, MatDialogRef, MAT_DIALOG_DATA } from '@angular/material/dialog';
import { RouterLink } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatTabsModule } from '@angular/material/tabs';
import { MatIconModule } from '@angular/material/icon';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { Subject, Subscription, debounceTime, distinctUntilChanged, filter } from 'rxjs';
import { AdminService } from '../../../../core/services/admin.service';
import { ValidationService } from '../../../../core/services/validation.service';
import { ValidationRequestListItem, ValidatorInfo } from '../../../../core/models/notification.model';
import { AdminSite, SiteCreatePayload, GeoJSONGeometry, DuplicateCheckResult, DuplicateSite } from '../../../../core/models/admin.model';
import { LeafletMapEditComponent } from '../../leaflet-map-edit/leaflet-map-edit.component';
import { SiteTypeDisplayPipe } from '../../../pipes/site-type-display.pipe';
import { CheckboxComponent } from '../../checkbox/checkbox.component';
import { FormFieldComponent } from '../../form-field/form-field.component';

export interface SiteFormModalData {
  site?: AdminSite; // If provided, edit mode
  organismeId?: number; // If provided, auto-link site to this organisme after creation
  principal?: boolean; // If true, set as principal site for the organisme
  existingPolygon?: GeoJSONGeometry | null; // Existing polygon geometry
  existingPoint?: GeoJSONGeometry | null; // Existing point geometry
  /** Si true, ouvre le formulaire en mode pleine page (revue design #311) */
  isPageMode?: boolean;
}

/**
 * Result returned when modal is closed
 */
export interface SiteFormModalResult {
  site?: AdminSite;
  validationPending?: boolean;
  message?: string;
  /** Action requested due to duplicate detection */
  duplicateAction?: 'request_access' | 'request_org_link';
  /** Site targeted by the duplicate action */
  duplicateSite?: DuplicateSite;
  /** Whether to also request personal access when linking organisme */
  alsoRequestAccess?: boolean;
}

interface SiteType {
  id_nomenclature: number;
  cd_nomenclature: string | null;
  mnemonique: string;
  label: string;
}

@Component({
  selector: 'app-site-form-modal',
  standalone: true,
  imports: [
    CommonModule,
    ReactiveFormsModule,
    MatDialogModule,
    MatButtonModule,
    CheckboxComponent,
    FormFieldComponent,
    MatProgressSpinnerModule,
    MatTabsModule,
    MatIconModule,
    TranslateModule,
    LeafletMapEditComponent,
    SiteTypeDisplayPipe,
    RouterLink,
  ],
  templateUrl: './site-form-modal.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './site-form-modal.component.scss'
})
export class SiteFormModalComponent implements OnInit, OnDestroy {
  private readonly fb = inject(FormBuilder);
  private readonly adminService = inject(AdminService);
  private readonly validationService = inject(ValidationService);
  private readonly dialogRef = inject(MatDialogRef<SiteFormModalComponent>);
  private readonly translate = inject(TranslateService);
  readonly data = inject<SiteFormModalData>(MAT_DIALOG_DATA, { optional: true });

  // Référence pour déclencher l'import géométrique depuis un bouton externe (revue design Amandine)
  @ViewChild(LeafletMapEditComponent) leafletMapEdit?: LeafletMapEditComponent;

  form!: FormGroup;
  isLoading = signal(false);
  isLoadingTypes = signal(true);
  errorMessage = signal<string | null>(null);
  siteTypes = signal<SiteType[]>([]);

  /** Déclenche l'import depuis le bouton secondaire externe (revue design Amandine) */
  triggerGeometryImport(): void {
    this.leafletMapEdit?.triggerGeometryImport();
  }

  // Geometry signals
  polygonGeometry = signal<GeoJSONGeometry | null>(null);
  pointGeometry = signal<GeoJSONGeometry | null>(null);
  activeGeometryTab = signal<number>(0);

  // Pending requests for duplicate detection
  pendingRequests = signal<ValidationRequestListItem[]>([]);

  // Aperçu des validateurs (avant création) — qui devra valider ce site
  autoValidated = signal(false);
  creationValidators = signal<ValidatorInfo[]>([]);
  loadingValidators = signal(false);

  // Duplicate detection signals
  duplicateCheckResult = signal<DuplicateCheckResult | null>(null);
  isCheckingDuplicates = signal(false);
  showDuplicateWarning = signal(false);
  duplicateWarningDismissed = signal(false);

  // Subjects for debounced input
  private nameSubject = new Subject<string>();
  private inpnSubject = new Subject<string>();
  private subscriptions: Subscription[] = [];

  get isEditMode(): boolean {
    return !!this.data?.site;
  }

  /** Mode plein page (revue design #311) */
  get isPageMode(): boolean {
    return !!this.data?.isPageMode;
  }

  /** Check if there's an exact INPN match (blocking) */
  get hasInpnDuplicate(): boolean {
    const result = this.duplicateCheckResult();
    return result !== null && result.exact_inpn_match !== null;
  }

  /** Check if there are similar names (warning) */
  get hasSimilarNames(): boolean {
    const result = this.duplicateCheckResult();
    return result ? result.similar_names.length > 0 : false;
  }

  ngOnInit(): void {
    this.initForm();
    this.loadSiteTypes();
    this.setupDuplicateChecking();
    this.loadPendingRequests();

    // Aperçu des validateurs (création uniquement)
    if (!this.isEditMode) {
      this.loadCreationValidators();
    }

    // Initialize geometry from data.
    // #440 — en mode édition, le site (détail complet) porte sa géométrie dans
    // geom_geojson / geom_pt_geojson : on l'utilise pour pré-remplir la carte.
    // Les géométries explicites (existingPolygon/existingPoint) restent
    // prioritaires si fournies.
    const site = this.data?.site;
    if (this.data?.existingPolygon) {
      this.polygonGeometry.set(this.data.existingPolygon);
    } else if (site?.geom_geojson) {
      this.polygonGeometry.set(site.geom_geojson);
    }
    if (this.data?.existingPoint) {
      this.pointGeometry.set(this.data.existingPoint);
    } else if (site?.geom_pt_geojson) {
      this.pointGeometry.set(site.geom_pt_geojson);
    }
  }

  ngOnDestroy(): void {
    this.subscriptions.forEach(sub => sub.unsubscribe());
    this.nameSubject.complete();
    this.inpnSubject.complete();
  }

  /**
   * Setup debounced duplicate checking on name and INPN fields
   */
  private setupDuplicateChecking(): void {
    // Don't check duplicates in edit mode (could be changed if needed)
    if (this.isEditMode) return;

    // Debounced name checking (500ms, min 3 chars)
    const nameSub = this.nameSubject.pipe(
      debounceTime(500),
      distinctUntilChanged(),
      filter(name => name.length >= 3)
    ).subscribe(name => this.checkDuplicates());

    // Debounced INPN checking (300ms, min 1 char)
    const inpnSub = this.inpnSubject.pipe(
      debounceTime(300),
      distinctUntilChanged(),
      filter(inpn => inpn.length >= 1)
    ).subscribe(() => this.checkDuplicates());

    this.subscriptions.push(nameSub, inpnSub);
  }

  /**
   * Called when name field changes
   */
  onNameInput(event: Event): void {
    const value = (event.target as HTMLInputElement).value;
    this.nameSubject.next(value);
    // Reset dismissed state when user types
    this.duplicateWarningDismissed.set(false);
  }

  /**
   * Called when INPN field changes
   */
  onInpnInput(event: Event): void {
    const value = (event.target as HTMLInputElement).value;
    this.inpnSubject.next(value);
    // Reset dismissed state when user types
    this.duplicateWarningDismissed.set(false);
  }

  /**
   * Check for duplicate sites
   */
  private checkDuplicates(): void {
    const nomSite = this.form.get('nom_site')?.value?.trim() || '';
    const idInpn = this.form.get('id_inpn')?.value?.trim() || '';

    // Nothing to check
    if (nomSite.length < 3 && !idInpn) {
      this.duplicateCheckResult.set(null);
      this.showDuplicateWarning.set(false);
      return;
    }

    this.isCheckingDuplicates.set(true);

    const params: { nom_site?: string; id_inpn?: string; exclude_id?: number } = {};
    if (nomSite.length >= 3) params.nom_site = nomSite;
    if (idInpn) params.id_inpn = idInpn;
    if (this.isEditMode && this.data?.site?.id_site) {
      params.exclude_id = this.data.site.id_site;
    }

    this.adminService.checkDuplicates(params).subscribe({
      next: (result) => {
        this.isCheckingDuplicates.set(false);
        this.duplicateCheckResult.set(result);

        // Show warning if duplicates found and not dismissed
        const hasDuplicates = result.exact_inpn_match !== null || result.similar_names.length > 0;
        this.showDuplicateWarning.set(hasDuplicates && !this.duplicateWarningDismissed());
      },
      error: () => {
        this.isCheckingDuplicates.set(false);
        // Don't block user on check error
      }
    });
  }

  /**
   * Request access to an existing site (when user's org already manages the site)
   */
  requestAccessToSite(site: DuplicateSite): void {
    const result: SiteFormModalResult = {
      duplicateAction: 'request_access',
      duplicateSite: site
    };
    this.dialogRef.close(result);
  }

  /**
   * Request to link organisme to an existing site
   * @param site The site to link to
   * @param alsoRequestAccess If true, also request personal access after org link is approved
   */
  requestOrgLink(site: DuplicateSite, alsoRequestAccess: boolean = false): void {
    const result: SiteFormModalResult = {
      duplicateAction: 'request_org_link',
      duplicateSite: site,
      alsoRequestAccess
    };
    this.dialogRef.close(result);
  }

  /**
   * Dismiss the similar names warning and continue with creation
   */
  continueCreation(): void {
    this.duplicateWarningDismissed.set(true);
    this.showDuplicateWarning.set(false);
  }

  /**
   * Load user's pending requests to detect existing requests for duplicates
   */
  private loadPendingRequests(): void {
    this.validationService.getMyRequests().subscribe({
      next: (requests) => {
        this.pendingRequests.set(
          requests.filter(r => r.status === 'pending')
        );
      },
      error: () => {
        // Don't block user on error
      }
    });
  }

  /**
   * Charge l'aperçu des validateurs : qui devra valider ce site,
   * ou si la création sera validée automatiquement (créateur validateur).
   */
  private loadCreationValidators(): void {
    this.loadingValidators.set(true);
    this.adminService.getSiteCreationValidators().subscribe({
      next: (res) => {
        this.autoValidated.set(res.auto_validated);
        this.creationValidators.set(res.validators);
        this.loadingValidators.set(false);
      },
      error: () => {
        // Ne pas bloquer l'utilisateur en cas d'erreur
        this.loadingValidators.set(false);
      }
    });
  }

  /**
   * Check if a duplicate site already has a pending org link request
   */
  hasPendingOrgLink(site: DuplicateSite): boolean {
    return this.pendingRequests().some(
      r => r.target_site_id === site.id_site && r.request_type === 'site_org_link'
    );
  }

  /**
   * Check if a duplicate site already has a pending access request
   */
  hasPendingAccess(site: DuplicateSite): boolean {
    return this.pendingRequests().some(
      r => r.target_site_id === site.id_site && r.request_type === 'site_access'
    );
  }

  private initForm(): void {
    const site = this.data?.site;

    // Pour le type de site, utiliser type_site.id_nomenclature (format SiteDetailSerializer)
    const typeId = site?.type_site?.id_nomenclature || null;

    this.form = this.fb.group({
      nom_site: [site?.nom_site || '', [Validators.required, Validators.maxLength(255)]],
      id_local: [site?.id_local || '', Validators.maxLength(50)],
      id_inpn: [site?.id_inpn || '', Validators.maxLength(50)],
      id_type_site: [typeId],
      type_site_precision: [site?.type_site_precision || '', Validators.maxLength(100)],
      surf_off: [site?.surf_off || null, [Validators.min(0)]],
      marin: [site?.marin || false],
      requestAsReferent: [true] // Default to true (user wants to become referent)
    });
  }

  /**
   * Check if the selected site type is "Autre"
   */
  get isTypeAutre(): boolean {
    const typeId = this.form.get('id_type_site')?.value;
    if (!typeId) return false;
    const selectedType = this.siteTypes().find(t => t.id_nomenclature === typeId);
    return selectedType?.mnemonique === 'AUTRE' || selectedType?.label === 'Autre';
  }

  private loadSiteTypes(): void {
    this.isLoadingTypes.set(true);
    this.adminService.getSiteTypes().subscribe({
      next: (types) => {
        this.siteTypes.set(types);
        this.isLoadingTypes.set(false);
      },
      error: () => {
        // Fallback: use hardcoded types if API fails
        this.siteTypes.set([
          { id_nomenclature: 42, cd_nomenclature: null, mnemonique: 'RNN', label: 'Reserve Naturelle Nationale' },
          { id_nomenclature: 43, cd_nomenclature: null, mnemonique: 'RNR', label: 'Reserve Naturelle Regionale' },
          { id_nomenclature: 600, cd_nomenclature: null, mnemonique: 'PNR', label: 'Parc Naturel Regional' },
          { id_nomenclature: 601, cd_nomenclature: null, mnemonique: 'ENS', label: 'Espace Naturel Sensible' },
          { id_nomenclature: 602, cd_nomenclature: null, mnemonique: 'APB', label: 'Arrete de Protection de Biotope' },
          { id_nomenclature: 604, cd_nomenclature: null, mnemonique: 'AUTRE', label: 'Autre' }
        ]);
        this.isLoadingTypes.set(false);
      }
    });
  }

  /**
   * Called when polygon geometry changes on the map
   */
  onPolygonChange(geojson: any): void {
    this.polygonGeometry.set(geojson);
  }

  /**
   * Called when point geometry changes on the map
   */
  onPointChange(geojson: any): void {
    this.pointGeometry.set(geojson);
  }

  /**
   * Change the geometry tab
   */
  onGeometryTabChange(index: number): void {
    this.activeGeometryTab.set(index);
  }

  onSubmit(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }

    // Block submission if there's an exact INPN duplicate (in create mode)
    if (!this.isEditMode && this.hasInpnDuplicate) {
      this.errorMessage.set(this.translate.instant('modals.siteForm.errors.inpnDuplicate'));
      return;
    }

    // Validate precision required when type is "Autre"
    if (this.isTypeAutre && !this.form.value.type_site_precision?.trim()) {
      this.errorMessage.set(this.translate.instant('modals.siteForm.errors.typePrecisionRequired'));
      return;
    }

    this.isLoading.set(true);
    this.errorMessage.set(null);

    // #440 — capter d'éventuelles éditions de géométrie non « validées » via la
    // coche de la barre d'édition leaflet avant de construire le payload, sinon
    // les sommets déplacés seraient perdus et l'ancienne trace réenregistrée.
    this.leafletMapEdit?.flushGeometry();

    const payload: SiteCreatePayload = {
      nom_site: this.form.value.nom_site,
      id_local: this.form.value.id_local || undefined,
      id_inpn: this.form.value.id_inpn || undefined,
      type_site_id: this.form.value.id_type_site || undefined,
      type_site_precision: this.isTypeAutre ? (this.form.value.type_site_precision || undefined) : null,
      surf_off: this.form.value.surf_off || undefined,
      marin: this.form.value.marin,
      // Champs retirés du formulaire (#507) : préserver la valeur existante en édition,
      // valeurs par défaut sensées en création (hors outre-mer, site actif).
      outre_mer: this.data?.site?.outre_mer ?? false,
      active: this.data?.site?.active !== false,
      // Add geometry data
      geom_geojson: this.polygonGeometry() || undefined,
      geom_pt_geojson: this.pointGeometry() || undefined,
      // Add referent request (only relevant for creation by non-admin)
      request_as_referent: this.form.value.requestAsReferent
    };

    if (this.isEditMode) {
      this.adminService.updateSite(this.data!.site!.slug, payload).subscribe({
        next: (site) => {
          this.isLoading.set(false);
          this.dialogRef.close({ site, validationPending: false });
        },
        error: (error: Error) => {
          this.isLoading.set(false);
          this.errorMessage.set(error.message);
        }
      });
    } else {
      // Create site and optionally link to organisme
      this.adminService.createSite(payload).subscribe({
        next: (response: any) => {
          // Check if validation is pending (response from backend includes this flag)
          const validationPending = response.validation_pending || false;

          // Rattacher le site à l'organisme demandé, une fois le site validé.
          // #895 — la validation d'office a déjà lié l'organisme du créateur
          // (principal s'il n'y en avait pas) : le rappeler retirait ce statut,
          // ou répondait 403 à un administrateur d'organisme.
          if (this.data?.organismeId && !validationPending && !this.dejaRattache(response)) {
            this.adminService.assignSiteToOrganisme(
              this.data.organismeId,
              response.id_site,
              this.data.principal || false
            ).subscribe({
              next: () => {
                this.isLoading.set(false);
                this.dialogRef.close({ site: response, validationPending: false });
              },
              error: (error: Error) => {
                // Site was created but linking failed - still close with site
                this.isLoading.set(false);
                this.errorMessage.set(this.translate.instant('modals.siteForm.messages.linkError', { error: error.message }));
                // Still close after a delay to show the message
                setTimeout(() => this.dialogRef.close({ site: response, validationPending: false }), 2000);
              }
            });
          } else {
            this.isLoading.set(false);
            // Pass validation status along with site data
            this.dialogRef.close({
              site: response,
              validationPending,
              message: response.message
            });
          }
        },
        error: (error: Error) => {
          this.isLoading.set(false);
          this.errorMessage.set(error.message);
        }
      });
    }
  }

  /** Le site créé est-il déjà lié à l'organisme demandé, avec le statut voulu ? */
  private dejaRattache(site: { organismes?: { id_organisme: number; principal?: boolean }[] }): boolean {
    const lien = (site.organismes ?? []).find(o => o.id_organisme === this.data?.organismeId);
    return !!lien && (!this.data?.principal || !!lien.principal);
  }

  onCancel(): void {
    this.dialogRef.close();
  }
}
