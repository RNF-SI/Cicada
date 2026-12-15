import {
  Component,
  EventEmitter,
  Input,
  Output,
  inject,
  signal,
  ChangeDetectionStrategy,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

import {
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
    FormsModule,
    MatButtonModule,
    MatSnackBarModule,
    TranslateModule,
    TagComponent,
    FormFieldComponent,
    CheckboxComponent,
  ],
  templateUrl: './docker-modules-panel.component.html',
  styleUrl: './docker-modules-panel.component.scss',
  changeDetection: ChangeDetectionStrategy.Eager,
})
export class DockerModulesPanelComponent {
  private readonly moduleService = inject(ModuleService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);

  @Input() dockerStatus: DockerStatus | null = null;
  @Input() localImages: DockerLocalImage[] = [];
  @Input() installedCodes: ReadonlySet<string> = new Set<string>();

  @Output() moduleInstalled = new EventEmitter<Module>();

  readonly sourceTabs: SourceTab[] = [
    {
      id: 'local',
      icon: 'fi-rr-box',
      labelKey: 'admin.modules.docker.sources.local',
      descKey: 'admin.modules.docker.sources.localDesc',
    },
    {
      id: 'ghcr',
      icon: 'fi-rr-globe',
      labelKey: 'admin.modules.docker.sources.ghcr',
      descKey: 'admin.modules.docker.sources.ghcrDesc',
      comingSoon: true,
    },
    {
      id: 'url',
      icon: 'fi-rr-link',
      labelKey: 'admin.modules.docker.sources.url',
      descKey: 'admin.modules.docker.sources.urlDesc',
      comingSoon: true,
    },
  ];

  readonly selectedSource = signal<ModuleImageSource>('local');
  readonly inspecting = signal(false);
  readonly installing = signal(false);
  readonly formError = signal<string | null>(null);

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

  // Champs du formulaire d'installation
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

  choisirSource(source: ModuleImageSource): void {
    if (this.selectedSource() === source) return;
    this.selectedSource.set(source);
    this.imageRef = '';
    this.formError.set(null);
  }

  estDejaInstalle(code: string): boolean {
    return this.installedCodes.has(code);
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

  inspecterImage(): void {
    const ref = this.imageRef.trim();
    if (!ref || this.inspecting()) return;
    const isGhcr = this.selectedSource() === 'ghcr';
    this.inspecting.set(true);
    this.formError.set(null);

    this.moduleService.inspectLocalDockerImage(ref, isGhcr).subscribe({
      next: (meta) => {
        this.selectionnerImageDetectee(meta);
        this.inspecting.set(false);
        this.snackBar.open(
          this.translate.instant(
            isGhcr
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
    if (this.selectedSource() !== 'local') return false;
    return Boolean(
      this.dockerStatus?.available &&
      this.imageRef.trim() &&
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
      code: this.code.trim().toLowerCase(),
      name: this.name.trim(),
      description: this.description.trim(),
      icon: this.icon,
      color: this.color,
      container_port: Number(this.containerPort) || 8080,
      module_version: this.moduleVersion.trim(),
      requires_access: this.requiresAccess,
      access_mode: this.accessMode,
      auto_start: this.autoStart,
    };

    this.moduleService.installDockerModule(payload).subscribe({
      next: (created) => {
        this.installing.set(false);
        this.snackBar.open(
          this.translate.instant('admin.modules.docker.messages.installSuccess', { name: created.name }),
          '',
          { duration: 3500 }
        );
        this.reinitialiserFormulaire();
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
