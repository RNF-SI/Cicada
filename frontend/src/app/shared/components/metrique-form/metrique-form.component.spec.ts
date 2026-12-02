import { ComponentFixture, TestBed } from '@angular/core/testing';
import { TranslateModule, TranslateLoader } from '@ngx-translate/core';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { Observable, of } from 'rxjs';
import { MetriqueFormComponent } from './metrique-form.component';
import { MetriqueFormData } from '../../../core/models/enjeu.model';
import { blankMetriqueFormData, buildMetriqueGridFields } from '../../utils/metrique-form.util';

class FakeTranslateLoader implements TranslateLoader {
  getTranslation(_lang: string): Observable<Record<string, never>> {
    return of({});
  }
}

function freshMetrique(): MetriqueFormData {
  return {
    nom_metrique: '',
    type_metrique: null,
    unite: '',
    bloc_intitule: '',
    ponderation: null,
    etat_reference: '',
    scores: {
      1: { inf: null, sup: 10, val: null, label: '' },
      2: { inf: 10, sup: 20, val: null, label: '' },
      3: { inf: 20, sup: 30, val: null, label: '' },
      4: { inf: 30, sup: 40, val: null, label: '' },
      5: { inf: 40, sup: null, val: null, label: '' },
    },
    sens_variation: 'CROISSANT',
    score_1_sup_inclusive: true,
    score_2_sup_inclusive: true,
    score_3_sup_inclusive: false,
    score_4_sup_inclusive: true,
    has_score1_optional_bound: false,
    has_score5_optional_bound: false,
  };
}

describe('MetriqueFormComponent', () => {
  let component: MetriqueFormComponent;
  let fixture: ComponentFixture<MetriqueFormComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [
        MetriqueFormComponent,
        NoopAnimationsModule,
        TranslateModule.forRoot({ loader: { provide: TranslateLoader, useClass: FakeTranslateLoader } }),
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(MetriqueFormComponent);
    component = fixture.componentInstance;
    component.metrique = freshMetrique();
    fixture.detectChanges();
  });

  describe('mainBlock (vue flat du bloc principal)', () => {
    it('expose les valeurs des scores depuis metrique.scores[N]', () => {
      const block = component.mainBlock;
      expect(block.score_1_sup).toBe(10);
      expect(block.score_2_inf).toBe(10);
      expect(block.score_5_inf).toBe(40);
      expect(block.sens_variation).toBe('CROISSANT');
    });

    it('propage les changements vers metrique.scores[N]', () => {
      const updated = { ...component.mainBlock, score_3_inf: 25 };
      component.onMainBlockChange(updated);
      expect(component.metrique.scores[3].inf).toBe(25);
    });

    it('propage le sens de variation', () => {
      component.onMainBlockChange({ ...component.mainBlock, sens_variation: 'DECROISSANT' });
      expect(component.metrique.sens_variation).toBe('DECROISSANT');
    });
  });

  describe('blocs complémentaires (#247)', () => {
    it('démarre avec aucun bloc complémentaire', () => {
      expect(component.blocks.length).toBe(0);
    });

    it('addBlock() ajoute un bloc OR / CROISSANT vide', () => {
      component.addBlock();
      expect(component.blocks.length).toBe(1);
      expect(component.blocks[0].position).toBe(1);
      expect(component.blocks[0].logical_op).toBe('OR');
      expect(component.blocks[0].sens_variation).toBe('CROISSANT');
      expect(component.blocks[0].group_open).toBe(0);
      expect(component.blocks[0].group_close).toBe(0);
      // Intitulé/unité du bloc initialisés vides.
      expect(component.blocks[0].intitule).toBe('');
      expect(component.blocks[0].unite).toBe('');
    });

    it('addBlock() x3 numérote les positions correctement', () => {
      component.addBlock();
      component.addBlock();
      component.addBlock();
      expect(component.blocks.map(b => b.position)).toEqual([1, 2, 3]);
    });

    it('removeBlock() renumérote les positions restantes', () => {
      component.addBlock();
      component.addBlock();
      component.addBlock();
      component.removeBlock(1);
      expect(component.blocks.length).toBe(2);
      expect(component.blocks.map(b => b.position)).toEqual([1, 2]);
    });

    it('setBlockLogicalOp() change l\'opérateur', () => {
      component.addBlock();
      component.setBlockLogicalOp(0, 'AND');
      expect(component.blocks[0].logical_op).toBe('AND');
    });

    it('toggleParensOpen() bascule group_open entre 0 et 1', () => {
      component.addBlock();
      expect(component.blocks[0].group_open).toBe(0);
      component.toggleParensOpen(0);
      expect(component.blocks[0].group_open).toBe(1);
      component.toggleParensOpen(0);
      expect(component.blocks[0].group_open).toBe(0);
    });

    it('toggleParensClose() bascule group_close', () => {
      component.addBlock();
      component.toggleParensClose(0);
      expect(component.blocks[0].group_close).toBe(1);
    });
  });

  describe('événements', () => {
    it('émet delete au clic corbeille', () => {
      const spy = jest.fn();
      component.delete.subscribe(spy);
      component.onMetriqueDelete();
      expect(spy).toHaveBeenCalled();
    });

    it('émet metriqueChange après modification du bloc principal', () => {
      const spy = jest.fn();
      component.metriqueChange.subscribe(spy);
      component.onMainBlockChange({ ...component.mainBlock, score_1_sup: 15 });
      expect(spy).toHaveBeenCalledWith(component.metrique);
    });

    it('émet metriqueChange après ajout d\'un bloc', () => {
      const spy = jest.fn();
      component.metriqueChange.subscribe(spy);
      component.addBlock();
      expect(spy).toHaveBeenCalled();
    });
  });

  describe('blockLabel — intitulé (unité)', () => {
    it('affiche « intitulé (unité) » pour le bloc principal', () => {
      component.metrique.bloc_intitule = 'hauteur';
      component.metrique.unite = 'm';
      expect(component.blockLabel(0)).toBe('hauteur (m)');
    });

    it('affiche juste l\'intitulé si l\'unité est vide', () => {
      component.metrique.bloc_intitule = 'présence';
      component.metrique.unite = '';
      expect(component.blockLabel(0)).toBe('présence');
    });

    it('retombe sur « Bloc <lettre> » si l\'intitulé est vide', () => {
      component.metrique.bloc_intitule = '';
      component.metrique._letter = 'A';
      // FakeTranslateLoader renvoie {} → la clé est utilisée telle quelle par le pipe,
      // mais blockLabel utilise le dict interne translate() qui mappe blockLabel→« Bloc ».
      expect(component.blockLabel(0)).toBe('Bloc A');
    });

    it('affiche « intitulé (unité) » pour un bloc complémentaire', () => {
      component.addBlock();
      component.blocks[0].intitule = 'recouvrement';
      component.blocks[0].unite = '%';
      expect(component.blockLabel(1)).toBe('recouvrement (%)');
    });

    it('réordonnancement : intitulé/unité suivent le bloc déplacé en tête', () => {
      component.metrique.bloc_intitule = 'hauteur';
      component.metrique.unite = 'm';
      component.addBlock();
      component.blocks[0].intitule = 'recouvrement';
      component.blocks[0].unite = '%';
      // Déplace le bloc complémentaire (index 1) vers la position principale (0).
      component.onBlockDrop({ previousIndex: 1, currentIndex: 0 } as any);
      expect(component.metrique.bloc_intitule).toBe('recouvrement');
      expect(component.metrique.unite).toBe('%');
      expect(component.blocks[0].intitule).toBe('hauteur');
      expect(component.blocks[0].unite).toBe('m');
    });
  });

  describe('#359 niveaux actifs (Chiffre / Texte)', () => {
    it('tous les niveaux actifs par défaut', () => {
      expect([1, 2, 3, 4, 5].every(l => component.isLevelActive(l))).toBe(true);
    });

    it('toggleLevelActive désactive puis réactive un niveau', () => {
      component.toggleLevelActive(3);
      expect(component.isLevelActive(3)).toBe(false);
      expect(component.metrique._inactiveLevels).toContain(3);
      component.toggleLevelActive(3);
      expect(component.isLevelActive(3)).toBe(true);
      expect(component.metrique._inactiveLevels).not.toContain(3);
    });

    it('désactiver un niveau vide sa valeur et son label', () => {
      component.metrique.scores[2].val = 12;
      component.metrique.scores[2].label = 'Bon';
      component.toggleLevelActive(2);
      expect(component.metrique.scores[2].val).toBeNull();
      expect(component.metrique.scores[2].label).toBe('');
    });

    it('émet metriqueChange au toggle', () => {
      const spy = jest.fn();
      component.metriqueChange.subscribe(spy);
      component.toggleLevelActive(4);
      expect(spy).toHaveBeenCalled();
    });
  });

  describe('saisie à l\'écran : niveau décoché puis valeur reportée sur le suivant', () => {
    it('envoie une grille que le serveur accepte', async () => {
      const f = TestBed.createComponent(MetriqueFormComponent);
      const metrique = { ...blankMetriqueFormData(), nom_metrique: 'Recouvrement', type_metrique: 1 };
      f.componentInstance.metrique = metrique;
      f.componentInstance.typeMetriqueOptions = [{ id_nomenclature: 1, mnemonique: 'NUMERIQUE', label: 'Numérique' }];
      const rendre = async () => { f.detectChanges(); await f.whenStable(); f.detectChanges(); };
      const limites = () => Array.from(
        (f.nativeElement as HTMLElement).querySelectorAll<HTMLInputElement>('input.boundary-input'));
      const saisir = async (champ: HTMLInputElement, valeur: string) => {
        champ.value = valeur;
        champ.dispatchEvent(new Event('input'));
        await rendre();
      };
      await rendre();

      await saisir(limites()[0], '10'); // très mauvais / mauvais
      await saisir(limites()[1], '20'); // mauvais / moyen
      (f.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('.level-tag-2')!.click();
      await rendre();
      // « Mauvais » décoché : restent les limites 1|3, 3|4 et 4|5.
      expect(limites().length).toBe(3);
      expect(limites()[0].value).toBe('10');
      await saisir(limites()[1], '20'); // la valeur va finalement à « moyen »

      const envoi = buildMetriqueGridFields(metrique, 'NUMERIQUE');
      expect(envoi['inactive_levels']).toEqual([2]);
      expect(envoi['score_1_sup']).toBe(10);
      expect(envoi['score_2_inf']).toBeNull();
      expect(envoi['score_2_sup']).toBeNull();
      // Avant le correctif : score_3_inf = 20 = score_3_sup → 400 à l'enregistrement.
      expect(envoi['score_3_inf']).toBe(10);
      expect(envoi['score_3_sup']).toBe(20);
      expect(envoi['score_4_inf']).toBe(20);
    });
  });
});
