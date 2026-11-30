/**
 * Composant pleine page pour la création d'un nouveau plan de gestion.
 * Layout: Hero section + Card contenant le formulaire + Action bar.
 *
 * Fonctionnalités:
 * - Création de site via modal
 * - Rédacteurs/Relecteurs: champs texte libre
 * - Organisme rédacteur principal: sélection d'organisme ou saisie libre
 */
import { Component, inject, signal, computed, effect, OnInit, ElementRef, ViewChild, ChangeDetectionStrategy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router, RouterModule } from '@angular/router';
import { FormBuilder, FormGroup, FormControl, Validators, ReactiveFormsModule, FormsModule } from '@angular/forms';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatButtonModule } from '@angular/material/button';
import { MatSelectModule } from '@angular/material/select';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatRadioModule } from '@angular/material/radio';
import { MatDatepickerModule } from '@angular/material/datepicker';
import { MatNativeDateModule } from '@angular/material/core';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatAutocompleteModule, MatAutocompleteSelectedEvent } from '@angular/material/autocomplete';
import { MatIconModule } from '@angular/material/icon';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { Observable, map, startWith, debounceTime } from 'rxjs';
import { AdminService } from '../../core/services/admin.service';
import { AuthService } from '../../core/services/auth.service';
import { ChampsAdditionnelsService } from '../../core/services/champs-additionnels.service';
import { ChampAdditionnel } from '../../core/models/champ-additionnel.model';
import { ChampsAdditionnelsFormComponent } from '../../shared/components/champs-additionnels-form/champs-additionnels-form.component';
import { HeaderComponent } from '../../shared/components/header/header.component';
import { SearchBarComponent } from '../../shared/components/search-bar/search-bar.component';
import { CheckboxComponent } from '../../shared/components/checkbox/checkbox.component';
import { FormFieldComponent } from '../../shared/components/form-field/form-field.component';
import { TagComponent } from '../../shared/components/tag/tag.component';
import { ViewScopeToggleComponent, ViewScope } from '../../shared/components/view-scope-toggle/view-scope-toggle.component';
import { SiteFormModalComponent, SiteFormModalResult } from '../../shared/components/modals/site-form-modal/site-form-modal.component';
import {
  PlanCreatePayload,
  AdminOrganisme,
  SitePlansEntry,
  SitePlanSummary
} from '../../core/models/admin.model';
import { OrganismeFormModalComponent } from '../../shared/components/modals/organisme-form-modal/organisme-form-modal.component';
import { dateLocaleISO } from '../../shared/utils/dates.utils';
import { toutesLesPages } from '../../shared/utils/toutes-les-pages';

interface NomenclatureItem {
  id_nomenclature: number;
  cd_nomenclature: string;
  label: string;
}

interface SelectableSite {
  id: number;
  nom: string;
  type?: string;
  selected: boolean;
  pendingValidation?: boolean;
  accessType?: string;
  accessLabel?: string;
}

/** Représente un organisme (existant ou texte libre) */
interface OrganismeEntry {
  type: 'organisme' | 'text';
  organismeId?: number;
  displayName: string;
}

@Component({
  selector: 'app-plan-create',
  standalone: true,
  imports: [
    CommonModule,
    ReactiveFormsModule,
    FormsModule,
    RouterModule,
    MatFormFieldModule,
    MatInputModule,
    MatButtonModule,
    MatSelectModule,
    MatProgressSpinnerModule,
    MatRadioModule,
    MatDatepickerModule,
    MatNativeDateModule,
    MatTooltipModule,
    MatAutocompleteModule,
    MatIconModule,
    MatDialogModule,
    MatSnackBarModule,
    TranslateModule,
    HeaderComponent,
    ViewScopeToggleComponent,
    SearchBarComponent,
    CheckboxComponent,
    FormFieldComponent,
    TagComponent,
    ChampsAdditionnelsFormComponent,
  ],
  templateUrl: './plan-create.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './plan-create.component.scss'
})
export class PlanCreateComponent implements OnInit {
  @ViewChild('organismeInput') organismeInput!: ElementRef<HTMLInputElement>;

  private readonly elRef = inject(ElementRef);
  private readonly fb = inject(FormBuilder);
  private readonly router = inject(Router);
  private readonly adminService = inject(AdminService);
  private readonly authService = inject(AuthService);
  private readonly champsAdditionnelsService = inject(ChampsAdditionnelsService);

  /**
   * #126 — Champs que l'instance ajoute elle-même au formulaire du plan
   * (l'identifiant du plan dans sa gestion documentaire, par exemple).
   */
  readonly champsAdditionnels = signal<ChampAdditionnel[]>([]);
  @ViewChild(ChampsAdditionnelsFormComponent) private champsAdditionnelsForm?: ChampsAdditionnelsFormComponent;
  private readonly translate = inject(TranslateService);
  private readonly dialog = inject(MatDialog);
  private readonly snackBar = inject(MatSnackBar);

  readonly isSuperAdmin = this.authService.isSuperAdmin;
  readonly isRedacteurPrincipal = this.authService.isRedacteurPrincipal;
  readonly currentUser = this.authService.currentUser;

  form!: FormGroup;
  isLoading = signal(false);
  isLoadingData = signal(true);
  errorMessage = signal<string | null>(null);

  // Nomenclatures
  redacteurTypes = signal<NomenclatureItem[]>([]);

  // Available sites
  availableSites = signal<SelectableSite[]>([]);

  // Selected items
  selectedSiteIds = signal<number[]>([]);

  // Site scope toggle
  siteScope = signal<ViewScope>('mine');
  readonly showSiteScopeToggle = computed(() => this.authService.isAdminOrganisme() || this.isSuperAdmin());

  // Search query
  siteSearchQuery = '';
  private siteSearchSignal = signal('');

  /** Types d'accès correspondant à une relation directe (mes sites) */
  private readonly directAccessTypes = new Set(['referent', 'conservateur', 'membre']);

  // Filtered list (computed) — scope + recherche
  filteredSites = computed(() => {
    let sites = this.availableSites();

    // Filtre par scope
    const scope = this.siteScope();
    if (scope === 'mine') {
      sites = sites.filter(s => s.accessType && this.directAccessTypes.has(s.accessType));
    } else if (scope === 'organisme') {
      // Inclut les sites directs + sites de l'organisme (exclut seulement super_admin sans lien)
      sites = sites.filter(s => s.accessType && s.accessType !== 'super_admin');
    }
    // scope === 'all' → pas de filtre

    const query = this.siteSearchSignal().toLowerCase().trim();
    if (!query) {
      return sites;
    }
    return sites.filter(site =>
      site.nom.toLowerCase().includes(query) ||
      (site.type && site.type.toLowerCase().includes(query))
    );
  });

  // Compteurs par scope pour les libellés du switch (revue design #314)
  mineSitesCount = computed(() =>
    this.availableSites().filter(s => s.accessType && this.directAccessTypes.has(s.accessType)).length
  );
  organismeSitesCount = computed(() =>
    this.availableSites().filter(s => s.accessType && s.accessType !== 'super_admin').length
  );
  allSitesCount = computed(() => this.availableSites().length);

  // Current year for validation
  currentYear = new Date().getFullYear();

  // === Organisme rédacteur (hybrid: organisme + free text) ===
  selectedOrganisme = signal<OrganismeEntry | null>(null);
  organismeCtrl = new FormControl('');
  availableOrganismes = signal<AdminOrganisme[]>([]);
  filteredOrganismes$!: Observable<AdminOrganisme[]>;

  // === Chaîne de versions : contrôle rang + rattachement (fil entre rangs) ===
  /** PG validés/archivés associés aux sites sélectionnés (groupés par site). */
  existingPlansBySite = signal<SitePlansEntry[]>([]);
  /** Mirroir signal du champ `rang` pour alimenter les computeds. */
  private rangSignal = signal<number>(1);
  /** Case « rattacher au plan du rang précédent » (cochée par défaut). */
  linkToParentEnabled = signal(true);
  /** Valeur courante du rang (exposée au template). */
  currentRang = computed(() => this.rangSignal());

  /** Tous les PG validés des sites sélectionnés, dédupliqués par id_pg. */
  allExistingPlans = computed<SitePlanSummary[]>(() => {
    const byId = new Map<number, SitePlanSummary>();
    for (const entry of this.existingPlansBySite()) {
      for (const plan of entry.plans) {
        byId.set(plan.id_pg, plan);
      }
    }
    return [...byId.values()];
  });

  /** PG existants ayant exactement le rang saisi → conflit (avertissement). */
  sameRangConflicts = computed<SitePlanSummary[]>(() => {
    const rang = this.rangSignal();
    return this.allExistingPlans().filter(p => p.rang === rang);
  });

  /**
   * Plan validé du rang précédent à proposer comme parent : rang le plus élevé
   * strictement inférieur au rang saisi (puis version la plus haute).
   */
  suggestedParent = computed<SitePlanSummary | null>(() => {
    const rang = this.rangSignal();
    const lower = this.allExistingPlans().filter(p => p.rang < rang);
    if (lower.length === 0) return null;
    // Rang le plus élevé d'abord ; à rang égal, préférer un plan validé à un
    // brouillon (chaîner à la version « officielle ») ; puis version la plus haute.
    const validated = (p: SitePlanSummary) => (p.statut !== 'draft' ? 1 : 0);
    return [...lower].sort(
      (a, b) =>
        (b.rang - a.rang) ||
        (validated(b) - validated(a)) ||
        (this.versionNum(b.version) - this.versionNum(a.version))
    )[0];
  });

  constructor() {
    // Recharge les PG du/des site(s) dès que la sélection de sites change.
    effect(() => {
      const ids = this.selectedSiteIds();
      this.fetchSitePlans(ids);
    });
  }

  ngOnInit(): void {
    // #126 — sans champ défini (ou en cas d'échec), le formulaire reste tel quel.
    this.champsAdditionnelsService.definitions('plan').subscribe({
      next: champs => this.champsAdditionnels.set(champs),
      error: () => this.champsAdditionnels.set([]),
    });

    // Super admin defaults to 'all' scope to see every site
    if (this.authService.isSuperAdmin()) {
      this.siteScope.set('all');
    }
    // Rédacteur principal defaults to 'all' scope (accès global)
    else if (this.authService.isRedacteurPrincipal()) {
      this.siteScope.set('all');
    }
    // Admin organisme defaults to 'organisme' scope to see all their org's sites
    else if (this.authService.isAdminOrganisme()) {
      this.siteScope.set('organisme');
    }
    this.initForm();
    this.loadData();
    this.setupAutocomplete();

    // Mirroir du champ rang pour les computeds (conflit / parent suggéré)
    const rangCtrl = this.form.get('rang');
    this.rangSignal.set(Number(rangCtrl?.value) || 1);
    rangCtrl?.valueChanges.subscribe(v => this.rangSignal.set(Number(v) || 1));
  }

  /** Charge les PG validés associés aux sites sélectionnés (vide si aucun). */
  private fetchSitePlans(siteIds: number[]): void {
    if (siteIds.length === 0) {
      this.existingPlansBySite.set([]);
      return;
    }
    this.adminService.getPlansForSites(siteIds).subscribe({
      next: (res) => this.existingPlansBySite.set(res.sites || []),
      error: () => this.existingPlansBySite.set([]),
    });
  }

  /** Convertit une version texte en entier pour le tri (fallback 0). */
  private versionNum(version: string): number {
    const n = parseInt(version, 10);
    return Number.isNaN(n) ? 0 : n;
  }

  private initForm(): void {
    this.form = this.fb.group({
      // Champs obligatoires
      nom: ['', [Validators.required, Validators.maxLength(255)]],
      rang: [1, [Validators.required, Validators.min(1)]],
      ct88: [false, Validators.required],
      annee_debut: [this.currentYear, [Validators.required, Validators.min(1900), Validators.max(2100)]],
      annee_fin: [this.currentYear + 5, [Validators.required, Validators.min(1900), Validators.max(2100)]],

      // Champs optionnels
      surface: [null],
      date_avis_csrpn: [null],
      id_redacteur_type: [null],
      redacteurs: [''],
      relecteurs: [''],
      autres_contributeurs: [''],

      // Champs additionnels non affichés
      statut: ['draft'],
      version: ['1', Validators.maxLength(20)],
      commentaire: ['']
    });
  }

  private setupAutocomplete(): void {
    // Autocomplete pour organisme
    this.filteredOrganismes$ = this.organismeCtrl.valueChanges.pipe(
      startWith(''),
      debounceTime(200),
      map(value => this.filterOrganismes(value || ''))
    );
  }

  private filterOrganismes(value: string): AdminOrganisme[] {
    const filterValue = value.toLowerCase().trim();
    if (!filterValue) return this.availableOrganismes().slice(0, 20);

    return this.availableOrganismes().filter(org =>
      org.nom_organisme.toLowerCase().includes(filterValue)
    ).slice(0, 20);
  }

  private loadData(): void {
    this.isLoadingData.set(true);

    // Load redacteur types
    this.adminService.getRedacteurTypes().subscribe({
      next: (types) => this.redacteurTypes.set(types),
      error: () => this.redacteurTypes.set([])
    });

    // Load organismes for autocomplete
    toutesLesPages((p) => this.adminService.getOrganismes(p), {}).subscribe({
      next: (response) => this.availableOrganismes.set(response.results),
      error: () => this.availableOrganismes.set([])
    });

    // Load all accessible sites (backend filters by role, client filters by scope)
    toutesLesPages((p) => this.adminService.getSites(p), {}).subscribe({
      next: (response) => {
        const sites = response.results.map(s => ({
          id: s.id_site,
          nom: s.nom_site,
          type: s.type_site_label,
          selected: false,
          pendingValidation: false,
          accessType: s.current_user_access?.access_type,
          accessLabel: s.current_user_access?.role_label
        }));
        this.availableSites.set(sites);
        this.isLoadingData.set(false);
      },
      error: () => {
        this.availableSites.set([]);
        this.isLoadingData.set(false);
      }
    });
  }

  // ==================== SITES ====================

  toggleSite(siteId: number): void {
    const current = this.selectedSiteIds();
    if (current.includes(siteId)) {
      this.selectedSiteIds.set(current.filter(id => id !== siteId));
    } else {
      this.selectedSiteIds.set([...current, siteId]);
    }
  }

  selectAllSites(): void {
    const allSiteIds = this.filteredSites().map(s => s.id);
    const current = this.selectedSiteIds();
    const newIds = [...new Set([...current, ...allSiteIds])];
    this.selectedSiteIds.set(newIds);
  }

  deselectAllSites(): void {
    const filteredIds = this.filteredSites().map(s => s.id);
    const current = this.selectedSiteIds();
    this.selectedSiteIds.set(current.filter(id => !filteredIds.includes(id)));
  }

  isSiteSelected(siteId: number): boolean {
    return this.selectedSiteIds().includes(siteId);
  }

  getSelectedSitesCount(): number {
    return this.selectedSiteIds().length;
  }

  filterSites(): void {
    this.siteSearchSignal.set(this.siteSearchQuery);
  }

  onSiteScopeChange(scope: ViewScope): void {
    this.siteScope.set(scope);
  }

  /** Ouvre le modal de création de site */
  openCreateSiteModal(): void {
    const dialogRef = this.dialog.open(SiteFormModalComponent, {
      width: '1300px',
      maxWidth: '95vw',
      maxHeight: '90vh',
      disableClose: false,
      data: {
        organismeId: this.currentUser()?.organisme?.id_organisme
      }
    });

    dialogRef.afterClosed().subscribe((result: SiteFormModalResult | undefined) => {
      if (result?.site) {
        // Déterminer le type du site (peut être un objet ou une string)
        let siteType: string | undefined;
        if (typeof result.site.type_site_label === 'string') {
          siteType = result.site.type_site_label;
        } else if (result.site.type_site_label && typeof result.site.type_site_label === 'object') {
          siteType = (result.site.type_site_label as { label?: string }).label;
        } else if (typeof result.site.type_site === 'string') {
          siteType = result.site.type_site;
        }

        // Ajouter le nouveau site à la liste
        const newSite: SelectableSite = {
          id: result.site.id_site,
          nom: result.site.nom_site,
          type: siteType,
          selected: false,
          pendingValidation: result.validationPending || false
        };

        // Ajouter en haut de la liste
        this.availableSites.update(sites => [newSite, ...sites]);

        // Sélectionner automatiquement le nouveau site (même en attente de validation)
        this.selectedSiteIds.update(ids => [...ids, result.site!.id_site]);

        if (result.validationPending) {
          this.snackBar.open(
            this.translate.instant('modals.planForm.messages.sitePendingValidation'),
            this.translate.instant('common.actions.close'),
            { duration: 5000 }
          );
        } else {
          this.snackBar.open(
            this.translate.instant('modals.planForm.messages.siteCreated'),
            this.translate.instant('common.actions.close'),
            { duration: 3000 }
          );
        }
      }
    });
  }

  // ==================== ORGANISME REDACTEUR ====================

  /** Sélectionne un organisme existant */
  selectOrganisme(event: MatAutocompleteSelectedEvent): void {
    const org = event.option.value as AdminOrganisme;
    if (org) {
      this.selectedOrganisme.set({
        type: 'organisme',
        organismeId: org.id_organisme,
        displayName: org.nom_organisme
      });
    }
    this.organismeCtrl.setValue('');
    if (this.organismeInput) {
      this.organismeInput.nativeElement.value = '';
    }
  }

  /** Supprime l'organisme sélectionné */
  clearOrganisme(): void {
    this.selectedOrganisme.set(null);
    this.organismeCtrl.setValue('');
  }

  /**
   * Valide la saisie libre de l'organisme rédacteur quand l'utilisateur appuie sur Entrée
   * sans avoir choisi d'option dans l'autocomplete.
   * Le setTimeout laisse mat-autocomplete traiter d'abord un éventuel (optionSelected) ;
   * si après ce micro-tick aucun organisme existant n'a été retenu, on crée un chip
   * "texte libre" à partir de ce que l'utilisateur a tapé.
   */
  onOrganismeEnter(event: Event): void {
    event.preventDefault();
    const value = (this.organismeCtrl.value || '').toString().trim();
    if (!value) return;
    setTimeout(() => {
      if (this.selectedOrganisme()) return;
      this.selectedOrganisme.set({
        type: 'text',
        displayName: value,
      });
      this.organismeCtrl.setValue('');
      if (this.organismeInput) {
        this.organismeInput.nativeElement.value = '';
      }
    }, 0);
  }

  /** Ouvre le modal de création d'organisme */
  openCreateOrganismeDialog(): void {
    const dialogRef = this.dialog.open(OrganismeFormModalComponent, {
      width: '600px',
      maxWidth: '95vw',
      data: { parentOrganismes: this.availableOrganismes() }
    });

    dialogRef.afterClosed().subscribe((org: any) => {
      if (org?.id_organisme) {
        this.availableOrganismes.update(orgs => [
          ...orgs,
          { id_organisme: org.id_organisme, nom_organisme: org.nom_organisme } as AdminOrganisme
        ]);
        this.selectedOrganisme.set({
          type: 'organisme',
          organismeId: org.id_organisme,
          displayName: org.nom_organisme
        });
      }
    });
  }

  /** Affiche le nom de l'organisme pour l'autocomplete */
  displayOrganismeFn(org: any): string {
    if (!org) return '';
    if (org.freeText) return org.freeText;
    return org.nom_organisme || '';
  }

  // ==================== SOUMISSION ====================

  onSubmit(): void {
    // #126 — les champs additionnels ont leur propre formulaire : contrôlés
    // avec le reste, pour montrer toutes les erreurs d'un coup.
    const champsValides = this.champsAdditionnelsForm?.valide() ?? true;
    if (this.form.invalid || !champsValides) {
      this.form.markAllAsTouched();
      this.scrollToError();
      return;
    }

    // Validation des sites obligatoires
    if (this.selectedSiteIds().length === 0) {
      this.errorMessage.set(this.translate.instant('modals.planForm.validation.sitesRequired'));
      this.scrollToError();
      return;
    }

    this.isLoading.set(true);
    this.errorMessage.set(null);

    const formValue = this.form.value;

    // Formater la date pour l'API (YYYY-MM-DD)
    let dateValidationCspn: string | undefined;
    if (formValue.date_avis_csrpn) {
      // #862 — jour local (toISOString() passait en UTC : la veille en métropole).
      dateValidationCspn = dateLocaleISO(formValue.date_avis_csrpn) ?? undefined;
    }

    // Formater l'organisme rédacteur
    const orgEntry = this.selectedOrganisme();
    let redacteurNom: string | undefined;
    if (orgEntry) {
      redacteurNom = orgEntry.displayName;
    }

    const payload: PlanCreatePayload = {
      // Champs obligatoires
      nom: formValue.nom,
      sites_ids: this.selectedSiteIds(),
      rang: formValue.rang,
      ct88: formValue.ct88,
      annee_debut: formValue.annee_debut,
      annee_fin: formValue.annee_fin,

      // Champs optionnels
      surface: formValue.surface || undefined,
      date_avis_csrpn: dateValidationCspn,
      champs_additionnels: this.champsAdditionnelsForm?.valeursSaisies(),
      id_redacteur_type: formValue.id_redacteur_type || undefined,
      redacteur_nom: redacteurNom,
      redacteurs: formValue.redacteurs || undefined,
      relecteurs: formValue.relecteurs || undefined,
      autres_contributeurs: formValue.autres_contributeurs || undefined,

      // Champs additionnels
      statut: formValue.statut,
      version: formValue.version || undefined,
      commentaire: formValue.commentaire || undefined,
      organismes_redacteurs_ids: orgEntry?.organismeId
        ? [orgEntry.organismeId]
        : [],

      // Rattachement à la chaîne de versions (fil entre rangs) si confirmé
      plan_parent_id: this.linkToParentEnabled() && this.suggestedParent()
        ? this.suggestedParent()!.id_pg
        : undefined
    };

    this.adminService.createPlan(payload).subscribe({
      next: (plan) => {
        this.isLoading.set(false);
        this.router.navigate(['/plans', plan.slug]);
      },
      error: (error: Error) => {
        this.isLoading.set(false);
        this.errorMessage.set(error.message);
        this.scrollToError();
      }
    });
  }

  private scrollToError(): void {
    setTimeout(() => {
      const banner = this.elRef.nativeElement.querySelector('.error-banner');
      if (banner) {
        banner.scrollIntoView({ behavior: 'smooth', block: 'center' });
        return;
      }
      // Cherche le premier champ invalide : input/textarea natif (dans app-form-field) ou mat-form-field
      const invalidNative = this.elRef.nativeElement.querySelector('input.ng-invalid, textarea.ng-invalid, mat-form-field.ng-invalid');
      invalidNative?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    });
  }

  onCancel(): void {
    this.router.navigate(['/plans']);
  }
}
