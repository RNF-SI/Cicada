import { ChangeDetectionStrategy, Component, OnInit, effect, inject, input, output, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatSnackBar } from '@angular/material/snack-bar';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

import { AnnonceMiseAJourService } from '../../../../core/services/annonce-mise-a-jour.service';
import { GestionAnnonce, SystemUpdateService } from '../../../../core/services/system-update.service';
import { CheckboxComponent } from '../../../../shared/components/checkbox/checkbox.component';
import { FormFieldComponent } from '../../../../shared/components/form-field/form-field.component';
import { messageErreur } from '../../../../shared/utils/erreur-api';

const deux = (n: number) => String(n).padStart(2, '0');

/** Prochaine heure pleine, au moins une heure plus tard : un défaut qui laisse le temps de prévenir. */
export function heureParDefaut(maintenant = new Date()): Date {
  const d = new Date(maintenant);
  d.setHours(d.getHours() + 2, 0, 0, 0);
  return d;
}

/**
 * #938 — Annoncer une mise à jour à tous les utilisateurs : date, heure,
 * durée, message, notification. Bloc de la page *Administration › Mise à jour*.
 */
@Component({
  selector: 'app-admin-annonce',
  standalone: true,
  imports: [FormsModule, MatButtonModule, TranslateModule, CheckboxComponent, FormFieldComponent],
  templateUrl: './admin-annonce.component.html',
  styleUrl: './admin-annonce.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class AdminAnnonceComponent implements OnInit {
  private readonly systemUpdate = inject(SystemUpdateService);
  private readonly bandeau = inject(AnnonceMiseAJourService);
  private readonly snackBar = inject(MatSnackBar);
  private readonly translate = inject(TranslateService);

  /** État lu au serveur, transmis à la page (confirmation du bouton « Mettre à jour »). */
  readonly etatChange = output<GestionAnnonce>();

  /**
   * #974 — texte de base du message : la version disponible et son résumé,
   * rédigé par RNF. Il pré-remplit un message vide, une fois ; le super admin
   * le relit et l'adapte avant de publier.
   */
  readonly texteDeBase = input<string | null>(null);
  private prerempli = false;

  readonly etat = signal<GestionAnnonce | null>(null);
  readonly enCours = signal(false);
  readonly erreur = signal<string | null>(null);

  readonly date = signal('');
  readonly heure = signal('');
  readonly duree = signal(15);
  readonly message = signal('');
  readonly notifier = signal(true);
  readonly email = signal(false);

  constructor() {
    effect(() => {
      const texte = this.texteDeBase();
      const etat = this.etat();
      // Après lecture de l'annonce : une annonce en vigueur garde son message.
      if (!texte || !etat || etat.annonce || this.prerempli) return;
      this.prerempli = true;
      if (!untracked(this.message).trim()) this.message.set(texte);
    });
  }

  ngOnInit(): void {
    const d = heureParDefaut();
    this.date.set(`${d.getFullYear()}-${deux(d.getMonth() + 1)}-${deux(d.getDate())}`);
    this.heure.set(`${deux(d.getHours())}:${deux(d.getMinutes())}`);
    this.charger();
  }

  charger(): void {
    this.systemUpdate.getAnnonce().subscribe({
      next: etat => this.poser(etat),
      error: () => this.etat.set(null),
    });
  }

  /** Date et heure de l'annonce en vigueur, en clair. */
  quand(iso: string | undefined): string {
    if (!iso) return '';
    const d = new Date(iso);
    return `${d.toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' })} `
      + `${this.translate.instant('admin.update.annonce.a')} ${deux(d.getHours())} h ${deux(d.getMinutes())}`;
  }

  publier(): void {
    this.erreur.set(null);
    const debut = new Date(`${this.date()}T${this.heure()}`);
    if (!this.date() || !this.heure() || Number.isNaN(debut.getTime())) {
      this.erreur.set(this.translate.instant('admin.update.annonce.dateRequise'));
      return;
    }
    this.enCours.set(true);
    this.systemUpdate.publierAnnonce({
      debut: debut.toISOString(),
      duree_minutes: Number(this.duree()),
      message: this.message(),
      notifier: this.notifier(),
      email: this.notifier() && this.email(),
    }).subscribe({
      next: etat => {
        this.enCours.set(false);
        this.poser(etat);
        this.bandeau.rafraichir();
        this.snackBar.open(
          this.translate.instant(etat.notifies ? 'admin.update.annonce.publieeNotifiee' : 'admin.update.annonce.publiee',
            { n: etat.notifies }),
          this.translate.instant('common.actions.close'), { duration: 6000 });
      },
      error: err => {
        this.enCours.set(false);
        this.erreur.set(messageErreur(err, this.translate.instant('admin.update.annonce.erreur'), {
          debut: this.translate.instant('admin.update.annonce.champs.date'),
          duree_minutes: this.translate.instant('admin.update.annonce.champs.duree'),
        }));
      },
    });
  }

  retirer(): void {
    if (!confirm(this.translate.instant('admin.update.annonce.confirmerRetrait'))) return;
    this.enCours.set(true);
    this.systemUpdate.retirerAnnonce().subscribe({
      next: etat => {
        this.enCours.set(false);
        this.poser(etat);
        this.bandeau.rafraichir();
        this.snackBar.open(this.translate.instant('admin.update.annonce.retiree'),
          this.translate.instant('common.actions.close'), { duration: 5000 });
      },
      error: err => {
        this.enCours.set(false);
        this.erreur.set(messageErreur(err, this.translate.instant('admin.update.annonce.erreur')));
      },
    });
  }

  private poser(etat: GestionAnnonce): void {
    this.etat.set(etat);
    this.etatChange.emit(etat);
  }
}
