import { Component, OnInit, inject, signal, computed, ChangeDetectionStrategy } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { map } from 'rxjs';

import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import {
  FilterDropdownComponent,
  FilterOptionListComponent,
  FilterPanelDirective,
  FilterOption,
} from '../../../shared/components/filters';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

interface LogFile { name: string; size: number; }
interface LogContent { file: string; lines: string[]; returned: number; total: number; truncated: boolean; }

/**
 * #456 — Consultation des FICHIERS de logs serveur (django.log / error.log /
 * audit.log) par le super_admin, depuis l'interface (complément de #384 qui les
 * expose sur l'hôte). Distinct de la page « Logs erreurs » (qui liste les
 * ErrorLog enregistrés en base). Lecture seule.
 */
@Component({
  selector: 'app-admin-server-logs',
  standalone: true,
  imports: [
    FormsModule,
    MatButtonModule,
    MatProgressSpinnerModule,
    MatSnackBarModule,
    TranslateModule,
    FilterDropdownComponent,
    FilterOptionListComponent,
    FilterPanelDirective
],
  templateUrl: './admin-server-logs.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrl: './admin-server-logs.component.scss',
})
export class AdminServerLogsComponent implements OnInit {
  private readonly http = inject(HttpClient);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);
  private readonly apiUrl = '/api/admin/logs/';

  readonly files = signal<LogFile[]>([]);
  readonly logDir = signal<string>('');
  readonly selectedFile = signal<string | null>(null);
  readonly content = signal<LogContent | null>(null);
  readonly isLoading = signal(false);
  readonly errorMessage = signal<string | null>(null);

  level = signal<string>('');
  lines = signal<number>(300);
  // #592 — options au format du kit UI. La valeur « tout » n'est plus une entrée à
  // chaîne vide : c'est la ligne `allLabel` du composant, qui vide la sélection.
  // #899 — niveaux en français (la valeur envoyée au serveur reste le code
  // du journal) ; relus quand les traductions arrivent.
  private static readonly NIVEAUX = ['ERROR', 'WARNING', 'INFO'];
  readonly levelOptions = toSignal(
    this.translate.stream(AdminServerLogsComponent.NIVEAUX.map(n => `admin.serverLogs.levels.${n}`)).pipe(
      map((t: Record<string, string>): FilterOption<string>[] => AdminServerLogsComponent.NIVEAUX.map(
        value => ({ value, label: t[`admin.serverLogs.levels.${value}`] })))),
    { initialValue: [] as FilterOption<string>[] });

  readonly lineOptions: FilterOption<number>[] = [100, 300, 500, 1000].map((n) => ({
    value: n,
    label: String(n),
  }));

  /** Fichiers de log disponibles, au format du kit UI. */
  readonly fileOptions = computed<FilterOption<string>[]>(() =>
    this.files().map((f) => ({
      value: f.name,
      label: `${f.name} (${this.formatSize(f.size)})`,
    })),
  );

  /** Adaptations vers/depuis le tableau attendu par `app-filter-option-list`. */
  readonly fileSelection = computed<string[]>(() => {
    const f = this.selectedFile();
    return f ? [f] : [];
  });

  readonly levelSelection = computed<string[]>(() => (this.level() ? [this.level()] : []));
  readonly lineSelection = computed<number[]>(() => [this.lines()]);

  onFileSelection(values: string[]): void {
    if (values[0]) {
      this.selectFile(values[0]);
    }
  }

  onLevelSelection(values: string[]): void {
    this.onLevelChange(values[0] ?? '');
  }

  onLinesSelection(values: number[]): void {
    if (values[0]) {
      this.onLinesChange(values[0]);
    }
  }

  ngOnInit(): void {
    this.loadFiles();
  }

  loadFiles(): void {
    this.isLoading.set(true);
    this.errorMessage.set(null);
    this.http.get<{ log_dir: string; files: LogFile[] }>(this.apiUrl).subscribe({
      next: (res) => {
        this.files.set(res.files);
        this.logDir.set(res.log_dir);
        this.isLoading.set(false);
        if (!this.selectedFile() && res.files.length) {
          const def = res.files.find(f => f.name === 'error.log') ?? res.files[0];
          this.selectFile(def.name);
        }
      },
      error: () => {
        this.errorMessage.set(this.translate.instant('admin.serverLogs.loadError'));
        this.isLoading.set(false);
      },
    });
  }

  selectFile(name: string): void {
    this.selectedFile.set(name);
    this.loadContent();
  }

  loadContent(): void {
    const file = this.selectedFile();
    if (!file) return;
    this.isLoading.set(true);
    this.errorMessage.set(null);
    let params = `?file=${encodeURIComponent(file)}&lines=${this.lines()}`;
    if (this.level()) params += `&level=${encodeURIComponent(this.level())}`;
    this.http.get<LogContent>(`${this.apiUrl}${params}`).subscribe({
      next: (res) => {
        this.content.set(res);
        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set(this.translate.instant('admin.serverLogs.loadError'));
        this.isLoading.set(false);
      },
    });
  }

  onLevelChange(value: string): void {
    this.level.set(value);
    this.loadContent();
  }

  onLinesChange(value: number): void {
    this.lines.set(Number(value) || 300);
    this.loadContent();
  }

  download(): void {
    const file = this.selectedFile();
    if (!file) return;
    this.http.get(`${this.apiUrl}?file=${encodeURIComponent(file)}&download=1`, { responseType: 'blob' })
      .subscribe({
        next: (blob) => {
          const url = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = url;
          a.download = file;
          a.click();
          URL.revokeObjectURL(url);
        },
        error: () => {
          this.snackBar.open(
            this.translate.instant('admin.serverLogs.downloadError'),
            this.translate.instant('common.actions.close'),
            { duration: 3000 }
          );
        },
      });
  }

  /** Classe CSS d'une ligne selon le niveau détecté (coloration). */
  lineClass(line: string): string {
    if (/\bERROR\b|\bCRITICAL\b/.test(line)) return 'log-line--error';
    if (/\bWARNING\b/.test(line)) return 'log-line--warning';
    return '';
  }

  formatSize(bytes: number): string {
    if (bytes < 1024) return `${bytes} o`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} Ko`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} Mo`;
  }
}
