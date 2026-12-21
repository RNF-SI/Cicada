/**
 * Composant d'administration des modules externes Docker et des accès sur demande.
 * Accessible uniquement au super_admin.
 */
import {
  Component,
  OnInit,
  computed,
  inject,
  signal,
  ChangeDetectionStrategy,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterModule } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatTabsModule } from '@angular/material/tabs';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { Subject, catchError, debounceTime, of, switchMap } from 'rxjs';

import { AdminService } from '../../../core/services/admin.service';
import { ValidationService } from '../../../core/services/validation.service';
import { ModuleService } from '../../../core/services/module.service';
import { AdminUser } from '../../../core/models/admin.model';
import { ValidationRequestListItem } from '../../../core/models/notification.model';
import { CatalogModule, DockerLocalImage, DockerStatus, Module } from '../../../core/models/module.model';
import { CheckboxComponent } from '../../../shared/components/checkbox/checkbox.component';
import {
  ConfirmDialogComponent,
  ConfirmDialogOptionResult,
} from '../../../shared/components/confirm-dialog/confirm-dialog.component';
import { SearchBarComponent } from '../../../shared/components/search-bar/search-bar.component';
import { TagComponent } from '../../../shared/components/tag/tag.component';
import { messageErreur } from '../../../shared/utils/erreur-api';
import { getModuleContainerStatusTag } from '../../../shared/utils/tag-icons';
import { toutesLesPages } from '../../../shared/utils/toutes-les-pages';
import { DockerModulesPanelComponent } from './docker-modules-panel.component';
import { ModuleLogsDialogComponent } from './module-logs-dialog.component';
import { AllowedRegistriesDialogComponent } from './allowed-registries-dialog.component';

interface UserWithModuleAccess {
  user: AdminUser;
  hasAccess: boolean;
  pendingRequest: boolean;
}

export interface ModuleAvailableUpdate {
  version: string;
  image_ref: string;
  pull: boolean;
}

@Component({
  selector: 'app-admin-modules',
  standalone: true,
  imports: [
    CommonModule,
    RouterModule,
    MatButtonModule,
    MatDialogModule,
    MatProgressSpinnerModule,
    MatSnackBarModule,
    MatTabsModule,
    MatTooltipModule,
    TranslateModule,
    CheckboxComponent,
    SearchBarComponent,
    TagComponent,
    DockerModulesPanelComponent,
  ],
  templateUrl: './admin-modules.component.html',
  styleUrl: './admin-modules.component.scss',
  changeDetection: ChangeDetectionStrategy.Eager,
})
export class AdminModulesComponent implements OnInit {
  private readonly adminService = inject(AdminService);
  private readonly validationService = inject(ValidationService);
  private readonly moduleService = inject(ModuleService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);
  private readonly dialog = inject(MatDialog);

  // Onglet actif (0 = Modules installés, 1 = Installer un module, 2 = Accès & demandes)
  readonly activeTabIndex = signal(0);

  // État Docker et modules installés
  readonly dockerLoading = signal(false);
  readonly dockerStatus = signal<DockerStatus | null>(null);
  readonly localImages = signal<DockerLocalImage[]>([]);
  readonly catalogModules = signal<CatalogModule[]>([]);
  readonly allModules = signal<Module[]>([]);
  readonly busyModuleId = signal<number | null>(null);
  readonly togglingAccessId = signal<number | null>(null);
  readonly registriesVersion = signal(0);

  readonly dockerModules = computed(() =>
    this.allModules().filter((m) => m.module_type === 'docker')
  );

  readonly catalogByCode = computed(
    () => new Map(this.catalogModules().map((m) => [m.code, m]))
  );

  readonly installedCodes = computed(
    () => new Set(this.allModules().map((m) => m.code))
  );

  // Modules sur demande et validations
  readonly loadingRequests = signal(false);
  readonly processingRequest = signal<number | null>(null);
  readonly allRequests = signal<ValidationRequestListItem[]>([]);
  readonly allUsers = signal<AdminUser[]>([]);
  readonly availableModules = signal<Module[]>([]);
  readonly modulesLoading = signal(false);

  // Panneau « Gérer les accès » d'un module sélectionné
  readonly selectedModule = signal<Module | null>(null);
  readonly userSearchQuery = signal('');
  readonly searchResults = signal<UserWithModuleAccess[]>([]);
  readonly searchingUsers = signal(false);
  readonly grantingAccess = signal(false);

  private readonly searchSubject = new Subject<string>();

  readonly pendingModuleRequests = computed(() =>
    this.allRequests().filter(
      (r) => r.request_type === 'module_access' && r.status === 'pending'
    )
  );

  ngOnInit(): void {
    this.chargerEtatDockerEtModules();
    this.loadRequests();
    this.loadAllUsers();
    this.loadModulesRequiringAccess();
    this.setupUserSearch();
  }

  onTabChange(index: number): void {
    this.activeTabIndex.set(index);
  }

  allerAInstallation(): void {
    this.activeTabIndex.set(1);
  }

  ouvrirAccesPourModule(mod: Module): void {
    this.selectedModule.set(mod);
    this.userSearchQuery.set('');
    this.searchResults.set([]);
    this.activeTabIndex.set(2);
  }

  chargerEtatDockerEtModules(refreshCatalog = false): void {
    this.dockerLoading.set(true);
    this.moduleService.getDockerStatus().subscribe({
      next: (status) => {
        this.dockerStatus.set(status);
        if (status.available) {
          this.chargerImagesLocales();
        } else {
          this.localImages.set([]);
        }
      },
      error: (err) => {
        this.dockerStatus.set({
          available: false,
          docker_version: '',
          api_version: '',
          message: messageErreur(
            err,
            this.translate.instant('admin.modules.docker.messages.loadError')
          ),
        });
      },
    });

    this.moduleService.getModuleCatalog(refreshCatalog).subscribe({
      next: (res) => {
        this.catalogModules.set(res.enabled ? res.modules || [] : []);
      },
      error: () => {
        // Instance hors-ligne ou catalogue indisponible : on ne bloque pas l'affichage des modules installés
      },
    });

    this.moduleService.getAllModules().subscribe({
      next: (modules) => {
        this.allModules.set(modules);
        this.dockerLoading.set(false);
      },
      error: () => {
        this.dockerLoading.set(false);
      },
    });
  }

  private chargerImagesLocales(): void {
    this.moduleService.getLocalDockerImages().subscribe({
      next: (images) => this.localImages.set(images),
      error: () => this.localImages.set([]),
    });
  }

  onModuleInstalled(_created: Module): void {
    this.chargerEtatDockerEtModules();
    this.loadModulesRequiringAccess();
    this.activeTabIndex.set(0);
  }

  onModuleUpdated(_updated: Module): void {
    this.chargerEtatDockerEtModules();
    this.loadModulesRequiringAccess();
  }

  onLocalImagesChanged(): void {
    this.chargerImagesLocales();
  }

  basculerAccesSurDemande(mod: Module, requiresAccess: boolean): void {
    if (this.togglingAccessId() === mod.id || mod.requires_access === requiresAccess) {
      return;
    }

    this.togglingAccessId.set(mod.id);
    this.moduleService.updateModule(mod.id, { requires_access: requiresAccess }).subscribe({
      next: () => {
        this.togglingAccessId.set(null);
        this.allModules.update((list) =>
          list.map((item) =>
            item.id === mod.id ? { ...item, requires_access: requiresAccess } : item
          )
        );
        if (!requiresAccess && this.selectedModule()?.code === mod.code) {
          this.closeGrantAccessSection();
        }
        this.loadModulesRequiringAccess();
        this.moduleService.refreshAccessibleModules();
        const key = requiresAccess
          ? 'admin.modules.messages.accessModeRestricted'
          : 'admin.modules.messages.accessModeOpen';
        this.snackBar.open(
          this.translate.instant(key, { name: mod.name }),
          this.translate.instant('common.actions.close'),
          { duration: 3000 }
        );
      },
      error: (err) => {
        this.togglingAccessId.set(null);
        this.snackBar.open(
          messageErreur(err, this.translate.instant('admin.modules.messages.accessModeError')),
          this.translate.instant('common.actions.close'),
          { duration: 4000 }
        );
        this.chargerEtatDockerEtModules();
      },
    });
  }

  demarrer(mod: Module): void {
    this.busyModuleId.set(mod.id);
    this.moduleService.startDockerModule(mod.id).subscribe({
      next: () => {
        this.busyModuleId.set(null);
        this.snackBar.open(
          this.translate.instant('admin.modules.docker.messages.startSuccess'),
          '',
          { duration: 2500 }
        );
        this.chargerEtatDockerEtModules();
      },
      error: (err) => {
        this.busyModuleId.set(null);
        this.snackBar.open(
          messageErreur(err, this.translate.instant('admin.modules.docker.messages.startError')),
          '',
          { duration: 4000 }
        );
        this.chargerEtatDockerEtModules();
      },
    });
  }

  arreter(mod: Module): void {
    this.busyModuleId.set(mod.id);
    this.moduleService.stopDockerModule(mod.id).subscribe({
      next: () => {
        this.busyModuleId.set(null);
        this.snackBar.open(
          this.translate.instant('admin.modules.docker.messages.stopSuccess'),
          '',
          { duration: 2500 }
        );
        this.chargerEtatDockerEtModules();
      },
      error: (err) => {
        this.busyModuleId.set(null);
        this.snackBar.open(
          messageErreur(err, this.translate.instant('admin.modules.docker.messages.stopError')),
          '',
          { duration: 4000 }
        );
      },
    });
  }

  ouvrirJournaux(mod: Module): void {
    this.dialog.open(ModuleLogsDialogComponent, {
      width: '1300px',
      maxWidth: '95vw',
      maxHeight: '90vh',
      data: { module: mod },
    });
  }

  ouvrirOrganisationsAutorisees(): void {
    const ref = this.dialog.open(AllowedRegistriesDialogComponent, {
      width: '680px',
      maxWidth: '95vw',
      maxHeight: '90vh',
    });

    ref.afterClosed().subscribe((changed) => {
      if (changed) {
        this.registriesVersion.update((v) => v + 1);
        this.chargerEtatDockerEtModules();
      }
    });
  }

  private comparerSemver(a: string, b: string): number | null {
    const parse = (raw: string) => {
      const clean = (raw || '').trim().replace(/^v/i, '').split('+')[0];
      const [base, prerel = ''] = clean.split('-', 2);
      const parts = base.split('.');
      if (!parts.length || !parts.every((p) => /^\d+$/.test(p))) return null;
      const nums = parts.map((p) => Number(p));
      while (nums.length < 3) nums.push(0);
      return { nums, stable: prerel ? 0 : 1, prerel };
    };
    const pa = parse(a);
    const pb = parse(b);
    if (!pa || !pb) return null;
    const len = Math.max(pa.nums.length, pb.nums.length);
    for (let i = 0; i < len; i++) {
      const diff = (pa.nums[i] ?? 0) - (pb.nums[i] ?? 0);
      if (diff !== 0) return diff;
    }
    if (pa.stable !== pb.stable) return pa.stable - pb.stable;
    return pa.prerel.localeCompare(pb.prerel);
  }

  /**
   * Détecte si une version plus récente est disponible pour un module installé
   * (depuis le catalogue distant GHCR ou une image locale plus récente déjà chargée).
   */
  miseAJourDisponible(mod: Module): ModuleAvailableUpdate | null {
    let best: ModuleAvailableUpdate | null = null;
    const currentVer = mod.module_version || '0.0.0';

    const catMod = this.catalogByCode().get(mod.code);
    if (catMod) {
      const cmp = this.comparerSemver(catMod.version, currentVer);
      if (catMod.update_available || (cmp !== null && cmp > 0)) {
        best = {
          version: catMod.version,
          image_ref: catMod.image_ref,
          pull: true,
        };
      }
    }

    for (const img of this.localImages()) {
      if (img.code !== mod.code || img.in_use || img.image_ref === mod.image_ref) {
        continue;
      }
      const cmpInstalled = this.comparerSemver(img.version, currentVer);
      if (cmpInstalled === null || cmpInstalled <= 0) {
        continue;
      }
      if (!best) {
        best = { version: img.version, image_ref: img.image_ref, pull: false };
      } else {
        const cmpBest = this.comparerSemver(img.version, best.version);
        if (cmpBest !== null && cmpBest > 0) {
          best = { version: img.version, image_ref: img.image_ref, pull: false };
        }
      }
    }

    return best;
  }

  mettreAJour(mod: Module): void {
    const available = this.miseAJourDisponible(mod);
    const targetImageRef = available?.image_ref || mod.image_ref || '';
    const doPull = available
      ? available.pull
      : mod.image_source === 'ghcr' || mod.image_source === 'url';

    const ref = this.dialog.open(ConfirmDialogComponent, {
      width: '560px',
      maxWidth: '95vw',
      data: {
        title: this.translate.instant('admin.modules.docker.updateConfirm.title'),
        message: this.translate.instant('admin.modules.docker.updateConfirm.message', {
          name: mod.name,
          image: targetImageRef || mod.code,
        }),
        warningText: this.translate.instant('admin.modules.docker.updateConfirm.warning'),
        confirmText: this.translate.instant('admin.modules.docker.updateConfirm.confirm'),
      },
    });

    ref.afterClosed().subscribe((confirmed) => {
      if (!confirmed) return;
      this.busyModuleId.set(mod.id);
      this.moduleService.updateDockerModule(mod.id, { image_ref: targetImageRef, pull: doPull }).subscribe({
        next: (updated) => {
          this.busyModuleId.set(null);
          this.snackBar.open(
            this.translate.instant('admin.modules.docker.messages.updateSuccess', {
              name: updated.name,
              version: updated.module_version || available?.version || '0.1.0',
            }),
            '',
            { duration: 3500 }
          );
          this.chargerEtatDockerEtModules();
          this.moduleService.refreshAccessibleModules();
        },
        error: (err) => {
          this.busyModuleId.set(null);
          this.snackBar.open(
            messageErreur(err, this.translate.instant('admin.modules.docker.messages.updateError')),
            '',
            { duration: 4000 }
          );
          this.chargerEtatDockerEtModules();
        },
      });
    });
  }

  desinstaller(mod: Module): void {
    const ref = this.dialog.open(ConfirmDialogComponent, {
      width: '560px',
      maxWidth: '95vw',
      data: {
        title: this.translate.instant('admin.modules.docker.uninstallConfirm.title'),
        message: this.translate.instant('admin.modules.docker.uninstallConfirm.message', {
          name: mod.name,
        }),
        warningText: this.translate.instant('admin.modules.docker.uninstallConfirm.warning'),
        optionCheckboxLabel: this.translate.instant(
          'admin.modules.docker.uninstallConfirm.dropDbLabel',
          { code: mod.code }
        ),
        optionCheckboxMention: this.translate.instant(
          'admin.modules.docker.uninstallConfirm.dropDbMention'
        ),
        optionCheckboxWarning: this.translate.instant(
          'admin.modules.docker.uninstallConfirm.dropDbWarning',
          { code: mod.code }
        ),
        optionCheckboxDefault: false,
        confirmText: this.translate.instant('admin.modules.docker.uninstallConfirm.confirm'),
        destructive: true,
      },
    });

    ref.afterClosed().subscribe((result: boolean | ConfirmDialogOptionResult | undefined) => {
      if (!result) return;
      const dropDatabase =
        typeof result === 'object' && 'optionChecked' in result ? !!result.optionChecked : false;
      this.busyModuleId.set(mod.id);
      this.moduleService.uninstallDockerModule(mod.id, dropDatabase).subscribe({
        next: () => {
          this.busyModuleId.set(null);
          if (this.selectedModule()?.code === mod.code) {
            this.closeGrantAccessSection();
          }
          const msgKey = dropDatabase
            ? 'admin.modules.docker.messages.uninstallSuccessWithDb'
            : 'admin.modules.docker.messages.uninstallSuccess';
          this.snackBar.open(this.translate.instant(msgKey), '', { duration: 3500 });
          this.chargerEtatDockerEtModules();
          this.loadModulesRequiringAccess();
          this.moduleService.refreshAccessibleModules();
        },
        error: (err) => {
          this.busyModuleId.set(null);
          this.snackBar.open(
            messageErreur(
              err,
              this.translate.instant('admin.modules.docker.messages.uninstallError')
            ),
            '',
            { duration: 4000 }
          );
        },
      });
    });
  }

  statusTag(statut: string | undefined) {
    return getModuleContainerStatusTag(statut);
  }

  statusLabelKey(statut: string | undefined): string {
    return `admin.modules.docker.status.${statut || 'installed'}`;
  }

  // ------------------------------------------------------------------
  // Gestion des accès sur demande
  // ------------------------------------------------------------------

  private loadModulesRequiringAccess(): void {
    this.modulesLoading.set(true);
    this.moduleService.getModulesRequiringAccess().subscribe({
      next: (modules) => {
        this.availableModules.set(modules);
        this.modulesLoading.set(false);
      },
      error: (err) => {
        console.error('Erreur chargement modules:', err);
        this.modulesLoading.set(false);
      },
    });
  }

  private setupUserSearch(): void {
    this.searchSubject
      .pipe(
        debounceTime(300),
        switchMap((query) => {
          if (!query || query.trim().length < 2) {
            return of({ results: [] as AdminUser[] });
          }
          this.searchingUsers.set(true);
          return toutesLesPages((p) => this.adminService.getUsers(p), { search: query.trim() }).pipe(
            catchError(() => of({ results: [] as AdminUser[] }))
          );
        })
      )
      .subscribe({
        next: (response) => {
          const users = response?.results ?? [];
          this.searchResults.set(users.map((user) => this.mapUserWithAccess(user)));
          this.searchingUsers.set(false);
        },
        error: () => {
          this.searchResults.set([]);
          this.searchingUsers.set(false);
        },
      });
  }

  private requestMatchesModule(request: ValidationRequestListItem, module: Module): boolean {
    if (request.target_module) {
      return request.target_module === module.code;
    }
    const targetName = (request.target_name || '').toLowerCase();
    return (
      targetName === module.name.toLowerCase() ||
      targetName.includes(module.code.toLowerCase())
    );
  }

  private mapUserWithAccess(user: AdminUser): UserWithModuleAccess {
    const mod = this.selectedModule();
    if (!mod) {
      return { user, hasAccess: false, pendingRequest: false };
    }
    const userRequests = this.allRequests().filter(
      (r) =>
        r.request_type === 'module_access' &&
        r.requester_id === user.id_role &&
        this.requestMatchesModule(r, mod)
    );
    return {
      user,
      hasAccess: userRequests.some((r) => r.status === 'approved'),
      pendingRequest: userRequests.some((r) => r.status === 'pending'),
    };
  }

  loadRequests(): void {
    this.loadingRequests.set(true);
    this.validationService.getValidationRequests({ request_type: 'module_access' }).subscribe({
      next: (response) => {
        this.allRequests.set(response.results);
        this.loadingRequests.set(false);
      },
      error: (err) => {
        console.error('Erreur chargement demandes modules:', err);
        this.loadingRequests.set(false);
      },
    });
  }

  loadAllUsers(): void {
    toutesLesPages((p) => this.adminService.getUsers(p), {}).subscribe({
      next: (response) => {
        this.allUsers.set(response.results);
      },
      error: (err) => {
        console.error('Erreur chargement utilisateurs:', err);
      },
    });
  }

  getModuleUserCount(module: Module): number {
    const userIds = new Set(
      this.allRequests()
        .filter(
          (r) =>
            r.request_type === 'module_access' &&
            r.status === 'approved' &&
            this.requestMatchesModule(r, module)
        )
        .map((r) => r.requester_id)
    );
    return userIds.size;
  }

  getUsersWithAccess(): UserWithModuleAccess[] {
    const mod = this.selectedModule();
    if (!mod) return [];

    const approvedRequests = this.allRequests().filter(
      (r) =>
        r.request_type === 'module_access' &&
        r.status === 'approved' &&
        this.requestMatchesModule(r, mod)
    );

    const userIds = [...new Set(approvedRequests.map((r) => r.requester_id))];

    return userIds.map((userId) => {
      const user = this.allUsers().find((u) => u.id_role === userId);
      if (user) {
        return { user, hasAccess: true, pendingRequest: false };
      }
      return {
        user: {
          id_role: userId,
          nom_role:
            approvedRequests.find((r) => r.requester_id === userId)?.requester_name ||
            'Utilisateur',
          prenom_role: '',
          email: '',
          role_level: 'utilisateur' as const,
          active: true,
        } as AdminUser,
        hasAccess: true,
        pendingRequest: false,
      };
    });
  }

  openGrantAccessSection(module: Module): void {
    this.selectedModule.set(module);
    this.userSearchQuery.set('');
    this.searchResults.set([]);
  }

  closeGrantAccessSection(): void {
    this.selectedModule.set(null);
    this.userSearchQuery.set('');
    this.searchResults.set([]);
  }

  onSearchUsers(query: string): void {
    this.userSearchQuery.set(query);
    this.searchSubject.next(query);
  }

  grantAccess(user: AdminUser): void {
    const module = this.selectedModule();
    if (!module) return;

    this.grantingAccess.set(true);
    this.validationService
      .grantModuleAccess({
        user_id: user.id_role,
        module_code: module.code,
      })
      .subscribe({
        next: () => {
          this.snackBar.open(
            this.translate.instant('admin.modules.messages.accessGranted', {
              user: `${user.prenom_role} ${user.nom_role}`.trim(),
            }),
            this.translate.instant('common.actions.close'),
            { duration: 3000 }
          );
          this.loadRequests();
          this.grantingAccess.set(false);
          this.onSearchUsers(this.userSearchQuery());
        },
        error: (err) => {
          this.snackBar.open(
            messageErreur(err, this.translate.instant('common.messages.error')),
            this.translate.instant('common.actions.close'),
            { duration: 3500 }
          );
          this.grantingAccess.set(false);
        },
      });
  }

  revokeAccess(user: AdminUser): void {
    const module = this.selectedModule();
    if (!module) return;

    this.validationService
      .revokeModuleAccess({
        user_id: user.id_role,
        module_code: module.code,
      })
      .subscribe({
        next: () => {
          this.snackBar.open(
            this.translate.instant('admin.modules.messages.accessRevoked', {
              user: `${user.prenom_role} ${user.nom_role}`.trim(),
            }),
            this.translate.instant('common.actions.close'),
            { duration: 3000 }
          );
          this.loadRequests();
        },
        error: (err) => {
          this.snackBar.open(
            messageErreur(err, this.translate.instant('common.messages.error')),
            this.translate.instant('common.actions.close'),
            { duration: 3500 }
          );
        },
      });
  }

  formatDate(dateString: string | null | undefined): string {
    if (!dateString) return '-';
    const date = new Date(dateString);
    return date.toLocaleDateString('fr-FR', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    });
  }

  approveRequest(request: ValidationRequestListItem): void {
    this.processingRequest.set(request.id);
    this.validationService.approveRequest(request.id).subscribe({
      next: () => {
        this.snackBar.open(
          this.translate.instant('admin.modules.messages.approved'),
          this.translate.instant('common.actions.close'),
          { duration: 3000 }
        );
        this.loadRequests();
        this.processingRequest.set(null);
      },
      error: (err) => {
        this.snackBar.open(
          messageErreur(err, this.translate.instant('common.messages.error')),
          this.translate.instant('common.actions.close'),
          { duration: 3500 }
        );
        this.processingRequest.set(null);
      },
    });
  }

  rejectRequest(request: ValidationRequestListItem): void {
    this.processingRequest.set(request.id);
    this.validationService.rejectRequest(request.id, { comment: 'Demande refusée' }).subscribe({
      next: () => {
        this.snackBar.open(
          this.translate.instant('admin.modules.messages.rejected'),
          this.translate.instant('common.actions.close'),
          { duration: 3000 }
        );
        this.loadRequests();
        this.processingRequest.set(null);
      },
      error: (err) => {
        this.snackBar.open(
          messageErreur(err, this.translate.instant('common.messages.error')),
          this.translate.instant('common.actions.close'),
          { duration: 3500 }
        );
        this.processingRequest.set(null);
      },
    });
  }
}
