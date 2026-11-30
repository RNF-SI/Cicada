import { readFileSync } from 'fs';
import { join } from 'path';

/**
 * #899 — Filet : les écrans repris par #899 n'affichent plus de texte écrit en
 * dur (tout passe par `fr.json`), et les textes RGPD ont leurs accents.
 *
 * Le relevé est volontairement simple : nœuds texte et attributs visibles
 * statiques des gabarits (fichier HTML ou `template:` en ligne), hors
 * interpolations `{{ … }}` et blocs de contrôle `@if`…
 */
const APP = join(__dirname, '..', '..');               // src/app
const FR = JSON.parse(readFileSync(join(APP, '..', 'assets', 'i18n', 'fr.json'), 'utf8'));

const ECRANS = [
  'shared/components/notification-bell/notification-bell.component.html',
  'shared/components/notification-bell/notifications-dialog.component.ts',
  'shared/components/modals/link-plan-site-modal/link-plan-site-modal.component.html',
  'shared/components/modals/link-site-organisme-modal/link-site-organisme-modal.component.html',
  'shared/components/modals/link-user-site-modal/link-user-site-modal.component.html',
  'features/admin/admin-layout.component.html',
  'features/admin/admin-dashboard.component.html',
  'features/admin/admin-validations/admin-validations.component.html',
  'features/admin/admin-validations/validation-detail-dialog.component.ts',
  'features/admin/admin-logs/admin-logs.component.html',
];

/** Textes tolérés : lettre de rôle d'une pastille (« P » pour principal). */
const TOLERES = new Set(['P']);

const ATTRIBUTS = ['title', 'placeholder', 'aria-label', 'matTooltip', 'alt', 'label', 'allLabel'];

function gabarits(chemin: string): string[] {
  const texte = readFileSync(join(APP, chemin), 'utf8');
  if (chemin.endsWith('.html')) return [texte];
  return [...texte.matchAll(/template:\s*`([\s\S]*?)`/g)].map(m => m[1]);
}

function textesEnDur(html: string): string[] {
  const propre = html
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/<style[\s\S]*?<\/style>/g, '');
  const trouves: string[] = [];
  for (const attr of ATTRIBUTS) {
    // Attribut statique (pas `[title]`), dont la valeur contient un mot.
    const motif = new RegExp(String.raw`(?<![\[\w-])${attr}="([^"{]*[A-Za-zÀ-ÿ]{2}[^"]*)"`, 'g');
    for (const m of propre.matchAll(motif)) trouves.push(`${attr}="${m[1]}"`);
  }
  for (const morceau of propre.replace(/<[^>]*>/g, '\u0000').split('\u0000')) {
    const texte = morceau
      .replace(/\{\{[\s\S]*?\}\}/g, ' ')
      .replace(/@let\b[^;]*;/g, ' ')
      .replace(/@(if|else|for|switch|case|default|empty)\b[^{]*\{|\}/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();
    if (/[A-Za-zÀ-ÿ]{2}/.test(texte) && !TOLERES.has(texte)) trouves.push(texte);
  }
  return trouves;
}

function valeurs(noeud: unknown, chemin: string): [string, string][] {
  if (typeof noeud === 'string') return [[chemin, noeud]];
  if (noeud && typeof noeud === 'object') {
    return Object.entries(noeud as Record<string, unknown>)
      .flatMap(([cle, v]) => valeurs(v, `${chemin}.${cle}`));
  }
  return [];
}

describe('Textes en dur et accents (#899)', () => {
  it.each(ECRANS)('%s : aucun texte visible écrit en dur', (chemin) => {
    const textes = gabarits(chemin).flatMap(textesEnDur);
    expect(textes).toEqual([]);
  });

  it('les textes RGPD (administration et profil) ont leurs accents', () => {
    const SANS_ACCENT = /\b(Desactiver|desactive|Delai|definitivement|donnees|irreversible|Conformement|ete|delais|reessayer|notifie|annulee|rejetee|enregistree|traitee|supprimees)\b/;
    const fautifs = [
      ...valeurs(FR.admin.rgpd, 'admin.rgpd'),
      ...valeurs(FR.profile.rgpd, 'profile.rgpd'),
    ].filter(([, v]) => SANS_ACCENT.test(v)).map(([c]) => c);
    expect(fautifs).toEqual([]);
  });

  it('le menu de l\'administration et les niveaux de journaux passent par fr.json', () => {
    const lire = (f: string) => readFileSync(join(APP, f), 'utf8');
    expect(lire('features/admin/admin-layout.component.ts')).not.toMatch(/label: '|'Referent'/);
    expect(lire('features/admin/admin-logs/admin-logs.component.ts')).not.toMatch(/label: '/);
    expect(lire('features/admin/admin-server-logs/admin-server-logs.component.ts')).not.toMatch(/label: 'ERROR'/);
  });
});
