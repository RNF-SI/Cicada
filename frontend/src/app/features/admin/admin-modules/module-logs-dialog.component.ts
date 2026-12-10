import { Component, Inject, OnInit, inject, signal, ChangeDetectionStrategy } from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

import { Module } from '../../../core/models/module.model';
import { ModuleService } from '../../../core/services/module.service';
import { messageErreur } from '../../../shared/utils/erreur-api';

export interface ModuleLogsDialogData {
  module: Module;
}

@Component({
  selector: 'app-module-logs-dialog',
  standalone: true,
  imports: [
    MatDialogModule,
    MatButtonModule,
    MatProgressSpinnerModule,
    TranslateModule,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './module-logs-dialog.component.scss',
  template: `
    <div class="logs-dialog">
      <div class="logs-dialog__header">
        <div>
          <h2 mat-dialog-title>{{ 'admin.modules.docker.logsDialog.title' | translate }} — {{ data.module.name }}</h2>
          <p class="logs-dialog__meta text-mention">
            <code>{{ data.module.container_name }}</code> · <code>{{ data.module.image_ref }}</code>
          </p>
        </div>
        <button mat-stroked-button class="btn-sm" (click)="charger()" [disabled]="loading()">
          <i class="fi fi-rr-refresh"></i>
          {{ 'admin.modules.docker.logsDialog.refresh' | translate }}
        </button>
      </div>

      <mat-dialog-content class="logs-dialog__content">
        @if (loading()) {
          <div class="logs-dialog__state">
            <mat-spinner diameter="28"></mat-spinner>
          </div>
        } @else if (errorMessage()) {
          <div class="info-block info-block-error">
            <div class="info-block-icon"></div>
            <div class="info-block-content">
              <p class="info-block-content-text">{{ errorMessage() }}</p>
            </div>
          </div>
        } @else if (!logs()) {
          <p class="text-mention">{{ 'admin.modules.docker.logsDialog.empty' | translate }}</p>
        } @else {
          <pre class="logs-dialog__pre">{{ logs() }}</pre>
        }
      </mat-dialog-content>

      <mat-dialog-actions align="end">
        <button mat-flat-button color="primary" (click)="dialogRef.close()">
          {{ 'admin.modules.docker.logsDialog.close' | translate }}
        </button>
      </mat-dialog-actions>
    </div>
  `,
})
export class ModuleLogsDialogComponent implements OnInit {
  private readonly moduleService = inject(ModuleService);
  private readonly translate = inject(TranslateService);
  readonly dialogRef = inject(MatDialogRef<ModuleLogsDialogComponent>);

  readonly loading = signal(false);
  readonly logs = signal('');
  readonly errorMessage = signal<string | null>(null);

  constructor(@Inject(MAT_DIALOG_DATA) readonly data: ModuleLogsDialogData) {}

  ngOnInit(): void {
    this.charger();
  }

  charger(): void {
    this.loading.set(true);
    this.errorMessage.set(null);
    this.moduleService.getDockerModuleLogs(this.data.module.id, 120).subscribe({
      next: (res) => {
        this.logs.set(res.logs || '');
        this.loading.set(false);
      },
      error: (err) => {
        this.errorMessage.set(
          messageErreur(err, this.translate.instant('admin.modules.docker.logsDialog.loadError'))
        );
        this.loading.set(false);
      },
    });
  }
}
