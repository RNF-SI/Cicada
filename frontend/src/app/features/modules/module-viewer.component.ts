import {
  Component,
  ElementRef,
  OnDestroy,
  OnInit,
  computed,
  effect,
  inject,
  signal,
  viewChild,
  ChangeDetectionStrategy,
} from '@angular/core';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import { DomSanitizer, SafeResourceUrl, Title } from '@angular/platform-browser';
import { HttpErrorResponse } from '@angular/common/http';
import { Observable, of } from 'rxjs';
import { map, switchMap } from 'rxjs/operators';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

import { Module, ModuleAccessStatus, ModuleLaunchSessionResponse } from '../../core/models/module.model';
import { AuthService } from '../../core/services/auth.service';
import { ModuleService } from '../../core/services/module.service';
import { HeaderComponent } from '../../shared/components/header/header.component';
import {
  ModuleAccessRequestDialogComponent,
  ModuleAccessRequestDialogData,
} from '../../shared/components/module-access-request-dialog/module-access-request-dialog.component';
import { TagComponent } from '../../shared/components/tag/tag.component';
import { messageErreur } from '../../shared/utils/erreur-api';
import { getModuleContainerStatusTag, getValidationStatusTag } from '../../shared/utils/tag-icons';

type ViewerErrorKind = 'not_found' | 'forbidden' | 'access_required' | 'stopped' | 'generic';

const DEFAULT_MODULE_PAGE_TITLE = 'Module · CICADA';

@Component({
  selector: 'app-module-viewer',
  standalone: true,
  imports: [
    RouterModule,
    MatButtonModule,
    MatDialogModule,
    MatProgressSpinnerModule,
    MatSnackBarModule,
    TranslateModule,
    HeaderComponent,
    TagComponent,
  ],
  templateUrl: './module-viewer.component.html',
  styleUrl: './module-viewer.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ModuleViewerComponent implements OnInit, OnDestroy {
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly moduleService = inject(ModuleService);
  private readonly authService = inject(AuthService);
  private readonly sanitizer = inject(DomSanitizer);
  private readonly title = inject(Title);
  private readonly dialog = inject(MatDialog);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);

  readonly moduleIframe = viewChild<ElementRef<HTMLIFrameElement>>('moduleIframe');
  readonly loading = signal(true);
  readonly module = signal<Module | null>(null);
  readonly accessStatus = signal<ModuleAccessStatus | null>(null);
  readonly iframeUrl = signal<SafeResourceUrl | null>(null);
  readonly errorKind = signal<ViewerErrorKind | null>(null);
  readonly errorDetail = signal<string | null>(null);
  readonly isSuperAdmin = this.authService.isSuperAdmin;

  readonly statusTag = computed(() => getModuleContainerStatusTag(this.module()?.container_status));
  readonly pendingTag = getValidationStatusTag('pending');
  readonly rejectedTag = getValidationStatusTag('rejected');

  private currentCode = '';
  private currentModuleOrigin = '';
  private reloadCounter = 0;
  private keepaliveTimer: ReturnType<typeof setInterval> | null = null;
  private readonly onWindowMessage = (event: MessageEvent) => this.gererMessageIframe(event);

  constructor() {
    effect(() => {
      const mod = this.module();
      if (this.errorKind() === 'not_found') {
        this.title.setTitle(DEFAULT_MODULE_PAGE_TITLE);
        return;
      }
      const nom = mod?.name?.trim();
      if (nom) {
        this.title.setTitle(`${nom} · CICADA`);
      } else if (!this.loading()) {
        this.title.setTitle(DEFAULT_MODULE_PAGE_TITLE);
      }
    });
  }

  ngOnInit(): void {
    window.addEventListener('message', this.onWindowMessage);
    this.route.paramMap.subscribe((params) => {
      const code = params.get('code') || '';
      this.currentCode = code;
      this.chargerModule();
    });
  }

  ngOnDestroy(): void {
    window.removeEventListener('message', this.onWindowMessage);
    this.arreterKeepalive();
  }

  chargerModule(): void {
    if (!this.currentCode) {
      this.module.set(null);
      this.errorKind.set('not_found');
      this.loading.set(false);
      return;
    }

    this.arreterKeepalive();
    if (this.module()?.code !== this.currentCode) {
      this.module.set(null);
    }
    this.currentModuleOrigin = '';
    this.loading.set(true);
    this.errorKind.set(null);
    this.errorDetail.set(null);
    this.accessStatus.set(null);
    this.iframeUrl.set(null);

    this.moduleService.getModuleDetailByCode(this.currentCode).subscribe({
      next: (mod) => {
        this.module.set(mod);
        this.accessStatus.set(mod.access_status ?? null);
        if (mod.module_type !== 'docker') {
          this.errorKind.set('not_found');
          this.loading.set(false);
          return;
        }
        if (mod.has_access === false) {
          this.errorKind.set('access_required');
          this.loading.set(false);
          return;
        }
        if (mod.container_status !== 'running') {
          this.errorKind.set('stopped');
          this.loading.set(false);
          return;
        }
        this.ouvrirSession(mod.id);
      },
      error: (err: unknown) => {
        this.loading.set(false);
        if (err instanceof HttpErrorResponse) {
          if (err.status === 403) {
            this.errorKind.set('forbidden');
            return;
          }
          if (err.status === 404) {
            this.errorKind.set('not_found');
            return;
          }
        }
        this.errorKind.set('generic');
        this.errorDetail.set(
          messageErreur(err, this.translate.instant('admin.modules.viewer.loadError'))
        );
      },
    });
  }

  private ouvrirEtAmorcerSession(moduleId: number): Observable<ModuleLaunchSessionResponse> {
    return this.moduleService.launchModuleSession(moduleId).pipe(
      switchMap((session) => {
        if (session.bootstrap_url && session.bootstrap_ticket) {
          return this.moduleService
            .bootstrapModuleCookie(session.bootstrap_url, session.bootstrap_ticket)
            .pipe(map(() => session));
        }
        return of(session);
      })
    );
  }

  private ouvrirSession(moduleId: number): void {
    this.ouvrirEtAmorcerSession(moduleId).subscribe({
      next: (session) => {
        this.reloadCounter += 1;
        this.currentModuleOrigin = (session.module_origin || '').trim() || window.location.origin;
        const mod = this.module();
        const params = new URLSearchParams({ _r: String(this.reloadCounter) });
        if (mod?.color) params.set('color', mod.color);
        if (mod?.name) params.set('name', mod.name);
        if (mod?.icon) params.set('icon', mod.icon);
        const url = `${session.proxy_url}?${params.toString()}`;
        this.iframeUrl.set(this.sanitizer.bypassSecurityTrustResourceUrl(url));
        this.loading.set(false);
        this.demarrerKeepalive(moduleId, session.expires_in);
      },
      error: (err: unknown) => {
        this.loading.set(false);
        if (err instanceof HttpErrorResponse && err.status === 503) {
          const detail = String(err.error?.detail || '');
          if (!detail.includes('CICADA_MODULES_ORIGIN')) {
            this.errorKind.set('stopped');
            return;
          }
        }
        if (err instanceof HttpErrorResponse && err.status === 403) {
          this.errorKind.set('forbidden');
          return;
        }
        this.errorKind.set('generic');
        this.errorDetail.set(
          messageErreur(err, this.translate.instant('admin.modules.viewer.loadError'))
        );
      },
    });
  }

  private demarrerKeepalive(moduleId: number, expiresInSec: number): void {
    this.arreterKeepalive();
    const intervalMs = Math.max(60_000, Math.floor((expiresInSec || 3600) * 0.75) * 1000);
    this.keepaliveTimer = setInterval(() => {
      if (document.visibilityState === 'hidden') return;
      this.ouvrirEtAmorcerSession(moduleId).subscribe({
        error: () => {
          // Silencieux : l'utilisateur pourra toujours recharger si la session principale a expiré.
        },
      });
    }, intervalMs);
  }

  private arreterKeepalive(): void {
    if (this.keepaliveTimer !== null) {
      clearInterval(this.keepaliveTimer);
      this.keepaliveTimer = null;
    }
  }

  private gererMessageIframe(event: MessageEvent): void {
    if (!this.currentModuleOrigin || event.origin !== this.currentModuleOrigin) return;
    const frameWindow = this.moduleIframe()?.nativeElement?.contentWindow;
    if (!frameWindow || event.source !== frameWindow) return;
    const data = event.data;
    if (!data || typeof data !== 'object' || typeof data.type !== 'string') return;
    const targetOrigin = this.currentModuleOrigin;

    if (data.type === 'cicada:module:session-expired') {
      const mod = this.module();
      if (!mod) return;
      this.ouvrirEtAmorcerSession(mod.id).subscribe({
        next: () => {
          const source = event.source as Window | null;
          source?.postMessage(
            { type: 'cicada:host:session-refreshed', moduleCode: mod.code },
            targetOrigin
          );
        },
        error: () => {
          this.chargerModule();
        },
      });
      return;
    }

    if (data.type === 'cicada:module:request-access') {
      const mod = this.module();
      if (!mod) return;
      const resourceId = typeof data.resourceId === 'string' ? data.resourceId.trim().slice(0, 120) : '';
      if (!resourceId) return;
      const resourceLabel = typeof data.resourceLabel === 'string' ? data.resourceLabel.trim().slice(0, 255) : '';
      const dialogRef = this.dialog.open<
        ModuleAccessRequestDialogComponent,
        ModuleAccessRequestDialogData,
        boolean
      >(ModuleAccessRequestDialogComponent, {
        width: '520px',
        data: {
          moduleCode: mod.code,
          moduleName: mod.name,
          resourceId,
          resourceLabel: resourceLabel || undefined,
        },
      });
      dialogRef.afterClosed().subscribe((submitted) => {
        if (submitted) {
          frameWindow.postMessage(
            {
              type: 'cicada:host:access-requested',
              moduleCode: mod.code,
              resourceId,
            },
            targetOrigin
          );
        }
      });
      return;
    }

    if (data.type === 'cicada:module:navigate-home') {
      void this.router.navigate(['/accueil']);
      return;
    }

    if (data.type === 'cicada:module:navigate-admin-modules' && this.isSuperAdmin()) {
      void this.router.navigate(['/administration/modules']);
      return;
    }

    if (data.type === 'cicada:module:reload') {
      this.chargerModule();
      return;
    }

    if (data.type === 'cicada:module:navigate-requests') {
      void this.router.navigate(['/mes-demandes']);
      return;
    }

    if (data.type === 'cicada:module:notify' && typeof data.message === 'string') {
      const texte = data.message.trim().slice(0, 300);
      if (!texte) return;
      const duree = typeof data.duration === 'number'
        ? Math.max(1500, Math.min(data.duration, 8000))
        : 3500;
      this.snackBar.open(texte, '', { duration: duree });
    }
  }

  demanderAcces(): void {
    const mod = this.module();
    if (!mod) return;
    const dialogRef = this.dialog.open<
      ModuleAccessRequestDialogComponent,
      ModuleAccessRequestDialogData,
      boolean
    >(ModuleAccessRequestDialogComponent, {
      width: '520px',
      data: {
        moduleCode: mod.code,
        moduleName: mod.name,
      },
    });
    dialogRef.afterClosed().subscribe((submitted) => {
      if (submitted) {
        this.chargerModule();
      }
    });
  }

  statusLabelKey(): string {
    const status = this.module()?.container_status || 'installed';
    return `admin.modules.docker.status.${status}`;
  }
}
