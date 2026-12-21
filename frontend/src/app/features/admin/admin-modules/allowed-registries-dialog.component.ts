import {
  Component,
  OnInit,
  inject,
  signal,
  ChangeDetectionStrategy,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

import { AllowedRegistriesState } from '../../../core/models/module.model';
import { ModuleService } from '../../../core/services/module.service';
import { ConfirmDialogComponent } from '../../../shared/components/confirm-dialog/confirm-dialog.component';
import { FormFieldComponent } from '../../../shared/components/form-field/form-field.component';
import { messageErreur } from '../../../shared/utils/erreur-api';

@Component({
  selector: 'app-allowed-registries-dialog',
  standalone: true,
  imports: [
    FormsModule,
    MatDialogModule,
    MatButtonModule,
    MatProgressSpinnerModule,
    MatSnackBarModule,
    TranslateModule,
    FormFieldComponent,
  ],
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './allowed-registries-dialog.component.scss',
  template: `
    <div class="registries-dialog">
      <div class="registries-dialog__header">
        <div>
          <h2 mat-dialog-title>
            <i class="fi fi-rr-shield-check" aria-hidden="true"></i>
            {{ 'admin.modules.docker.registries.title' | translate }}
          </h2>
          <p class="text-mention registries-dialog__subtitle">
            {{ 'admin.modules.docker.registries.subtitle' | translate }}
          </p>
        </div>
      </div>

      <mat-dialog-content class="registries-dialog__content">
        @if (loading()) {
          <div class="registries-dialog__loading">
            <mat-spinner diameter="28"></mat-spinner>
          </div>
        } @else if (state(); as regs) {
          <div class="registries-list">
            @for (sysReg of regs.system_registries; track sysReg) {
              <div class="registry-row registry-row--system">
                <div class="registry-row__info">
                  <i class="fi fi-rr-lock" aria-hidden="true"></i>
                  <code>{{ sysReg }}</code>
                </div>
                <span class="registry-row__badge">
                  {{ 'admin.modules.docker.registries.defaultBadge' | translate }}
                </span>
              </div>
            }

            @for (extReg of regs.extra_registries; track extReg) {
              <div class="registry-row">
                <div class="registry-row__info">
                  <i class="fi fi-rr-check" aria-hidden="true"></i>
                  <code>{{ extReg }}</code>
                </div>
                @if (!regs.locked) {
                  <button
                    mat-button
                    type="button"
                    class="btn-sm registry-row__remove"
                    (click)="retirer(extReg)"
                    [disabled]="submitting()"
                    [attr.aria-label]="'admin.modules.docker.registries.removeAria' | translate:{ org: extReg }">
                    <i class="fi fi-rr-trash" aria-hidden="true"></i>
                    {{ 'admin.modules.docker.registries.removeBtn' | translate }}
                  </button>
                }
              </div>
            }
          </div>

          @if (!regs.locked) {
            <div class="registries-add-box">
              <app-form-field
                [label]="'admin.modules.docker.registries.inputLabel' | translate"
                [helpText]="'admin.modules.docker.registries.inputHelp' | translate">
                <input
                  type="text"
                  name="newRegistryInput"
                  [(ngModel)]="newRegistryInput"
                  (keydown.enter)="$event.preventDefault(); ajouter()"
                  [placeholder]="'admin.modules.docker.registries.inputPlaceholder' | translate"
                />
              </app-form-field>
              <button
                mat-flat-button
                color="primary"
                type="button"
                class="registries-add-box__btn"
                (click)="ajouter()"
                [disabled]="!newRegistryInput.trim() || submitting()">
                <i class="fi fi-rr-plus" aria-hidden="true"></i>
                {{ 'admin.modules.docker.registries.addBtn' | translate }}
              </button>
            </div>
          } @else {
            <div class="info-block mt-md">
              <div class="info-block-icon"></div>
              <div class="info-block-content">
                <p class="info-block-content-text">
                  {{ 'admin.modules.docker.registries.lockedNotice' | translate }}
                </p>
              </div>
            </div>
          }
        }

        @if (errorMessage()) {
          <div class="info-block info-block-error mt-md">
            <div class="info-block-icon"></div>
            <div class="info-block-content">
              <p class="info-block-content-text">{{ errorMessage() }}</p>
            </div>
          </div>
        }
      </mat-dialog-content>

      <mat-dialog-actions align="end">
        <button mat-stroked-button type="button" (click)="fermer()">
          {{ 'common.actions.close' | translate }}
        </button>
      </mat-dialog-actions>
    </div>
  `,
})
export class AllowedRegistriesDialogComponent implements OnInit {
  private readonly moduleService = inject(ModuleService);
  private readonly translate = inject(TranslateService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly dialog = inject(MatDialog);
  readonly dialogRef = inject(MatDialogRef<AllowedRegistriesDialogComponent, boolean>);

  readonly loading = signal(false);
  readonly submitting = signal(false);
  readonly state = signal<AllowedRegistriesState | null>(null);
  readonly errorMessage = signal<string | null>(null);

  newRegistryInput = '';
  private modified = false;

  ngOnInit(): void {
    this.charger();
  }

  charger(): void {
    this.loading.set(true);
    this.errorMessage.set(null);
    this.moduleService.getAllowedRegistries().subscribe({
      next: (res) => {
        this.state.set(res);
        this.loading.set(false);
      },
      error: (err) => {
        this.loading.set(false);
        this.errorMessage.set(
          messageErreur(err, this.translate.instant('admin.modules.docker.registries.loadError'))
        );
      },
    });
  }

  ajouter(): void {
    const saisie = this.newRegistryInput.trim();
    if (!saisie || this.submitting()) return;

    const confirmRef = this.dialog.open(ConfirmDialogComponent, {
      width: '560px',
      maxWidth: '95vw',
      data: {
        title: this.translate.instant('admin.modules.docker.registries.confirmAddTitle'),
        message: this.translate.instant('admin.modules.docker.registries.confirmAddMessage', {
          org: saisie,
        }),
        warningText: this.translate.instant('admin.modules.docker.registries.confirmAddWarning'),
        confirmText: this.translate.instant('admin.modules.docker.registries.confirmAddBtn'),
      },
    });

    confirmRef.afterClosed().subscribe((confirmed) => {
      if (!confirmed) return;
      this.submitting.set(true);
      this.errorMessage.set(null);

      this.moduleService.addAllowedRegistry(saisie).subscribe({
        next: (res) => {
          this.submitting.set(false);
          this.state.set(res);
          this.newRegistryInput = '';
          this.modified = true;
          this.snackBar.open(
            this.translate.instant('admin.modules.docker.registries.addSuccess'),
            '',
            { duration: 3000 }
          );
        },
        error: (err) => {
          this.submitting.set(false);
          this.errorMessage.set(
            messageErreur(err, this.translate.instant('admin.modules.docker.registries.addError'))
          );
        },
      });
    });
  }

  retirer(prefix: string): void {
    if (this.submitting()) return;
    this.submitting.set(true);
    this.errorMessage.set(null);

    this.moduleService.removeAllowedRegistry(prefix).subscribe({
      next: (res) => {
        this.submitting.set(false);
        this.state.set(res);
        this.modified = true;
        this.snackBar.open(
          this.translate.instant('admin.modules.docker.registries.removeSuccess', { org: prefix }),
          '',
          { duration: 3000 }
        );
      },
      error: (err) => {
        this.submitting.set(false);
        this.errorMessage.set(
          messageErreur(err, this.translate.instant('admin.modules.docker.registries.removeError'))
        );
      },
    });
  }

  fermer(): void {
    this.dialogRef.close(this.modified);
  }
}
