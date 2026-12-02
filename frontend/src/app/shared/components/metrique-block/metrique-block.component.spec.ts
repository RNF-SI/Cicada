import { MetriqueBlockComponent, ScoreBlockData } from './metrique-block.component';
import { computeMetriqueScore, formatScoreRange } from '../../../features/plans/suivis/metrique-seuils.util';

/**
 * Bloc de scoring par défaut (grille vierge). On ne définit volontairement PAS
 * `score_5_sup_inclusive` (absent de l'interface) : c'est précisément le champ
 * sans défaut qui causait l'incohérence #450 en sens décroissant.
 */
function makeBlock(overrides: Partial<ScoreBlockData> = {}): ScoreBlockData {
  return {
    sens_variation: 'DECROISSANT',
    score_1_inf: null, score_1_sup: null,
    score_2_inf: null, score_2_sup: null,
    score_3_inf: null, score_3_sup: null,
    score_4_inf: null, score_4_sup: null,
    score_5_inf: null, score_5_sup: null,
    score_1_sup_inclusive: true,
    score_2_sup_inclusive: true,
    score_3_sup_inclusive: true,
    score_4_sup_inclusive: true,
    has_borne_score1: false,
    has_borne_score5: false,
    inactive_levels: [],
    ...overrides,
  } as ScoreBlockData;
}

function makeComponent(block: ScoreBlockData): MetriqueBlockComponent {
  const c = new MetriqueBlockComponent();
  c.block = block;
  return c;
}

describe('MetriqueBlockComponent', () => {
  describe('#450 — cohérence toggle / intervalle (frontière très bon / bon en décroissant)', () => {
    it('toggle « inclu dans » par défaut sur la gauche (très bon), cohérent avec « x ≤ »', () => {
      // Décroissant : ordre d'affichage [5,4,3,2,1] → frontière TB(5)/Bon(4) = colonne i=0.
      // score_5_sup_inclusive est undefined (jamais défini par défaut).
      const c = makeComponent(makeBlock({ score_5_sup: 33 }));

      // Avant #450 : isBoundaryInLeftAt(0) renvoyait undefined (→ Bon actif),
      // alors que l'intervalle affichait « x ≤ 33 » (très bon inclusif).
      expect(c.isBoundaryInLeftAt(0)).toBe(true); // très bon (gauche) actif
      expect(c.getIntervalText(5)).toBe('x ≤ 33'); // très bon inclut 33
      expect(c.getIntervalText(4)).toBe('x > 33'); // bon exclut 33
    });

    it('bascule sur « bon » → intervalles cohérents (TB exclut, Bon inclut)', () => {
      const c = makeComponent(makeBlock({ score_5_sup: 33 }));
      c.toggleBoundaryInclusionAt(0); // score_5_sup_inclusive → false

      expect(c.isBoundaryInLeftAt(0)).toBe(false); // bon (droite) actif
      expect(c.getIntervalText(5)).toBe('x < 33'); // très bon exclut 33
      expect(c.getIntervalText(4)).toBe('x ≥ 33'); // bon inclut 33
    });
  });

  describe('#451 — changement de sens : grille de bornes réinitialisée', () => {
    it('réinitialise valeurs et inclusivités au passage croissant → décroissant', () => {
      const block = makeBlock({
        sens_variation: 'CROISSANT',
        score_1_sup: 10, score_2_inf: 10, score_2_sup: 20, score_3_inf: 20,
        score_1_sup_inclusive: false, score_2_sup_inclusive: false,
      });
      const c = makeComponent(block);

      c.onSensVariationChange('DECROISSANT');

      expect(block.sens_variation).toBe('DECROISSANT');
      // Toutes les bornes effacées
      for (let lvl = 1 as 1 | 2 | 3 | 4 | 5; lvl <= 5; lvl++) {
        expect((block as any)[`score_${lvl}_inf`]).toBeNull();
        expect((block as any)[`score_${lvl}_sup`]).toBeNull();
      }
      // Inclusivités remises à true
      for (let lvl = 1; lvl <= 5; lvl++) {
        expect((block as any)[`score_${lvl}_sup_inclusive`]).toBe(true);
      }
    });

    it('ne fait rien si le sens est identique', () => {
      const block = makeBlock({ sens_variation: 'CROISSANT', score_1_sup: 10 });
      const c = makeComponent(block);
      c.onSensVariationChange('CROISSANT');
      expect(block.score_1_sup).toBe(10); // inchangé
    });
  });

  describe('niveau « non utilisé » : les bornes suivent les valeurs-limites affichées', () => {
    /** Les règles du serveur (`erreurs_grille`) : sup > inf, continuité entre voisins actifs. */
    function grilleAcceptee(block: ScoreBlockData): boolean {
      const b = block as any;
      const actifs = [1, 2, 3, 4, 5].filter(n => !block.inactive_levels?.includes(n));
      return actifs.every(n => {
        const inf = b[`score_${n}_inf`], sup = b[`score_${n}_sup`];
        return inf == null || sup == null || inf < sup;
      });
    }

    it('une valeur reportée du niveau décoché sur le suivant reste enregistrable', () => {
      const block = makeBlock({ sens_variation: 'CROISSANT' });
      const c = makeComponent(block);

      c.setBoundaryValueAt(0, 10); // limite très mauvais / mauvais
      c.setBoundaryValueAt(1, 20); // limite mauvais / moyen
      c.toggleLevelActive(2);      // « mauvais » décoché
      c.setBoundaryValueAt(2, 20); // la même valeur, cette fois sur « moyen »

      // « Moyen » commence à la limite affichée à sa gauche (10), pas à
      // l'ancienne limite mauvais / moyen que l'écran ne montre plus.
      expect(block.score_3_inf).toBe(10);
      expect(block.score_3_sup).toBe(20);
      expect(c.getIntervalText(3)).toBe('10 < x ≤ 20');
      expect(grilleAcceptee(block)).toBe(true);
    });

    it('sans limite à gauche, la limite du niveau décoché est conservée', () => {
      const block = makeBlock({ sens_variation: 'CROISSANT' });
      const c = makeComponent(block);

      c.setBoundaryValueAt(1, 20); // seule la limite mauvais / moyen est saisie
      c.toggleLevelActive(2);

      expect(c.getBoundaryValueAt(0)).toBe(20); // devenue la limite très mauvais / moyen
      expect(block.score_1_sup).toBe(20);
      expect(block.score_3_inf).toBe(20);
      expect(block.score_2_inf).toBeNull();
      expect(block.score_2_sup).toBeNull();
    });

    it('un niveau recoché repart d\'une limite vide, sans borne fantôme chez son voisin', () => {
      const block = makeBlock({
        sens_variation: 'CROISSANT',
        score_1_sup: 10, score_3_inf: 10, score_3_sup: 30, score_4_inf: 30,
        inactive_levels: [2],
      });
      const c = makeComponent(block);

      c.toggleLevelActive(2);

      expect(block.score_2_inf).toBe(10);    // limite très mauvais / mauvais, affichée
      expect(block.score_2_sup).toBeNull();  // limite mauvais / moyen, à saisir
      expect(block.score_3_inf).toBeNull();  // ne garde pas l'ancienne limite
    });

    it('le premier et le dernier niveau actifs restent ouverts', () => {
      const block = makeBlock({
        sens_variation: 'CROISSANT',
        score_1_sup: 10, score_2_inf: 10, score_2_sup: 20, score_3_inf: 20,
        score_3_sup: 30, score_4_inf: 30, score_4_sup: 40, score_5_inf: 40,
      });
      const c = makeComponent(block);

      c.toggleLevelActive(1);
      c.toggleLevelActive(5);

      expect(block.score_2_inf).toBeNull(); // plus de limite à gauche de « mauvais »
      expect(block.score_4_sup).toBeNull(); // plus de limite à droite de « bon »
      expect(c.getIntervalText(2)).toBe('x ≤ 20');
      expect(c.getIntervalText(4)).toBe('x > 30');
    });

    it('en sens décroissant, la limite saute aussi le niveau décoché', () => {
      const block = makeBlock({ sens_variation: 'DECROISSANT' });
      const c = makeComponent(block);

      c.setBoundaryValueAt(0, 10); // très bon / bon
      c.setBoundaryValueAt(1, 20); // bon / moyen
      c.toggleLevelActive(4);      // « bon » décoché
      c.setBoundaryValueAt(2, 20); // moyen / mauvais

      expect(block.score_3_inf).toBe(10);
      expect(block.score_3_sup).toBe(20);
      expect(grilleAcceptee(block)).toBe(true);
    });

    it('« inclus dans » d\'une limite qui saute un niveau vaut aussi pour le calcul du score', () => {
      const block = makeBlock({
        sens_variation: 'CROISSANT',
        score_1_sup: 10, score_3_inf: 10, score_3_sup: 30,
        inactive_levels: [2],
      });
      const c = makeComponent(block);

      c.toggleBoundaryInclusionAt(0); // 10 appartient à « moyen »

      expect(c.getIntervalText(3)).toBe('10 ≤ x ≤ 30');
      // Le score et le tableau lisent le drapeau du voisin ACTIF (#917, #918).
      const grille = { ...block, type_metrique_mnemonique: 'NUMERIQUE' };
      expect(computeMetriqueScore(grille, 10)).toBe(3);
      expect(formatScoreRange(grille, 3).replace(/\u00A0/g, ' ')).toBe('[10 ; 30]');
      expect(formatScoreRange(grille, 1).replace(/\u00A0/g, ' ')).toBe('< 10');
    });
  });
});
