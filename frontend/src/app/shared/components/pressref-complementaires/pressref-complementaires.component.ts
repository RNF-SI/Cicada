import { ChangeDetectionStrategy, Component, computed, input, model, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatAutocompleteModule, MatAutocompleteSelectedEvent } from '@angular/material/autocomplete';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { TranslateModule } from '@ngx-translate/core';

import {
  NomenclatureGroup,
  NomenclatureOption,
  buildNomenclatureGroups,
  getNomenclatureDepth,
  parseNomenclatureDefinition,
} from '../../utils/nomenclature-autocomplete.utils';

/**
 * #929 — Codes PressRef complémentaires d'une pression.
 *
 * Le code principal (choisi à part) fait les regroupements : Bilan, exports
 * par catégorie, exploration. Les codes complémentaires précisent la pression
 * sans changer son intitulé. Le principal n'est pas proposé ici ; un code
 * choisi disparaît de la liste.
 */
@Component({
  selector: 'app-pressref-complementaires',
  standalone: true,
  imports: [FormsModule, MatAutocompleteModule, MatFormFieldModule, MatInputModule, TranslateModule],
  templateUrl: './pressref-complementaires.component.html',
  styleUrl: './pressref-complementaires.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class PressrefComplementairesComponent {
  /** Toute la nomenclature PressRef (TYPE_PRESSION). */
  readonly options = input<NomenclatureOption[]>([]);
  /** Code principal de la pression, exclu des choix. */
  readonly principalId = input<number | null | undefined>(null);
  /** Identifiants des codes complémentaires retenus. */
  readonly selection = model<number[]>([]);

  readonly recherche = signal('');
  readonly getDepth = getNomenclatureDepth;
  readonly parseDefinition = parseNomenclatureDefinition;

  readonly choisis = computed<NomenclatureOption[]>(() => {
    const parId = new Map(this.options().map((o) => [o.id_nomenclature, o]));
    return this.selection()
      .map((id) => parId.get(id))
      .filter((o): o is NomenclatureOption => !!o);
  });

  readonly groupes = computed<NomenclatureGroup[]>(() => {
    const exclus = new Set([...this.selection(), this.principalId() ?? -1]);
    const disponibles = this.options().filter((o) => !exclus.has(o.id_nomenclature));
    return buildNomenclatureGroups(disponibles, this.recherche(), { searchInDefinition: true });
  });

  ajouter(event: MatAutocompleteSelectedEvent, champ: HTMLInputElement): void {
    const option = event.option.value as NomenclatureOption;
    if (!this.selection().includes(option.id_nomenclature)) {
      this.selection.set([...this.selection(), option.id_nomenclature]);
    }
    this.recherche.set('');
    champ.value = '';
  }

  retirer(id: number): void {
    this.selection.set(this.selection().filter((x) => x !== id));
  }
}
