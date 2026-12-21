import { Component, input } from '@angular/core';
import { TranslateModule } from '@ngx-translate/core';

export interface ApercuPression {
  libelle: string;
  /** Ce que la modification fait de cette pression sous cet enjeu. */
  etat?: 'ajoutee' | 'retiree';
}

/** Un enjeu de l'aperçu : le facteur d'influence et ses pressions sous lui. */
export interface ApercuEnjeu {
  enjeu: string;
  facteur: string;
  /** L'intitulé du facteur change sous cet enjeu. */
  modifie?: boolean;
  /** Le facteur devient, sous cet enjeu, un facteur à part. */
  duplique?: boolean;
  /** Le facteur disparaît de cet enjeu. */
  retire?: boolean;
  pressions: ApercuPression[];
}

/**
 * #953 — Aperçu d'un facteur d'influence sous chacun de ses enjeux, pour
 * comparer l'arborescence actuelle et celle qu'une modification propose.
 * Ce qui change est marqué en toutes lettres (« ajoutée », « retirée »,
 * « modifié », « dupliqué », « retiré »), jamais par la seule couleur.
 *
 * @example
 * <app-arbo-apercu [titre]="'Arborescence proposée'" [lignes]="apercu"></app-arbo-apercu>
 */
@Component({
  selector: 'app-arbo-apercu',
  standalone: true,
  imports: [TranslateModule],
  templateUrl: './arbo-apercu.component.html',
  styleUrl: './arbo-apercu.component.scss',
})
export class ArboApercuComponent {
  readonly titre = input('');
  readonly lignes = input.required<ApercuEnjeu[]>();
}
