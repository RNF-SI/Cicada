import {
  Component,
  EventEmitter,
  Input,
  OnChanges,
  OnInit,
  Output,
  SimpleChanges,
  computed,
  inject,
  signal,
  ChangeDetectionStrategy,
} from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

import {
  CatalogCategory,
  CatalogModule,
  CatalogRelease,
  DockerInstallModuleRequest,
  DockerLocalImage,
  DockerStatus,
  Module,
  ModuleAccessMode,
  ModuleImageSource,
  TileColor,
} from '../../../core/models/module.model';
import { ModuleService } from '../../../core/services/module.service';
import { CheckboxComponent } from '../../../shared/components/checkbox/checkbox.component';
import { ConfirmDialogComponent } from '../../../shared/components/confirm-dialog/confirm-dialog.component';
import { FormFieldComponent } from '../../../shared/components/form-field/form-field.component';
import { TagComponent } from '../../../shared/components/tag/tag.component';
import { messageErreur } from '../../../shared/utils/erreur-api';

type TileColorOption = Exclude<TileColor, 'pale-green'>;

interface SourceTab {
  id: ModuleImageSource;
  icon: string;
  labelKey: string;
  descKey: string;
  comingSoon?: boolean;
}

@Component({
  selector: 'app-docker-modules-panel',
  standalone: true,
  imports: [
    NgTemplateOutlet,
    FormsModule,
    MatButtonModule,
    MatDialogModule,
    MatProgressSpinnerModule,
    MatSnackBarModule,
    MatTooltipModule,
    TranslateModule,
    TagComponent,
    FormFieldComponent,
    CheckboxComponent,
  ],
  templateUrl: './docker-modules-panel.component.html',
  styleUrl: './docker-modules-panel.component.scss',
  changeDetection: ChangeDetectionStrategy.Eager,
})
export class DockerModulesPanelComponent implements OnInit, OnChanges {
  private readonly moduleService = inject(ModuleService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);
  private readonly dialog = inject(MatDialog);

  @Input() dockerStatus: DockerStatus | null = null;
  @Input() localImages: DockerLocalImage[] = [];
  @Input() installedCodes: ReadonlySet<string> = new Set<string>();
  @Input() registriesVersion = 0;

  @Output() moduleInstalled = new EventEmitter<Module>();
  @Output() moduleUpdated = new EventEmitter<Module>();
  @Output() registriesChanged = new EventEmitter<void>();
  @Output() localImagesChanged = new EventEmitter<void>();

  readonly publicCatalogPageUrl = 'https://rnf-si.github.io/cicada-catalogue-modules/';

  readonly sourceTabs: SourceTab[] = [
    {
      id: 'ghcr',
      icon: 'fi-rr-apps',
      labelKey: 'admin.modules.docker.sources.ghcr',
      descKey: 'admin.modules.docker.sources.ghcrDesc',
    },
    {
      id: 'local',
      icon: 'fi-rr-box',
      labelKey: 'admin.modules.docker.sources.local',
      descKey: 'admin.modules.docker.sources.localDesc',
    },
    {
      id: 'url',
      icon: 'fi-rr-link',
      labelKey: 'admin.modules.docker.sources.url',
      descKey: 'admin.modules.docker.sources.urlDesc',
    },
  ];

  // Onglet Catalogue (GHCR) actif par défaut
  readonly selectedSource = signal<ModuleImageSource>('ghcr');
  readonly inspecting = signal(false);
  readonly installing = signal(false);
  readonly deletingImageRef = signal<string | null>(null);
  readonly formError = signal<string | null>(null);

  // État du catalogue distant (GitHub Pages -> GHCR)
  readonly catalogLoading = signal(false);
  readonly catalogEnabled = signal(true);
  readonly catalogError = signal<string | null>(null);
  readonly catalogModules = signal<CatalogModule[]>([]);
  readonly catalogCategories = signal<CatalogCategory[]>([]);
  readonly catalogSearch = signal('');
  readonly catalogCategory = signal('all');
  readonly busyCatalogCode = signal<string | null>(null);
  readonly catalogActionError = signal<string | null>(null);
  readonly selectedCatalogVersions = signal<Record<string, string>>({});

  readonly activeCategories = computed(() => {
    const used = new Set(this.catalogModules().map((m) => m.category));
    return this.catalogCategories().filter((c) => used.has(c.id));
  });

  readonly filteredCatalogModules = computed(() => {
    const q = this.catalogSearch().trim().toLowerCase();
    const cat = this.catalogCategory();
    return this.catalogModules().filter((mod) => {
      if (cat !== 'all' && mod.category !== cat) return false;
      if (!q) return true;
      const haystack = [
        mod.name,
        mod.code,
        mod.description,
        mod.category_label,
        mod.maintainer,
        ...(mod.highlights || []),
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return haystack.includes(q);
    });
  });

  readonly colorOptions: { value: TileColorOption; labelKey: string }[] = [
    { value: 'primary', labelKey: 'admin.modules.docker.colors.primary' },
    { value: 'terra-cotta', labelKey: 'admin.modules.docker.colors.terra-cotta' },
    { value: 'salmon', labelKey: 'admin.modules.docker.colors.salmon' },
    { value: 'yellow', labelKey: 'admin.modules.docker.colors.yellow' },
  ];

  readonly iconOptions: string[] = [
    'fi-rr-box',
    'fi-rr-map',
    'fi-rr-apps',
    'fi-rr-layers',
    'fi-rr-chart-histogram',
    'fi-rr-document',
    'fi-rr-plug-connection',
    'fi-rr-settings',
  ];

  // Champs du formulaire d'installation (image locale ou référence GHCR avancée)
  imageRef = '';
  code = '';
  name = '';
  description = '';
  moduleVersion = '0.1.0';
  containerPort = 8080;
  icon = 'fi-rr-box';
  color: TileColorOption = 'primary';
  requiresAccess = false;
  accessMode: ModuleAccessMode = 'module';
  autoStart = true;

  ngOnInit(): void {
    this.chargerCatalogue(false);
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['registriesVersion'] && !changes['registriesVersion'].firstChange) {
      this.chargerCatalogue(false);
    }
  }

  choisirSource(source: ModuleImageSource): void {
    if (this.selectedSource() === source) return;
    this.selectedSource.set(source);
    this.imageRef = '';
    this.formError.set(null);
    this.catalogActionError.set(null);
    if (source === 'ghcr' && this.catalogModules().length === 0 && !this.catalogLoading()) {
      this.chargerCatalogue(false);
    }
  }

  chargerCatalogue(refresh = false): void {
    this.catalogLoading.set(true);
    this.catalogError.set(null);
    this.moduleService.getModuleCatalog(refresh).subscribe({
      next: (res) => {
        this.catalogEnabled.set(res.enabled);
        this.catalogCategories.set(res.categories || []);
        this.catalogModules.set(res.modules || []);
        this.catalogLoading.set(false);
      },
      error: (err) => {
        this.catalogLoading.set(false);
        this.catalogError.set(
          messageErreur(err, this.translate.instant('admin.modules.docker.catalog.errorDefault'))
        );
      },
    });
  }

  onCatalogSearchChange(val: string): void {
    this.catalogSearch.set(val);
  }

  choisirCategorieCatalogue(catId: string): void {
    this.catalogCategory.set(catId);
  }

  estDejaInstalle(code: string): boolean {
    return this.installedCodes.has(code);
  }

  estInstalleCatalogue(mod: CatalogModule): boolean {
    return mod.installed || this.installedCodes.has(mod.code);
  }

  releasesDuModule(mod: CatalogModule): CatalogRelease[] {
    if (mod.releases && mod.releases.length > 0) {
      return mod.releases;
    }
    return [
      {
        version: mod.version,
        tag: `v${mod.version}`,
        published_at: mod.published_at || null,
        image_ref: mod.image_ref,
        release_url: mod.release_url,
        archive_url: mod.archive?.url,
        archive_name: mod.archive?.name,
        archive_sha256_url: mod.archive?.sha256_url,
        archive_size_bytes: mod.archive?.size_bytes,
      },
    ];
  }

  versionSelectionnee(mod: CatalogModule): CatalogRelease {
    const releases = this.releasesDuModule(mod);
    const wanted = this.selectedCatalogVersions()[mod.code];
    if (wanted) {
      const found = releases.find((r) => r.version === wanted);
      if (found) return found;
    }
    return releases[0];
  }

  choisirVersionCatalogue(mod: CatalogModule, version: string): void {
    this.selectedCatalogVersions.update((current) => ({
      ...current,
      [mod.code]: version,
    }));
  }

  estVersionInstallee(mod: CatalogModule, rel: CatalogRelease): boolean {
    if (!this.estInstalleCatalogue(mod)) return false;
    if (mod.installed_image_ref) {
      return mod.installed_image_ref === rel.image_ref;
    }
    return Boolean(mod.installed_version && mod.installed_version === rel.version);
  }

  estMiseAJourVers(mod: CatalogModule, rel: CatalogRelease): boolean {
    if (!mod.installed_version) return true;
    const cmp = this.comparerSemver(rel.version, mod.installed_version);
    if (cmp !== null) return cmp > 0;
    return mod.update_available && rel.version === mod.version;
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

  installerDepuisCatalogue(mod: CatalogModule): void {
    if (this.busyCatalogCode() || this.installing() || !this.dockerStatus?.available) {
      return;
    }
    const targetRel = this.versionSelectionnee(mod);

    // Si le module provient d'une organisation externe non encore autorisée sur l'instance,
    // demander confirmation explicite puis l'autoriser automatiquement avant d'installer.
    if (!mod.registry_trusted) {
      const ref = this.dialog.open(ConfirmDialogComponent, {
        width: '560px',
        maxWidth: '95vw',
        data: {
          title: this.translate.instant('admin.modules.docker.registries.confirmCatalogTitle'),
          message: this.translate.instant('admin.modules.docker.registries.confirmCatalogMessage', {
            name: mod.name,
            org: mod.registry_prefix,
          }),
          warningText: this.translate.instant('admin.modules.docker.registries.confirmAddWarning'),
          confirmText: this.translate.instant('admin.modules.docker.registries.confirmCatalogBtn'),
        },
      });

      ref.afterClosed().subscribe((confirmed) => {
        if (!confirmed) return;
        this.busyCatalogCode.set(mod.code);
        this.catalogActionError.set(null);

        this.moduleService.addAllowedRegistry(mod.registry_prefix).subscribe({
          next: () => {
            this.registriesChanged.emit();
            this.lancerInstallationCatalogue(mod, targetRel);
          },
          error: (err) => {
            this.busyCatalogCode.set(null);
            const msg = messageErreur(
              err,
              this.translate.instant('admin.modules.docker.registries.addError')
            );
            this.catalogActionError.set(msg);
            this.snackBar.open(msg, '', { duration: 4500 });
          },
        });
      });
      return;
    }

    this.busyCatalogCode.set(mod.code);
    this.catalogActionError.set(null);
    this.lancerInstallationCatalogue(mod, targetRel);
  }

  private lancerInstallationCatalogue(mod: CatalogModule, targetRel: CatalogRelease): void {
    this.moduleService
      .installDockerModule({
        image_source: 'ghcr',
        image_ref: targetRel.image_ref,
        auto_start: true,
      })
      .subscribe({
        next: (created) => {
          this.busyCatalogCode.set(null);
          this.snackBar.open(
            this.translate.instant('admin.modules.docker.messages.installSuccess', {
              name: created.name,
            }),
            '',
            { duration: 3500 }
          );
          this.chargerCatalogue(false);
          this.moduleService.refreshAccessibleModules();
          this.moduleInstalled.emit(created);
        },
        error: (err) => {
          this.busyCatalogCode.set(null);
          const msg = messageErreur(
            err,
            this.translate.instant('admin.modules.docker.messages.installError')
          );
          this.catalogActionError.set(msg);
          this.snackBar.open(msg, '', { duration: 4500 });
        },
      });
  }

  mettreAJourDepuisCatalogue(mod: CatalogModule): void {
    if (
      !mod.installed_module_id ||
      this.busyCatalogCode() ||
      this.installing() ||
      !this.dockerStatus?.available
    ) {
      return;
    }
    const targetRel = this.versionSelectionnee(mod);

    const ref = this.dialog.open(ConfirmDialogComponent, {
      width: '560px',
      maxWidth: '95vw',
      data: {
        title: this.translate.instant('admin.modules.docker.updateConfirm.title'),
        message: this.translate.instant('admin.modules.docker.updateConfirm.message', {
          name: mod.name,
          image: targetRel.image_ref,
        }),
        warningText: this.translate.instant('admin.modules.docker.updateConfirm.warning'),
        confirmText: this.translate.instant('admin.modules.docker.updateConfirm.confirm'),
      },
    });

    ref.afterClosed().subscribe((confirmed) => {
      if (!confirmed || !mod.installed_module_id) return;
      this.busyCatalogCode.set(mod.code);
      this.catalogActionError.set(null);

      this.moduleService
        .updateDockerModule(mod.installed_module_id, {
          image_ref: targetRel.image_ref,
          pull: true,
        })
        .subscribe({
          next: (updated) => {
            this.busyCatalogCode.set(null);
            this.snackBar.open(
              this.translate.instant('admin.modules.docker.messages.updateSuccess', {
                name: updated.name,
                version: updated.module_version || targetRel.version,
              }),
              '',
              { duration: 3500 }
            );
            this.chargerCatalogue(false);
            this.moduleService.refreshAccessibleModules();
            this.moduleUpdated.emit(updated);
          },
          error: (err) => {
            this.busyCatalogCode.set(null);
            const msg = messageErreur(
              err,
              this.translate.instant('admin.modules.docker.messages.updateError')
            );
            this.catalogActionError.set(msg);
            this.snackBar.open(msg, '', { duration: 4500 });
          },
        });
    });
  }

  supprimerImageLocale(img: DockerLocalImage): void {
    if (img.in_use || this.deletingImageRef() || !this.dockerStatus?.available) {
      return;
    }

    const ref = this.dialog.open(ConfirmDialogComponent, {
      width: '520px',
      maxWidth: '95vw',
      data: {
        title: this.translate.instant('admin.modules.docker.deleteImageConfirm.title'),
        message: this.translate.instant('admin.modules.docker.deleteImageConfirm.message', {
          image: img.image_ref,
        }),
        warningText: this.translate.instant('admin.modules.docker.deleteImageConfirm.warning'),
        confirmText: this.translate.instant('admin.modules.docker.deleteImageConfirm.confirm'),
        destructive: true,
      },
    });

    ref.afterClosed().subscribe((confirmed) => {
      if (!confirmed) return;
      this.deletingImageRef.set(img.image_ref);

      this.moduleService.deleteLocalDockerImage(img.image_ref).subscribe({
        next: () => {
          this.deletingImageRef.set(null);
          if (this.imageRef === img.image_ref) {
            this.imageRef = '';
          }
          this.snackBar.open(
            this.translate.instant('admin.modules.docker.messages.deleteImageSuccess', {
              image: img.image_ref,
            }),
            '',
            { duration: 3500 }
          );
          this.localImagesChanged.emit();
        },
        error: (err) => {
          this.deletingImageRef.set(null);
          this.snackBar.open(
            messageErreur(
              err,
              this.translate.instant('admin.modules.docker.messages.deleteImageError')
            ),
            '',
            { duration: 4500 }
          );
        },
      });
    });
  }

  selectionnerImageDetectee(img: DockerLocalImage): void {
    this.imageRef = img.image_ref;
    this.code = img.code;
    this.name = img.name;
    this.description = img.description || '';
    this.moduleVersion = img.version || '0.1.0';
    this.containerPort = img.port || 8080;
    this.icon = img.icon || 'fi-rr-box';
    this.color = img.color || 'primary';
    this.requiresAccess = !!img.requires_access;
    this.accessMode = img.access_mode === 'resource' ? 'resource' : 'module';
    this.formError.set(null);
  }

  estSourceDistante(): boolean {
    return this.selectedSource() === 'ghcr' || this.selectedSource() === 'url';
  }

  inspecterImage(): void {
    const ref = this.imageRef.trim();
    if (!ref || this.inspecting()) return;
    const isRemote = this.estSourceDistante();
    this.inspecting.set(true);
    this.formError.set(null);

    this.moduleService.inspectLocalDockerImage(ref, isRemote).subscribe({
      next: (meta) => {
        this.selectionnerImageDetectee(meta);
        this.inspecting.set(false);
        this.snackBar.open(
          this.translate.instant(
            isRemote
              ? 'admin.modules.docker.pullInspectSuccess'
              : 'admin.modules.docker.inspectSuccess'
          ),
          '',
          { duration: 3000 }
        );
      },
      error: (err) => {
        this.inspecting.set(false);
        this.formError.set(
          messageErreur(err, this.translate.instant('admin.modules.docker.inspectError'))
        );
      },
    });
  }

  formulaireValide(): boolean {
    if (!this.dockerStatus?.available || !this.imageRef.trim()) return false;
    // Pour une source distante (GHCR ou registre perso/URL), les métadonnées OCI peuvent
    // être résolues automatiquement côté serveur après téléchargement si laissées vides.
    if (this.estSourceDistante()) {
      return this.containerPort >= 1 && this.containerPort <= 65535;
    }
    return Boolean(
      this.code.trim() &&
      this.name.trim() &&
      this.containerPort >= 1 &&
      this.containerPort <= 65535
    );
  }

  formulaireModifie(): boolean {
    return Boolean(this.imageRef.trim() || this.code.trim() || this.name.trim() || this.description.trim());
  }

  installerModule(): void {
    if (!this.formulaireValide() || this.installing()) return;
    this.installing.set(true);
    this.formError.set(null);

    const payload: DockerInstallModuleRequest = {
      image_source: this.selectedSource(),
      image_ref: this.imageRef.trim(),
      auto_start: this.autoStart,
    };

    if (this.code.trim()) payload.code = this.code.trim().toLowerCase();
    if (this.name.trim()) payload.name = this.name.trim();
    if (this.description.trim()) payload.description = this.description.trim();
    if (!this.estSourceDistante() || this.code.trim()) {
      payload.icon = this.icon;
      payload.color = this.color;
      payload.container_port = Number(this.containerPort) || 8080;
      payload.module_version = this.moduleVersion.trim();
      payload.requires_access = this.requiresAccess;
      payload.access_mode = this.accessMode;
    }

    this.moduleService.installDockerModule(payload).subscribe({
      next: (created) => {
        this.installing.set(false);
        this.snackBar.open(
          this.translate.instant('admin.modules.docker.messages.installSuccess', { name: created.name }),
          '',
          { duration: 3500 }
        );
        this.reinitialiserFormulaire();
        this.chargerCatalogue(false);
        this.moduleService.refreshAccessibleModules();
        this.moduleInstalled.emit(created);
      },
      error: (err) => {
        this.installing.set(false);
        this.formError.set(
          messageErreur(err, this.translate.instant('admin.modules.docker.messages.installError'))
        );
      },
    });
  }

  reinitialiserFormulaire(): void {
    this.imageRef = '';
    this.code = '';
    this.name = '';
    this.description = '';
    this.moduleVersion = '0.1.0';
    this.containerPort = 8080;
    this.icon = 'fi-rr-box';
    this.color = 'primary';
    this.requiresAccess = false;
    this.accessMode = 'module';
    this.autoStart = true;
    this.formError.set(null);
  }
}
