import { Component, computed, inject, signal, ChangeDetectionStrategy } from '@angular/core';

import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSelectModule } from '@angular/material/select';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

import { HttpErrorResponse } from '@angular/common/http';

import { AuthService } from '../../core/services/auth.service';
import { AdminService } from '../../core/services/admin.service';
import {
  AdminPlan,
  PlanStatut,
  PlanVersionChainItem,
  ArborescenceImportReport,
  ArborescenceImportIssue,
  ImportSheet,
  ImportMode,
  AppariementTypeActionImport,
} from '../../core/models/admin.model';
import {
  NomenclatureGroup,
  NomenclatureOption,
  buildNomenclatureGroups,
} from '../../shared/utils/nomenclature-autocomplete.utils';
import { HeaderComponent } from '../../shared/components/header/header.component';
import { PlanSidebarComponent } from './shared/plan-sidebar/plan-sidebar.component';
import { ImportGridComponent } from './import-grid/import-grid.component';
import { ouvrirSiSuppressionRefusee } from '../../shared/components/modals/suppression-refusee-dialog/suppression-refusee-dialog.component';
import { ImportMappingComponent } from './import-mapping/import-mapping.component';
import { AccordionComponent } from '../../shared/components/accordion/accordion.component';
import { TagComponent } from '../../shared/components/tag/tag.component';
import { TagAppearance, getPlanStatusTag } from '../../shared/utils/tag-icons';
import {
  ConfirmDialogComponent,
  ConfirmDialogData,
} from '../../shared/components/confirm-dialog/confirm-dialog.component';

/**
 * #348 — Page « Paramètres du plan de gestion ».
 *
 * Gestion avancée : suppression de la VERSION AFFICHÉE (pour éviter les
 * suppressions de versions par erreur, on n'agit que sur le plan courant).
 * Supprimer une version mi-parcours annule de fait l'évaluation à mi-parcours.
 * Accessible uniquement au référent du plan, admin organisme et super admin.
 */
@Component({
  selector: 'app-plan-settings',
  standalone: true,
  imports: [
    RouterLink,
    MatButtonModule,
    MatProgressSpinnerModule,
    MatDialogModule,
    MatTooltipModule,
    MatFormFieldModule,
    MatSelectModule,
    TranslateModule,
    HeaderComponent,
    PlanSidebarComponent,
    ImportGridComponent,
    ImportMappingComponent,
    AccordionComponent,
    TagComponent
],
  templateUrl: './plan-settings.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './plan-settings.component.scss',
})
export class PlanSettingsComponent {
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly authService = inject(AuthService);
  private readonly adminService = inject(AdminService);
  private readonly dialog = inject(MatDialog);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);

  readonly slug = signal<string>(this.route.snapshot.paramMap.get('slug') ?? '');
  readonly plan = signal<AdminPlan | null>(null);
  readonly isLoading = signal(true);
  readonly errorMessage = signal<string | null>(null);
  readonly deleting = signal(false);

  /** Versions de la chaîne, triées (rang puis version) — affichées en contexte. */
  readonly versions = computed<PlanVersionChainItem[]>(() => {
    const chain = this.plan()?.version_chain ?? [];
    return [...chain].sort((a, b) => {
      const ra = a.rang ?? 0;
      const rb = b.rang ?? 0;
      if (ra !== rb) return ra - rb;
      return (parseInt(a.version, 10) || 0) - (parseInt(b.version, 10) || 0);
    });
  });

  /** Seuls référent du plan, admin_og et super_admin accèdent aux paramètres. */
  readonly canManage = computed<boolean>(() => {
    if (
      this.authService.isSuperAdmin() ||
      this.authService.isRedacteurPrincipal() ||
      this.authService.isAdminOrganisme()
    ) {
      return true;
    }
    const p = this.plan();
    const currentUser = this.authService.currentUser();
    if (!p || !currentUser) return false;
    return p.referents?.some(r => r.id_role === currentUser.id) || false;
  });

  /**
   * Une version validée ou archivée est l'historique du plan : elle s'archive,
   * elle ne se supprime pas (seul un super admin garde la main, pour réparer
   * une erreur). Même règle que le serveur (409 `version_non_brouillon`).
   */
  readonly canDeleteVersion = computed<boolean>(() =>
    this.plan()?.statut === 'draft' || this.authService.isSuperAdmin());

  constructor() {
    this.loadPlan();
  }

  private loadPlan(): void {
    const slug = this.slug();
    if (!slug) {
      this.errorMessage.set(this.translate.instant('plans.settings.deleteError'));
      this.isLoading.set(false);
      return;
    }
    this.isLoading.set(true);
    this.adminService.getPlanBySlug(slug).subscribe({
      next: plan => {
        this.plan.set(plan);
        this.isLoading.set(false);
        // Contenu existant (pour proposer ajout / remplacement).
        if (plan.statut === 'draft') {
          this.adminService.getArborescenceExistingSummary(plan.id_pg).subscribe({
            next: summary => this.existingSummary.set(summary),
          });
        }
      },
      error: err => {
        this.errorMessage.set(err?.message || this.translate.instant('plans.settings.deleteError'));
        this.isLoading.set(false);
      },
    });
  }

  /**
   * Apparence du tag de statut (variante + icône), issue de la source de
   * vérité unique `shared/utils/tag-icons.ts` (Figma « 🧩 Tags »).
   */
  statusTag(statut: PlanStatut): TagAppearance {
    return getPlanStatusTag(statut);
  }

  /** Confirme et supprime la version actuellement affichée. */
  confirmDeleteCurrent(): void {
    const p = this.plan();
    if (!p) return;
    const data: ConfirmDialogData = {
      title: this.translate.instant('plans.settings.deleteVersionConfirmTitle'),
      message: this.translate.instant('plans.settings.deleteVersionConfirmMessage', {
        name: p.nom,
        version: p.version ?? '1',
      }),
      confirmText: this.translate.instant('plans.settings.deleteVersion'),
      cancelText: this.translate.instant('common.actions.cancel'),
      confirmColor: 'warn',
    };
    const dialogRef = this.dialog.open(ConfirmDialogComponent, { width: '520px', data });
    dialogRef.afterClosed().subscribe(confirmed => {
      if (confirmed) this.deleteCurrent();
    });
  }

  private deleteCurrent(): void {
    const p = this.plan();
    if (!p) return;
    this.deleting.set(true);

    this.adminService.deletePlanVersion(p.id_pg).subscribe({
      next: () => {
        this.deleting.set(false);
        this.snackBar.open(
          this.translate.instant('plans.settings.deleteSuccess'),
          this.translate.instant('common.actions.close'),
          { duration: 4000 },
        );
        // La version affichée a été supprimée : retour à la liste des plans.
        this.router.navigate(['/plans']);
      },
      error: err => {
        this.deleting.set(false);
        const detail = err?.message || this.translate.instant('plans.settings.deleteError');
        this.snackBar.open(detail, this.translate.instant('common.actions.close'), { duration: 5000 });
      },
    });
  }

  // -------------------------------------------------------------------------
  // Import / export de l'arborescence (V1, sans IA)
  // -------------------------------------------------------------------------

  readonly downloading = signal(false);
  readonly downloadingExample = signal(false);
  readonly importFile = signal<File | null>(null);
  readonly importReport = signal<ArborescenceImportReport | null>(null);
  readonly importValidating = signal(false);
  readonly importing = signal(false);

  /** Correction interactive (#9). */
  readonly importSchema = signal<ImportSheet[]>([]);
  readonly showGrid = signal(false);

  /** Import depuis un autre fichier Excel via mapping (#10). */
  readonly showMapping = signal(false);

  /** Contenu existant du plan + mode d'import (ajout / remplacement). */
  readonly existingSummary = signal<Record<string, number> | null>(null);
  readonly hasExistingContent = computed<boolean>(
    () => (this.existingSummary()?.['enjeux'] ?? 0) > 0,
  );
  readonly importMode = signal<'add' | 'replace'>('add');
  /** Mode effectif : create si le plan est vide, sinon le choix de l'utilisateur. */
  readonly effectiveMode = computed<ImportMode>(() =>
    this.hasExistingContent() ? this.importMode() : 'create',
  );

  /** L'import n'est possible que sur un plan en brouillon. */
  readonly isDraft = computed<boolean>(() => this.plan()?.statut === 'draft');

  /** Anomalies bloquantes du dernier rapport de validation. */
  readonly importErrors = computed<ArborescenceImportIssue[]>(
    () => this.importReport()?.issues.filter(i => i.level === 'error') ?? [],
  );

  /** Avertissements (non bloquants) du dernier rapport de validation. */
  readonly importWarnings = computed<ArborescenceImportIssue[]>(
    () => this.importReport()?.issues.filter(i => i.level === 'warning') ?? [],
  );

  /** Télécharge le classeur vierge à remplir puis importer.
   *  Les exports du contenu du plan sont sur la page dédiée (#617). */
  downloadTemplate(): void {
    const p = this.plan();
    if (!p) return;
    this.downloading.set(true);
    this.adminService.downloadArborescenceTemplate(p.id_pg, true).subscribe({
      next: blob => {
        this.downloading.set(false);
        this.triggerBlobDownload(blob, 'arborescence-modele.xlsx');
      },
      error: err => {
        this.downloading.set(false);
        const detail = err?.message || this.translate.instant('plans.import.downloadError');
        this.snackBar.open(detail, this.translate.instant('common.actions.close'), { duration: 5000 });
      },
    });
  }

  /** Télécharge l'exemple d'arborescence complet (indépendant du plan). */
  downloadExample(): void {
    this.downloadingExample.set(true);
    this.adminService.downloadArborescenceExample().subscribe({
      next: blob => {
        this.downloadingExample.set(false);
        this.triggerBlobDownload(blob, 'exemple-arborescence-plan-de-gestion.xlsx');
      },
      error: err => {
        this.downloadingExample.set(false);
        const detail = err?.message || this.translate.instant('plans.import.downloadError');
        this.snackBar.open(detail, this.translate.instant('common.actions.close'), { duration: 5000 });
      },
    });
  }

  /** Fichier choisi : on lance immédiatement une validation (dry-run). */
  onImportFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0] ?? null;
    this.importReport.set(null);
    this.importFile.set(file);
    if (file) {
      this.validateImport(file);
    }
  }

  /** Re-valide le fichier courant (ex. après changement de mode add/replace). */
  revalidateCurrentFile(): void {
    const file = this.importFile();
    if (file) this.validateImport(file);
  }

  private validateImport(file: File): void {
    const p = this.plan();
    if (!p) return;
    this.importValidating.set(true);
    this.adminService.validateArborescenceImport(p.id_pg, file, this.effectiveMode()).subscribe({
      next: report => {
        this.importValidating.set(false);
        this.importReport.set(report);
      },
      error: err => {
        this.importValidating.set(false);
        const detail = err?.message || this.translate.instant('plans.import.validateError');
        this.snackBar.open(detail, this.translate.instant('common.actions.close'), { duration: 5000 });
      },
    });
  }

  /** Annule la sélection de fichier. */
  clearImport(): void {
    this.importFile.set(null);
    this.importReport.set(null);
  }

  /** Exécute l'import. En mode remplacement, exige une confirmation forte. */
  runImport(): void {
    const p = this.plan();
    const file = this.importFile();
    const report = this.importReport();
    if (!p || !file || !report?.can_import) return;

    if (this.effectiveMode() === 'replace') {
      const s = this.existingSummary() ?? {};
      const data: ConfirmDialogData = {
        title: this.translate.instant('plans.import.replace.confirmTitle'),
        message: this.translate.instant('plans.import.replace.confirmMessage', {
          enjeux: s['enjeux'] ?? 0,
          indicateurs: s['indicateurs'] ?? 0,
          operations: s['operations'] ?? 0,
        }),
        confirmText: this.translate.instant('plans.import.replace.confirmButton'),
        cancelText: this.translate.instant('common.actions.cancel'),
        confirmColor: 'warn',
      };
      this.dialog
        .open(ConfirmDialogComponent, { width: '560px', data })
        .afterClosed()
        .subscribe(confirmed => {
          if (confirmed) this._doImport(p, file);
        });
      return;
    }
    this._doImport(p, file);
  }

  private _doImport(p: AdminPlan, file: File): void {
    this.importing.set(true);
    this.adminService.importArborescence(p.id_pg, file, this.effectiveMode()).subscribe({
      next: result => {
        this.importing.set(false);
        this.snackBar.open(
          this.translate.instant('plans.import.importSuccess', { total: result.total }),
          this.translate.instant('common.actions.close'),
          { duration: 5000 },
        );
        // L'arborescence a été créée : diriger vers la page des enjeux.
        this.router.navigate(['/plans', p.slug, 'enjeux']);
      },
      error: (err: HttpErrorResponse) => {
        this.importing.set(false);
        // #907 — 409 : le remplacement ferait disparaître du suivi saisi.
        if (ouvrirSiSuppressionRefusee(this.dialog, err)) return;
        // 400 = échec de validation : le corps porte le rapport.
        const body = err?.error as ArborescenceImportReport | { error?: string } | undefined;
        if (body && 'issues' in body) {
          this.importReport.set(body);
        }
        const detail =
          (body && 'error' in body && body.error) ||
          this.translate.instant('plans.import.importError');
        this.snackBar.open(detail, this.translate.instant('common.actions.close'), { duration: 5000 });
      },
    });
  }

  /** Ouvre la grille de correction interactive (#9). Charge le schéma au besoin. */
  openGrid(): void {
    if (!this.importReport()?.data) return;
    if (this.importSchema().length) {
      this.showGrid.set(true);
      return;
    }
    this.adminService.getImportSchema().subscribe({
      next: res => {
        this.importSchema.set(res.sheets);
        this.showGrid.set(true);
      },
      error: () => {
        this.snackBar.open(
          this.translate.instant('plans.import.validateError'),
          this.translate.instant('common.actions.close'),
          { duration: 5000 },
        );
      },
    });
  }

  onGridImported(total: number): void {
    const p = this.plan();
    this.showGrid.set(false);
    this.snackBar.open(
      this.translate.instant('plans.import.importSuccess', { total }),
      this.translate.instant('common.actions.close'),
      { duration: 5000 },
    );
    if (p) this.router.navigate(['/plans', p.slug, 'enjeux']);
  }

  onGridCancelled(): void {
    this.showGrid.set(false);
  }

  onMappingImported(total: number): void {
    const p = this.plan();
    this.showMapping.set(false);
    this.snackBar.open(
      this.translate.instant('plans.import.importSuccess', { total }),
      this.translate.instant('common.actions.close'),
      { duration: 5000 },
    );
    if (p) this.router.navigate(['/plans', p.slug, 'enjeux']);
  }

  private triggerBlobDownload(blob: Blob, filename: string): void {
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    link.click();
    URL.revokeObjectURL(url);
  }

  // -------------------------------------------------------------------------
  // Module 2 : import des actions
  // -------------------------------------------------------------------------

  readonly downloadingActions = signal(false);
  readonly downloadingActionsExample = signal(false);
  readonly actionsFile = signal<File | null>(null);
  readonly actionsReport = signal<ArborescenceImportReport | null>(null);

  // ---- #770 — Correspondance avec Gestref (référentiel de la structure) ----
  /** Types Gestref proposés, chargés à la 1re correspondance à faire. */
  readonly typesGestref = signal<NomenclatureOption[]>([]);
  readonly typesGestrefGroupes = computed<NomenclatureGroup[]>(
    () => buildNomenclatureGroups(this.typesGestref(), ''),
  );
  /** Choix de l'étape « Correspondance » : {type de la structure: id Gestref}. */
  readonly appariementsChoisis = signal<Record<string, number | null>>({});
  readonly appariements = computed<AppariementTypeActionImport[]>(
    () => this.actionsReport()?.appariements ?? [],
  );
  /** Tous les types de la structure ont un équivalent Gestref choisi. */
  readonly appariementsComplets = computed(() =>
    this.appariements().every(a => this.appariementsChoisis()[a.valeur] != null),
  );
  /** Des choix diffèrent de ceux que le rapport affiché a pris en compte. */
  readonly appariementsModifies = computed(() =>
    this.appariements().some(a => (this.appariementsChoisis()[a.valeur] ?? null) !== a.id_type_action),
  );
  readonly actionsValidating = signal(false);
  readonly actionsImporting = signal(false);

  readonly actionsErrors = computed<ArborescenceImportIssue[]>(
    () => this.actionsReport()?.issues.filter(i => i.level === 'error') ?? [],
  );
  readonly actionsWarnings = computed<ArborescenceImportIssue[]>(
    () => this.actionsReport()?.issues.filter(i => i.level === 'warning') ?? [],
  );

  /** Télécharge le classeur d'actions (indicateurs du plan pré-remplis). */
  downloadActionsTemplate(): void {
    const p = this.plan();
    if (!p) return;
    this.downloadingActions.set(true);
    this.adminService.downloadActionsTemplate(p.id_pg).subscribe({
      next: blob => {
        this.downloadingActions.set(false);
        this.triggerBlobDownload(blob, `actions-${p.slug || `plan-${p.id_pg}`}.xlsx`);
      },
      error: err => {
        this.downloadingActions.set(false);
        const detail = err?.message || this.translate.instant('plans.import.downloadError');
        this.snackBar.open(detail, this.translate.instant('common.actions.close'), { duration: 5000 });
      },
    });
  }

  /** Télécharge l'exemple d'actions complet (indépendant du plan). */
  downloadActionsExample(): void {
    this.downloadingActionsExample.set(true);
    this.adminService.downloadActionsExample().subscribe({
      next: blob => {
        this.downloadingActionsExample.set(false);
        this.triggerBlobDownload(blob, 'exemple-actions-plan-de-gestion.xlsx');
      },
      error: err => {
        this.downloadingActionsExample.set(false);
        const detail = err?.message || this.translate.instant('plans.import.downloadError');
        this.snackBar.open(detail, this.translate.instant('common.actions.close'), { duration: 5000 });
      },
    });
  }

  onActionsFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0] ?? null;
    this.actionsReport.set(null);
    this.appariementsChoisis.set({});
    this.actionsFile.set(file);
    if (file) {
      this.validateActionsImport(file);
    }
  }

  private validateActionsImport(file: File): void {
    const p = this.plan();
    if (!p) return;
    this.actionsValidating.set(true);
    this.adminService.validateActionsImport(p.id_pg, file, this.appariementsEnvoyes()).subscribe({
      next: report => {
        this.actionsValidating.set(false);
        this.actionsReport.set(report);
        this.preparerAppariements(report);
      },
      error: err => {
        this.actionsValidating.set(false);
        const detail = err?.message || this.translate.instant('plans.import.validateError');
        this.snackBar.open(detail, this.translate.instant('common.actions.close'), { duration: 5000 });
      },
    });
  }

  clearActionsImport(): void {
    this.actionsFile.set(null);
    this.actionsReport.set(null);
    this.appariementsChoisis.set({});
  }

  /** #770 — reprend les choix du rapport (saisis ou gardés pour l'organisme). */
  private preparerAppariements(report: ArborescenceImportReport): void {
    const liste = report.appariements ?? [];
    if (!liste.length) return;
    const choix = { ...this.appariementsChoisis() };
    for (const a of liste) {
      if (choix[a.valeur] == null) choix[a.valeur] = a.id_type_action;
    }
    this.appariementsChoisis.set(choix);
    if (!this.typesGestref().length) {
      this.adminService.getNomenclaturesByType('TYPE_ACTION').subscribe({
        next: options => this.typesGestref.set(options),
        error: () => this.typesGestref.set([]),
      });
    }
  }

  choisirAppariement(valeur: string, idType: number | null): void {
    this.appariementsChoisis.update(c => ({ ...c, [valeur]: idType }));
  }

  /** Revalide le classeur avec les correspondances choisies. */
  appliquerAppariements(): void {
    const file = this.actionsFile();
    if (file) this.validateActionsImport(file);
  }

  private appariementsEnvoyes(): Record<string, number> {
    const envoyes: Record<string, number> = {};
    for (const [valeur, id] of Object.entries(this.appariementsChoisis())) {
      if (id != null) envoyes[valeur] = id;
    }
    return envoyes;
  }

  runActionsImport(): void {
    const p = this.plan();
    const file = this.actionsFile();
    const report = this.actionsReport();
    if (!p || !file || !report?.can_import) return;
    this.actionsImporting.set(true);
    this.adminService.importActions(p.id_pg, file, this.appariementsEnvoyes()).subscribe({
      next: result => {
        this.actionsImporting.set(false);
        this.snackBar.open(
          this.translate.instant('plans.import.actionsImportSuccess', { total: result.total }),
          this.translate.instant('common.actions.close'),
          { duration: 5000 },
        );
        this.router.navigate(['/plans', p.slug, 'enjeux']);
      },
      error: (err: HttpErrorResponse) => {
        this.actionsImporting.set(false);
        const body = err?.error as ArborescenceImportReport | { error?: string } | undefined;
        if (body && 'issues' in body) {
          this.actionsReport.set(body);
        }
        const detail =
          (body && 'error' in body && body.error) ||
          this.translate.instant('plans.import.importError');
        this.snackBar.open(detail, this.translate.instant('common.actions.close'), { duration: 5000 });
      },
    });
  }
}
