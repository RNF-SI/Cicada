/**
 * #871 — Rapporteur : un test sauté fait échouer la suite s'il n'est pas
 * inscrit dans `e2e/sauts_relus.txt` ; un test passé seulement en relance
 * (« flaky ») est signalé, pas caché.
 *
 * Un saut « donnée absente » laissait la CI verte quand le jeu d'essai
 * changeait ; les relances (`retries`) masquaient les tests instables.
 */
import { readFileSync, writeFileSync } from 'fs';
import { join, relative } from 'path';
import type { FullConfig, FullResult, Reporter, Suite, TestCase } from '@playwright/test/reporter';

const RACINE = join(__dirname, '..');
const LISTE = join(RACINE, 'sauts_relus.txt');

/** « fichier › describe › titre », sans le projet. */
export function nomDuTest(test: TestCase): string {
  const fichier = relative(RACINE, test.location.file).split('\\').join('/');
  const titres = test.titlePath().slice(1).filter(Boolean);
  // titlePath = ['', projet, fichier, describe…, titre]
  return [fichier, ...titres.slice(2)].join(' › ');
}

/** Lignes non vides, hors commentaires ; `*` vaut n'importe quelle suite. */
export function sautsRelus(texte: string): RegExp[] {
  return texte.split('\n')
    .map(l => l.split('#')[0].trim())
    .filter(Boolean)
    .map(l => new RegExp('^' + l.replace(/[.+?^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '.*') + '$'));
}

export default class SautsEtRelances implements Reporter {
  private racine?: Suite;

  onBegin(_config: FullConfig, suite: Suite): void {
    this.racine = suite;
  }

  async onEnd(result: FullResult): Promise<{ status: FullResult['status'] } | undefined> {
    const tests = this.racine?.allTests() ?? [];
    const relus = sautsRelus(lire(LISTE));
    const sautes = tests.filter(t => t.outcome() === 'skipped').map(nomDuTest);
    const nonRelus = sautes.filter(nom => !relus.some(r => r.test(nom)));
    const relances = tests.filter(t => t.outcome() === 'flaky').map(nomDuTest);

    if (relances.length) {
      console.log(`\n⚠ ${relances.length} test(s) passé(s) seulement en relance :`);
      for (const nom of relances) {
        console.log(`  - ${nom}`);
        if (process.env['GITHUB_ACTIONS']) console.log(`::warning title=E2E passé en relance::${nom}`);
      }
    }
    writeFileSync(join(RACINE, '..', 'e2e-relances.txt'), relances.join('\n') + (relances.length ? '\n' : ''));

    // Suite déjà en échec : les tests d'un `describe.serial` interrompu sont
    // sautés par Playwright, ce n'est pas un saut à relire.
    if (result.status !== 'passed' || !nonRelus.length) return undefined;
    console.log(`\n✗ ${nonRelus.length} test(s) sauté(s) hors de e2e/sauts_relus.txt :`);
    for (const nom of nonRelus) console.log(`  - ${nom}`);
    console.log('Une donnée absente du jeu d\'essai doit faire échouer le test (helpers/jeu-d-essai.ts) ; '
      + 'un saut lié à l\'environnement s\'inscrit dans e2e/sauts_relus.txt, avec sa raison.');
    return { status: 'failed' };
  }

  printsToStdio(): boolean {
    return false;
  }
}

function lire(chemin: string): string {
  try {
    return readFileSync(chemin, 'utf-8');
  } catch {
    return '';
  }
}
