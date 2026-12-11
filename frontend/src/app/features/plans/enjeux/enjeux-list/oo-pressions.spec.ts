import { facteursDeOO, regrouperPressions } from './oo-pressions';

describe('#932 — pressions d’un objectif opérationnel', () => {
  describe('regrouperPressions', () => {
    it('ne propose qu’une fois une pression liée à deux facteurs, dans un groupe qui les nomme', () => {
      const pietinement = { id_pression: 1, libelle: 'Piétinement' };
      const groupes = regrouperPressions([
        { label: 'Fréquentation', pressions: [pietinement, { id_pression: 2, libelle: 'Dérangement' }] },
        { label: 'Pâturage', pressions: [{ id_pression: 3, libelle: 'Surpâturage' }, pietinement] },
      ]);

      expect(groupes).toEqual([
        { label: 'Fréquentation / Pâturage', pressions: [pietinement] },
        { label: 'Fréquentation', pressions: [{ id_pression: 2, libelle: 'Dérangement' }] },
        { label: 'Pâturage', pressions: [{ id_pression: 3, libelle: 'Surpâturage' }] },
      ]);
      const ids = groupes.flatMap(g => g.pressions.map(p => p.id_pression));
      expect(ids.filter(id => id === 1)).toHaveLength(1);
    });

    it('garde les groupes tels quels quand aucune pression n’est partagée', () => {
      const entrees = [
        { label: 'A', pressions: [{ id_pression: 1, libelle: 'p1' }] },
        { label: 'B', pressions: [{ id_pression: 2, libelle: 'p2' }] },
      ];
      expect(regrouperPressions(entrees)).toEqual(entrees);
    });

    it('omet un facteur sans pression', () => {
      expect(regrouperPressions([{ label: 'A', pressions: [] }])).toEqual([]);
    });
  });

  describe('facteursDeOO', () => {
    it('cite tous les facteurs d’une pression liée, sans doublon', () => {
      expect(facteursDeOO({
        pressions: [
          { id_pression: 1, libelle: 'Piétinement', facteur_influence_libelle: 'Fréquentation',
            facteurs_influence_libelles: ['Fréquentation', 'Pâturage'] },
          { id_pression: 2, libelle: 'Dérangement', facteur_influence_libelle: 'Fréquentation',
            facteurs_influence_libelles: ['Fréquentation'] },
        ],
      })).toEqual(['Fréquentation', 'Pâturage']);
    });

    it('se replie sur le facteur d’origine si la liste manque', () => {
      expect(facteursDeOO({
        pressions: [{ id_pression: 1, libelle: 'p', facteur_influence_libelle: 'Fréquentation' }],
      })).toEqual(['Fréquentation']);
    });
  });
});
