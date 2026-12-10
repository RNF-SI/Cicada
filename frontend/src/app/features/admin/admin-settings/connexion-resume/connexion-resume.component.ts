import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { TranslateModule, TranslateService } from '@ngx-translate/core';

import { AuthService } from '../../../../core/services/auth.service';
import { LoginMode } from '../../../../core/models/user.model';

const CLE = 'admin.settings.connexion.resume';

export interface ResumeConnexion {
  /** Comment on entre aujourd'hui, en une phrase. */
  phrase: string;
  /** Personne ne peut entrer (formulaire masqué, aucun fournisseur actif). */
  alerte: boolean;
  /** Mode GeoNature actif : UsersHub est revérifié au renouvellement de session. */
  geonature: boolean;
}

/**
 * #951 — Comment on se connecte à l'instance, déduit des trois réglages en
 * vigueur (mode GeoNature, fournisseurs actifs, formulaire de mot de passe),
 * tels que la page de connexion les lit (`/auth/mode/`).
 */
export function resumeConnexion(mode: LoginMode, translate: TranslateService): ResumeConnexion {
  const t = (cle: string, params?: object) => translate.instant(`${CLE}.${cle}`, params);
  const geonature = mode.mode === 'geonature';
  const formulaire = mode.mot_de_passe !== false;
  const fournisseurs = mode.fournisseurs ?? [];
  const comptes = geonature ? t('comptesGeonature', { libelle: mode.libelle ?? '' }) : t('comptesCicada');
  const boutons = fournisseurs.map(f => t('bouton', { libelle: f.libelle })).join(t('ou'));

  let phrase: string;
  if (formulaire) {
    phrase = fournisseurs.length ? t('formulaireEtBoutons', { comptes, boutons }) : t('formulaireSeul', { comptes });
  } else {
    phrase = fournisseurs.length ? t('boutonsSeuls', { boutons }) : t('personne');
  }
  return { phrase, alerte: !formulaire && !fournisseurs.length, geonature };
}

/**
 * #951 — En tête de l'onglet « Connexion » : comment on entre aujourd'hui.
 * Les sections de l'onglet appellent `recharger()` après chaque changement.
 */
@Component({
  selector: 'app-connexion-resume',
  standalone: true,
  imports: [TranslateModule],
  templateUrl: './connexion-resume.component.html',
  styleUrl: './connexion-resume.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ConnexionResumeComponent implements OnInit {
  private readonly authService = inject(AuthService);
  private readonly translate = inject(TranslateService);

  readonly resume = signal<ResumeConnexion | null>(null);

  ngOnInit(): void {
    this.recharger();
  }

  recharger(): void {
    this.authService.getLoginModeFrais().subscribe(mode => this.resume.set(resumeConnexion(mode, this.translate)));
  }
}
