import {
  buildNomenclatureGroups,
  precisionsTrouvees, getNomenclatureDepth, NomenclatureOption,
} from './nomenclature-autocomplete.utils';

const opt = (id: number, code: string, label: string, group: string): NomenclatureOption => ({
  id_nomenclature: id, mnemonique: code, cd_nomenclature: code, label, group_label: group,
});

const CS = 'CS — Connaissance et suivis du patrimoine naturel';
const IP = 'IP — Intervention sur le patrimoine naturel';
const OPTIONS = [
  opt(1, 'CS.1', 'Études des eaux', CS),
  opt(2, 'CS.1.1', 'Études hydrologiques', CS),
  opt(3, 'CS.2.1', 'Inventaires de la faune', CS),
  opt(4, 'IP.2.1', 'Restauration de milieux', IP),
];

const codes = (search: string) =>
  buildNomenclatureGroups(OPTIONS, search).flatMap(g => g.options.map(o => o.cd_nomenclature));

describe('buildNomenclatureGroups — recherche plein texte (#751)', () => {
  it('ignore les accents', () => {
    expect(codes('etudes')).toEqual(['CS.1', 'CS.1.1']);
  });

  it('exige chaque mot, dans le libellé ou le titre du groupe', () => {
    expect(codes('connaissance faune')).toEqual(['CS.2.1']);
    expect(codes('faune restauration')).toEqual([]);
  });

  it('trouve un code avec ou sans ses points', () => {
    expect(codes('cs11')).toEqual(['CS.1.1']);
    expect(codes('IP.2')).toEqual(['IP.2.1']);
  });

  it('un titre de groupe trouvé garde tout le groupe', () => {
    expect(codes('intervention')).toEqual(['IP.2.1']);
    expect(codes('connaissance')).toEqual(['CS.1', 'CS.1.1', 'CS.2.1']);
  });
});

describe('getNomenclatureDepth', () => {
  it('codes Eden : profondeur = nombre de points', () => {
    expect(getNomenclatureDepth(opt(1, 'IP1', '', ''))).toBe(0);
    expect(getNomenclatureDepth(opt(1, 'IP1.5.1', '', ''))).toBe(2);
  });

  it('codes Gestref : la catégorie est le groupe, « CS.1 » au 1er niveau', () => {
    expect(getNomenclatureDepth(opt(1, 'CS.1', '', ''))).toBe(0);
    expect(getNomenclatureDepth(opt(1, 'CS.1.1', '', ''))).toBe(1);
  });
});

// Gestref V1 — le quatrième niveau n'est pas fait de types : ses libellés sont
// les précisions de leur type de niveau 3, cherchées dans la définition.
describe('précisions d’un type (niveau 4 de Gestref)', () => {
  const FAUCHE: NomenclatureOption = {
    id_nomenclature: 1, mnemonique: 'IP.2.1', cd_nomenclature: 'IP.2.1',
    label: 'Interventions mécaniques sur la végétation',
    definition: 'Comprend : Fauche ; Faucardage ; Broyage ; Bûcheronnage',
    group_label: 'Interventions sur le patrimoine naturel',
  };
  const PASTORAL: NomenclatureOption = {
    id_nomenclature: 2, mnemonique: 'IP.2.2', cd_nomenclature: 'IP.2.2',
    label: 'Interventions pastorales', definition: 'Comprend : Gestion des troupeaux',
    group_label: 'Interventions sur le patrimoine naturel',
  };

  it('retrouve un type par une de ses précisions, quand la recherche y est étendue', () => {
    const trouves = buildNomenclatureGroups([FAUCHE, PASTORAL], 'fauche', { searchInDefinition: true });
    expect(trouves.flatMap(g => g.options)).toEqual([FAUCHE]);
    // Sans l'option, seuls le code, le libellé et le groupe sont cherchés.
    expect(buildNomenclatureGroups([FAUCHE, PASTORAL], 'fauche')).toEqual([]);
  });

  it('dit quelles précisions ont répondu', () => {
    expect(precisionsTrouvees(FAUCHE, 'fauc')).toEqual(['Fauche', 'Faucardage']);
    expect(precisionsTrouvees(FAUCHE, 'bucheronnage')).toEqual(['Bûcheronnage']);
  });

  it('ne dit rien quand le code ou le libellé suffisent', () => {
    expect(precisionsTrouvees(FAUCHE, 'mecaniques')).toEqual([]);
    expect(precisionsTrouvees(FAUCHE, 'ip21')).toEqual([]);
    expect(precisionsTrouvees(FAUCHE, '')).toEqual([]);
  });

  it('ignore une définition qui n’est pas une liste de précisions', () => {
    expect(precisionsTrouvees({ ...FAUCHE, definition: 'Fauche et broyage' }, 'fauche')).toEqual([]);
    expect(precisionsTrouvees({ ...FAUCHE, definition: undefined }, 'fauche')).toEqual([]);
  });

  it('n’en montre que quelques-unes', () => {
    const nombreuses = { ...FAUCHE, definition: 'Comprend : ' + ['a', 'b', 'c', 'd', 'e'].map(l => `suivi ${l}`).join(' ; ') };
    expect(precisionsTrouvees(nombreuses, 'suivi')).toHaveLength(3);
  });
});
