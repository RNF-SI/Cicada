import { readdirSync, readFileSync, statSync } from 'fs';
import { join, relative } from 'path';
import * as ts from 'typescript';

/**
 * #860 — Garde : aucune écriture vers l'API sans gestion d'erreur.
 *
 * Une écriture (appel `create…`, `update…`, `delete…`, `save…`, `patch…`,
 * `remove…`, `add…`, `link…`, `unlink…`, `move…`, `reorder…`, `set…`,
 * `post(`, `put(`, `patch(`, `delete(`) suivie d'un `subscribe` sans
 * callback d'erreur ni `catchError` dans la chaîne échoue en silence :
 * l'utilisateur croit avoir enregistré. Le test parcourt le code de l'écran
 * (hors specs) avec l'analyseur de TypeScript.
 */
const RACINE = join(__dirname, '..', '..');
/** Méthodes qui interceptent elles-mêmes leurs erreurs (elles ne lèvent jamais). */
const NE_LEVENT_JAMAIS = /\b(enregistrerMetriques)\(|^interval\(/;
const ECRITURE = /\.(create|update|delete|save|patch|remove|add|link|unlink|move|reorder|set[A-Z]|post|put|duplicate|change|accept|approve|reject|mark|toggle|upload|import|archive|restore|validate|actualiser|enregistrer|supprimer|ajouter|modifier|retirer|lier|delier|deplacer|forcer|appliquer|annuler)\w*\s*\(/;

function fichiers(dossier: string): string[] {
  return readdirSync(dossier).flatMap((nom) => {
    const chemin = join(dossier, nom);
    if (statSync(chemin).isDirectory()) return fichiers(chemin);
    return nom.endsWith('.ts') && !nom.endsWith('.spec.ts') ? [chemin] : [];
  });
}

function aUneGestionDErreur(appel: ts.CallExpression): boolean {
  const [premier, second] = appel.arguments;
  if (second) return true;
  if (!premier) return false;
  if (ts.isObjectLiteralExpression(premier)) {
    return premier.properties.some((p) => p.name && p.name.getText() === 'error');
  }
  return false;
}

export function ecrituresSansErreur(): string[] {
  const trouvees: string[] = [];
  for (const chemin of fichiers(RACINE)) {
    const source = ts.createSourceFile(chemin, readFileSync(chemin, 'utf8'), ts.ScriptTarget.Latest, true);
    const visiter = (noeud: ts.Node): void => {
      if (ts.isCallExpression(noeud) && ts.isPropertyAccessExpression(noeud.expression)
          && noeud.expression.name.text === 'subscribe') {
        const chaine = noeud.expression.expression.getText(source);
        if (ECRITURE.test(chaine) && !/catchError|ouvrirSiErreur|avecMessageErreur/.test(chaine)
            && !NE_LEVENT_JAMAIS.test(chaine.replace(/^this\.\w+\s*=\s*/, ''))
            && !/\.(get|load|fetch|list|search|lire|charger)\w*\s*\(/.test(chaine.split('(')[0])
            && !aUneGestionDErreur(noeud)) {
          const { line } = source.getLineAndCharacterOfPosition(noeud.getStart(source));
          trouvees.push(`${relative(RACINE, chemin)}:${line + 1}`);
        }
      }
      ts.forEachChild(noeud, visiter);
    };
    visiter(source);
  }
  return trouvees;
}

describe('Écritures sans gestion d\'erreur (#860)', () => {
  it('aucune écriture ne s\'abonne sans traiter l\'erreur', () => {
    expect(ecrituresSansErreur()).toEqual([]);
  });
});
