import { ChangeDetectionStrategy, Component, OnInit, computed, effect, inject, untracked } from '@angular/core';
import { RouterLink } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';

import { NouveautesService } from '../../core/services/nouveautes.service';
import { HeaderComponent } from '../../shared/components/header/header.component';
import { renderMarkdown } from '../../shared/utils/markdown.utils';

/**
 * #974 — Page « Nouveautés » : un court résumé des dernières versions
 * installées, la plus récente en tête, avec le lien vers leurs notes
 * détaillées. Les résumés sont livrés avec le code : la page s'affiche même
 * sans accès à GitHub. L'ouvrir vaut lecture du bandeau « Quoi de neuf ».
 */
@Component({
  selector: 'app-nouveautes-page',
  standalone: true,
  imports: [RouterLink, TranslateModule, HeaderComponent],
  templateUrl: './nouveautes-page.component.html',
  styleUrl: './nouveautes-page.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class NouveautesPageComponent implements OnInit {
  private readonly nouveautes = inject(NouveautesService);

  readonly etat = this.nouveautes.etat;
  readonly versions = computed(() => (this.etat()?.versions ?? []).map(v => ({
    ...v,
    html: v.resume ? renderMarkdown(v.resume) : null,
  })));

  constructor() {
    effect(() => {
      if (this.etat()?.a_voir) untracked(() => this.nouveautes.marquerVues());
    });
  }

  ngOnInit(): void {
    this.nouveautes.charger();
  }
}
