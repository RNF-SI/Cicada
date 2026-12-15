import { Enjeu, FacteurInfluence, Pression } from '../../../../core/models/enjeu.model';
import {
  apercuActuel, apercuModification, apercuRepartition, apercuSuppressionFacteur,
  apercuSuppressionPression, endroitsDeLaPression, enjeuIdsDeLaPression, enjeuIdsDuFacteur,
  lignesDeLaPression, lignesDuFacteur, nbFacteursDeLaPression, pressionsDuFacteur,
} from './facteur-groupe';

function pression(id: number): Pression {
  return { id_pression: id, libelle: `P${id}` } as Pression;
}

function facteur(id: number, groupe: string, libelle: string, pressions: number[]): FacteurInfluence {
  return {
    id_facteur_influence: id, groupe, libelle, pressions: pressions.map(pression),
  } as FacteurInfluence;
}

function enjeu(id: number, libelle: string, facteurs: FacteurInfluence[]): Enjeu {
  return { id_enjeu: id, libelle, facteurs_influence: facteurs } as Enjeu;
}

/**
 * « Pastoralisme » sous A et B (P1, P2 : la même ligne) et sous C (P2, P3 : une
 * autre ligne du même groupe). « Tourisme », autre facteur, porte aussi P1 sous C.
 */
function arbre(): Enjeu[] {
  const ligneAB = facteur(10, 'g1', 'Pastoralisme', [1, 2]);
  return [
    enjeu(1, 'A', [ligneAB]),
    enjeu(2, 'B', [ligneAB]),
    enjeu(3, 'C', [facteur(11, 'g1', 'Pastoralisme', [2, 3]), facteur(20, 'g2', 'Tourisme', [1])]),
    enjeu(4, 'D', []),
  ];
}

describe('facteur-groupe (#953)', () => {
  const enjeux = arbre();
  const pastoralisme = enjeux[0].facteurs_influence![0];

  it('retrouve le facteur sous chacun de ses enjeux, lignes du même groupe comprises', () => {
    const lignes = lignesDuFacteur(enjeux, pastoralisme);
    expect(lignes.map((l) => l.enjeu.libelle)).toEqual(['A', 'B', 'C']);
    expect(lignes.map((l) => l.facteur.id_facteur_influence)).toEqual([10, 10, 11]);
    expect(enjeuIdsDuFacteur(enjeux, pastoralisme)).toEqual([1, 2, 3]);
  });

  it('un facteur sans groupe (ancienne réponse) se retrouve par son identifiant', () => {
    const seul = { id_facteur_influence: 5, libelle: 'F', enjeu_ids: [1, 9] } as FacteurInfluence;
    expect(enjeuIdsDuFacteur([enjeu(1, 'A', [seul])], seul)).toEqual([1, 9]);
  });

  it('dit sous quels enjeux du facteur une pression apparaît', () => {
    expect(enjeuIdsDeLaPression(enjeux, pastoralisme, 1)).toEqual([1, 2]);
    expect(enjeuIdsDeLaPression(enjeux, pastoralisme, 2)).toEqual([1, 2, 3]);
    expect(enjeuIdsDeLaPression(enjeux, pastoralisme, 3)).toEqual([3]);
  });

  it('compte les endroits et les facteurs distincts d’une pression', () => {
    // P1 : Pastoralisme sous A et B, Tourisme sous C.
    expect(endroitsDeLaPression(enjeux, 1)).toBe(3);
    expect(nbFacteursDeLaPression(enjeux, 1)).toBe(2);
    // P2 : sous les deux lignes de Pastoralisme, un seul facteur.
    expect(endroitsDeLaPression(enjeux, 2)).toBe(3);
    expect(nbFacteursDeLaPression(enjeux, 2)).toBe(1);
  });

  it('liste les pressions du facteur sans doublon', () => {
    expect(pressionsDuFacteur(lignesDuFacteur(enjeux, pastoralisme)).map((p) => p.libelle))
      .toEqual(['P1', 'P2', 'P3']);
  });

  it('montre l’arborescence actuelle', () => {
    expect(apercuActuel(lignesDuFacteur(enjeux, pastoralisme))).toEqual([
      { enjeu: 'A', facteur: 'Pastoralisme', pressions: [{ libelle: 'P1' }, { libelle: 'P2' }] },
      { enjeu: 'B', facteur: 'Pastoralisme', pressions: [{ libelle: 'P1' }, { libelle: 'P2' }] },
      { enjeu: 'C', facteur: 'Pastoralisme', pressions: [{ libelle: 'P2' }, { libelle: 'P3' }] },
    ]);
  });

  it('marque la pression retirée et ajoutée dans l’arborescence proposée', () => {
    const apercu = apercuRepartition(lignesDuFacteur(enjeux, pastoralisme), pression(1), [1, 3]);
    expect(apercu.map((a) => a.pressions)).toEqual([
      [{ libelle: 'P1' }, { libelle: 'P2' }],
      [{ libelle: 'P1', etat: 'retiree' }, { libelle: 'P2' }],
      [{ libelle: 'P2' }, { libelle: 'P3' }, { libelle: 'P1', etat: 'ajoutee' }],
    ]);
  });

  it('propose le même facteur modifié partout, ou dupliqué sous le seul enjeu affiché', () => {
    const { meme, duplique } = apercuModification(lignesDuFacteur(enjeux, pastoralisme), 2, 'Pâturage');
    expect(meme.map((a) => [a.facteur, a.modifie])).toEqual([
      ['Pâturage', true], ['Pâturage', true], ['Pâturage', true]]);
    expect(duplique.map((a) => [a.facteur, !!a.duplique])).toEqual([
      ['Pastoralisme', false], ['Pâturage', true], ['Pastoralisme', false]]);
  });

  describe('rappel de l’arborescence à la suppression', () => {
    it('une pression : retirée de l’endroit affiché seulement, ou partout, autres facteurs compris', () => {
      const lignes = lignesDeLaPression(enjeux, 1);
      // Pastoralisme sous A, B, C et Tourisme sous C.
      expect(lignes.map((l) => `${l.enjeu.libelle}/${l.facteur.libelle}`))
        .toEqual(['A/Pastoralisme', 'B/Pastoralisme', 'C/Pastoralisme', 'C/Tourisme']);

      const apercus = apercuSuppressionPression(lignes, 1, 1, pastoralisme);
      const etats = (apercu: typeof apercus.unlink) =>
        apercu.map((a) => a.pressions.filter((p) => p.etat === 'retiree').map((p) => p.libelle));
      expect(etats(apercus.actuel)).toEqual([[], [], [], []]);
      expect(etats(apercus.unlink)).toEqual([['P1'], [], [], []]);
      expect(etats(apercus.delete)).toEqual([['P1'], ['P1'], [], ['P1']]);
    });

    it('un facteur : retiré de l’enjeu affiché seulement, ou de tous ses enjeux', () => {
      const apercus = apercuSuppressionFacteur(lignesDuFacteur(enjeux, pastoralisme), 3);
      expect(apercus.unlink.map((a) => !!a.retire)).toEqual([false, false, true]);
      expect(apercus.unlink[2].pressions).toEqual([
        { libelle: 'P2', etat: 'retiree' }, { libelle: 'P3', etat: 'retiree' },
      ]);
      expect(apercus.unlink[0].pressions).toEqual([{ libelle: 'P1' }, { libelle: 'P2' }]);
      expect(apercus.delete.every((a) => a.retire)).toBe(true);
    });
  });
});
