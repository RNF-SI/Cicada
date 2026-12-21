import { ChangeDetectionStrategy, Component, booleanAttribute, computed, input } from '@angular/core';
import { RouterLink } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';
import { SuiviPoursuiviDans } from '../../../../core/models/admin.model';

/**
 * #803 — Un seul suivi par rang : sur une version dont le suivi se poursuit
 * dans une version plus récente du même rang, les pages de suivi ne montrent
 * plus de saisie mais renvoient vers la même page de la version qui le porte.
 *
 * `brouillon` : le cas inverse, une nouvelle version en cours de rédaction.
 * Son suivi est encore porté par la version en vigueur (il n'y passe qu'à la
 * validation) : ses pages affichent celui de la version en vigueur, en lecture
 * (`chargerPlansDuSuivi()`), et le bandeau dit d'où il vient, où il se saisit
 * et ce qui changera à la validation.
 */
@Component({
  selector: 'app-suivi-poursuivi-banner',
  standalone: true,
  imports: [RouterLink, TranslateModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (suite(); as s) {
      <div class="lock-banner" role="status"
           [attr.data-testid]="brouillon() ? 'suivi-en-vigueur' : 'suivi-poursuivi'">
        <i class="fi" [class.fi-rr-arrow-right]="!brouillon()" [class.fi-rr-arrow-left]="brouillon()"></i>
        <div class="lock-banner-content">
          <span class="lock-banner-title">{{ cle() + '.title' | translate: { version: s.version } }}</span>
          <span class="lock-banner-text">
            {{ cle() + '.text' | translate: { version: s.version, nom: s.nom } }}
          </span>
          @if (brouillon()) {
            <span class="lock-banner-text" data-testid="suivi-en-vigueur-validation">
              {{ cle() + '.validation' | translate: { version: s.version } }}
            </span>
          }
          <a class="link-default"
             [attr.data-testid]="brouillon() ? 'suivi-en-vigueur-lien' : 'suivi-poursuivi-lien'"
             [routerLink]="lien()">
            {{ cle() + '.link' | translate: { version: s.version } }}
          </a>
        </div>
      </div>
    }
  `,
})
export class SuiviPoursuiviBannerComponent {
  /** Version qui porte le suivi (`plan.suivi_poursuivi_dans`, ou `plan.suivi_en_vigueur_dans` en brouillon). */
  suite = input<SuiviPoursuiviDans | null | undefined>(null);
  /** Page de suivi de cette version à ouvrir (bilan, suivi-actions, ou chemin
   *  plus précis : suivi-actions/saisie/42/2026). */
  page = input<string>('suivi-actions');
  /** Le plan affiché est le brouillon d'une nouvelle version (`suivi_en_vigueur_dans`). */
  brouillon = input(false, { transform: booleanAttribute });

  /** Un segment par élément : `routerLink` encoderait les « / » d'un segment. */
  protected lien = computed(() => ['/plans', this.suite()?.slug ?? '', ...this.page().split('/')]);

  protected cle = computed(() =>
    this.brouillon() ? 'plans.suivis.enVigueurBanner' : 'plans.suivis.poursuiviBanner');
}
