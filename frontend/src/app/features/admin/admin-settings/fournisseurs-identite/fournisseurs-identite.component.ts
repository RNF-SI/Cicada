import { ChangeDetectionStrategy, Component, OnInit, inject, output, signal, viewChild } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

import { AuthService } from '../../../../core/services/auth.service';
import {
  FournisseurIdentite,
  FournisseursIdentiteService,
} from '../../../../core/services/fournisseurs-identite.service';
import { CheckboxComponent } from '../../../../shared/components/checkbox/checkbox.component';
import { ConfirmDialogComponent, ConfirmDialogData } from '../../../../shared/components/confirm-dialog/confirm-dialog.component';
import { TagComponent } from '../../../../shared/components/tag/tag.component';
import { FournisseurDialogComponent, FournisseurDialogData } from './fournisseur-dialog/fournisseur-dialog.component';

/**
 * #690 — Fournisseurs d'identité de l'instance (Keycloak, Entra ID…), dans
 * Administration › Paramètres › Connexion.
 *
 * Chaque fournisseur actif ajoute un bouton « Se connecter avec … » à la page
 * de connexion. Le formulaire identifiant / mot de passe peut être masqué ;
 * le serveur refuse de le faire si plus personne ne pourrait entrer.
 */
@Component({
  selector: 'app-fournisseurs-identite',
  standalone: true,
  imports: [
    MatButtonModule, MatDialogModule, MatProgressSpinnerModule, MatSnackBarModule,
    TranslateModule, TagComponent, CheckboxComponent,
  ],
  templateUrl: './fournisseurs-identite.component.html',
  styleUrl: './fournisseurs-identite.component.scss',
  changeDetection: ChangeDetectionStrategy.Eager,
})
export class FournisseursIdentiteComponent implements OnInit {
  private readonly service = inject(FournisseursIdentiteService);
  private readonly authService = inject(AuthService);
  private readonly dialog = inject(MatDialog);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);

  /** #951 — un réglage de connexion a changé (le résumé de l'onglet se relit). */
  readonly connexionChangee = output<void>();

  readonly fournisseurs = signal<FournisseurIdentite[]>([]);
  readonly chargement = signal(true);
  readonly erreurChargement = signal(false);
  /** Formulaire identifiant / mot de passe affiché sur la page de connexion. */
  readonly motDePasse = signal(true);
  readonly erreurMotDePasse = signal<string | null>(null);
  readonly enregistrementMotDePasse = signal(false);
  private readonly caseMotDePasse = viewChild<CheckboxComponent>('caseMotDePasse');
  /** Résultat du dernier test, par fournisseur. */
  readonly tests = signal<Record<number, { ok: boolean; detail?: string }>>({});

  ngOnInit(): void {
    this.charger();
  }

  charger(): void {
    this.chargement.set(true);
    this.erreurChargement.set(false);
    this.service.liste().subscribe({
      next: liste => {
        this.fournisseurs.set(liste);
        this.chargement.set(false);
      },
      error: () => {
        this.chargement.set(false);
        this.erreurChargement.set(true);
      },
    });
    this.authService.getLoginModeFrais().subscribe(mode => this.motDePasse.set(mode.mot_de_passe !== false));
  }

  ouvrir(fournisseur?: FournisseurIdentite): void {
    const data: FournisseurDialogData = {
      fournisseur: fournisseur ?? null,
      racine: window.location.origin,
    };
    this.dialog
      .open<FournisseurDialogComponent, FournisseurDialogData, FournisseurIdentite>(FournisseurDialogComponent, {
        width: '1300px', maxWidth: '95vw', maxHeight: '90vh', data,
      })
      .afterClosed()
      .subscribe(enregistre => {
        if (enregistre) {
          this.notifier(fournisseur ? 'modifie' : 'cree');
          this.connexionChangee.emit();
          this.charger();
        }
      });
  }

  basculer(fournisseur: FournisseurIdentite): void {
    this.service.modifier(fournisseur.id, { actif: !fournisseur.actif }).subscribe({
      next: () => {
        this.notifier(fournisseur.actif ? 'desactive' : 'active');
        this.connexionChangee.emit();
        this.charger();
      },
      error: (err: HttpErrorResponse) => this.notifierErreur(err),
    });
  }

  tester(fournisseur: FournisseurIdentite): void {
    this.service.tester(fournisseur.id).subscribe({
      next: r => this.tests.update(t => ({ ...t, [fournisseur.id]: { ok: r.ok, detail: r.detail } })),
      error: () => this.tests.update(t => ({ ...t, [fournisseur.id]: { ok: false } })),
    });
  }

  supprimer(fournisseur: FournisseurIdentite): void {
    const data: ConfirmDialogData = {
      title: this.translate.instant('admin.settings.fournisseurs.suppression.titre'),
      message: this.translate.instant('admin.settings.fournisseurs.suppression.message', {
        libelle: fournisseur.libelle, comptes: fournisseur.comptes_lies,
      }),
      confirmText: this.translate.instant('common.actions.delete'),
      cancelText: this.translate.instant('common.actions.cancel'),
      destructive: true,
    };
    this.dialog.open<ConfirmDialogComponent, ConfirmDialogData, boolean>(ConfirmDialogComponent, { data })
      .afterClosed().subscribe(oui => {
        if (!oui) {
          return;
        }
        this.service.supprimer(fournisseur.id).subscribe({
          next: () => {
            this.notifier('supprime');
            this.connexionChangee.emit();
            this.charger();
          },
          error: (err: HttpErrorResponse) => this.notifierErreur(err),
        });
      });
  }

  changerMotDePasse(affiche: boolean): void {
    this.erreurMotDePasse.set(null);
    this.enregistrementMotDePasse.set(true);
    this.service.formulaireMotDePasse(affiche).subscribe({
      next: r => {
        this.enregistrementMotDePasse.set(false);
        this.motDePasse.set(r.affiche);
        this.notifier(r.affiche ? 'motDePasseAffiche' : 'motDePasseMasque');
        this.connexionChangee.emit();
      },
      error: (err: HttpErrorResponse) => {
        this.enregistrementMotDePasse.set(false);
        // La case revient à son état réel : le serveur a refusé. Elle a changé
        // d'état d'elle-même au clic, sans que le signal bouge : on la remet.
        this.motDePasse.set(!affiche);
        const case_ = this.caseMotDePasse();
        if (case_) {
          case_.checked = !affiche;
        }
        this.erreurMotDePasse.set(err.error?.detail ?? this.translate.instant('admin.settings.fournisseurs.messages.erreur'));
      },
    });
  }

  private notifier(cle: string): void {
    this.snackBar.open(this.translate.instant(`admin.settings.fournisseurs.messages.${cle}`),
      this.translate.instant('common.actions.close'), { duration: 4000 });
  }

  private notifierErreur(err: HttpErrorResponse): void {
    const detail = err.error?.detail ?? (err.error && typeof err.error === 'object'
      ? Object.values(err.error as Record<string, unknown>).flat().join(' ') : null);
    this.snackBar.open(detail || this.translate.instant('admin.settings.fournisseurs.messages.erreur'),
      this.translate.instant('common.actions.close'), { duration: 6000 });
  }
}
