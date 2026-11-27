import { readdirSync, readFileSync, statSync } from 'fs';
import { join, relative } from 'path';

/**
 * #869 — Filet : toute clé de traduction écrite en dur dans un gabarit ou un
 * composant existe dans `fr.json`. Une clé absente s'affiche brute à l'écran,
 * sans que le build ni les autres tests le voient.
 *
 * Seules les clés littérales sont contrôlées (`'a.b.c' | translate`,
 * `instant('a.b.c')`…). Une clé construite (`'plans.status.' + statut`) n'est
 * pas vue : son préfixe se termine par un point et est ignoré.
 */
const RACINE = join(__dirname, '..', '..');           // src/app
const FR = JSON.parse(readFileSync(join(RACINE, '..', 'assets', 'i18n', 'fr.json'), 'utf8'));

/** Clés littérales tolérées absentes (à justifier ici, une par ligne). */
const EXCEPTIONS = new Set<string>([]);

const CLE = String.raw`([a-zA-Z][\w-]*(?:\.[\w-]+)+)`;
const MOTIFS = [
  new RegExp(String.raw`['"]${CLE}['"]\s*\|\s*translate`, 'g'),                       // gabarits
  new RegExp(String.raw`\.(?:instant|get|stream)\(\s*['"]${CLE}['"]\s*[,)]`, 'g'),    // TranslateService
];

function fichiers(dossier: string): string[] {
  return readdirSync(dossier).flatMap(nom => {
    const chemin = join(dossier, nom);
    if (statSync(chemin).isDirectory()) return fichiers(chemin);
    return /\.(html|ts)$/.test(nom) && !/\.spec\.ts$/.test(nom) ? [chemin] : [];
  });
}

function existe(cle: string): boolean {
  let noeud: unknown = FR;
  for (const partie of cle.split('.')) {
    if (noeud === null || typeof noeud !== 'object' || !(partie in (noeud as object))) return false;
    noeud = (noeud as Record<string, unknown>)[partie];
  }
  // Une clé peut porter une liste (exemples de recherche…).
  return typeof noeud === 'string' || Array.isArray(noeud);
}

describe('Clés de traduction (#869)', () => {
  it('chaque clé littérale utilisée dans src/app existe dans fr.json', () => {
    const absentes = new Map<string, string>();
    let vues = 0;
    for (const chemin of fichiers(RACINE)) {
      const texte = readFileSync(chemin, 'utf8');
      for (const motif of MOTIFS) {
        for (const trouve of texte.matchAll(motif)) {
          const cle = trouve[1];
          vues += 1;
          if (!existe(cle) && !EXCEPTIONS.has(cle) && !absentes.has(cle)) {
            absentes.set(cle, relative(RACINE, chemin));
          }
        }
      }
    }
    // Garde contre un motif devenu muet : l'application utilise des milliers de clés.
    expect(vues).toBeGreaterThan(1000);
    const liste = [...absentes].map(([cle, ou]) => `${cle}  (${ou})`).sort();
    expect(liste).toEqual([]);
  });
});
