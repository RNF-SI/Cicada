import { readFileSync } from 'fs';
import { join } from 'path';

/**
 * #896 — Filet : les écrans d'un plan affichent les gestes selon les droits que
 * le serveur calcule pour CE plan (`peut_gerer`, `peut_exporter`,
 * `peut_voir_suivis`), jamais à partir du rôle seul. Un admin d'organisme qui
 * ne gère pas le plan voyait sinon des boutons que le serveur refusait.
 *
 * Règle d'architecture : docs/architecture/frontend.md (« Le front masque, le
 * serveur décide »).
 */
const ECRANS: Record<string, string> = {
  'paramètres du plan': 'plan-settings.component.ts',
  'menu latéral du plan': 'shared/plan-sidebar/plan-sidebar.component.ts',
  'postes': 'rh/plan-postes.component.ts',
  'arborescence': 'enjeux/enjeux-list/enjeux-list.component.ts',
  'page globale d\'une action': 'suivis/action-global/action-global.component.ts',
  'page globale d\'un indicateur': 'suivis/indicateur-global/indicateur-global.component.ts',
  'exports': 'exports/plan-exports.component.ts',
};

describe('Droits affichés sur les écrans d\'un plan (#896)', () => {
  for (const [ecran, fichier] of Object.entries(ECRANS)) {
    it(`${ecran} : le droit vient du serveur, pas du rôle`, () => {
      const source = readFileSync(join(__dirname, fichier), 'utf8');
      expect(source).not.toMatch(/isAdminOrganisme\(\)/);
      expect(source).toMatch(/peut_gerer|peut_exporter/);
    });
  }
});
