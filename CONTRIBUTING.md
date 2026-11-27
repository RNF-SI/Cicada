# Contribuer à CICADA

Les règles à suivre pour proposer une modification. Pour installer l'environnement, voir le [README](README.md#lancer-cicada-en-local) ; pour les commandes du quotidien, [docs/GUIDE_DEVELOPPEUR.md](docs/GUIDE_DEVELOPPEUR.md).

Une faille de sécurité ne se signale pas par une issue : voir [SECURITY.md](SECURITY.md).

## 1. Branches

- `develop` est la branche de travail : partez-en, et proposez votre pull request vers elle ;
- `main` porte la dernière version publiée. Elle ne reçoit `develop` qu'au moment d'une release ([Releases](documentation/docs/administration/releases.md)) ;
- une branche par sujet, de préférence par issue.

## 2. Commits

Format [Conventional Commits](https://www.conventionalcommits.org/), vérifié sur chaque pull request (`commitlint.config.js`) :

```
<type>(<scope>): <ce qui change, du point de vue de l'utilisateur> (#<issue>)
```

- **types** : `feat`, `fix`, `docs`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, `style`, `revert` ;
- **scope** : le domaine touché (`plans`, `auth`, `suivi`, `federation`…). Un scope hors de la liste de `commitlint.config.js` donne un avertissement, pas un refus ;
- **sujet** : une phrase qui dit l'effet, pas le moyen. Exemple : `fix(suivi): supprimer un élément qui porte du suivi est refusé (#829)` ;
- une fusion de branche s'écrit `merge: <sujet> dans develop`.

Les sujets de commit alimentent les [notes de version](documentation/docs/administration/releases.md) (§ 5) : écrivez-les pour qu'un administrateur d'instance les comprenne.

## 3. Avant d'ouvrir une pull request

```bash
docker compose exec web pytest tests/                               # backend
docker compose exec web python manage.py makemigrations --check --dry-run
cd frontend && npm test && npx tsc --noEmit && npm run build:prod   # frontend, types, budgets
```

Lancez aussi les E2E de la partie touchée (`npm run e2e -- tests/<dossier>`). Pour la documentation : `python3 scripts/check-doc-links.py` (liens et ancres des `.md` du dépôt) et `docker compose up docs` pour relire le site d'aide ; le workflow `Documentation` fait les deux contrôles sur toute pull request qui touche la doc. Détail des suites : [docs/guides/TESTING.md](docs/guides/TESTING.md).

## 4. Règles du code

Ces règles existent parce qu'une erreur ici ne se voit pas : elle fuit des données, en perd, ou casse une instance en production.

**Droits.** Ne réécrivez jamais un filtrage de droits dans une vue : la lecture passe par `scope_by_plan()`, l'écriture par `user_can_write_plan()` (`apps/plans/access.py`), le suivi par `suivi_scope_q()`. Voir [Rôles et droits](docs/fonctionnalites/23-droits.md).

**Règles métier centralisées.** Un calcul de budget, de temps ou de planification a déjà sa source (`services_export_finance.py`, `planification_annuelle.py`, `shared/utils/operation-budget.ts`…) : réutilisez-la. La fiche de la fonctionnalité dit où elle se trouve ([docs/FONCTIONNALITES.md](docs/FONCTIONNALITES.md)).

**Migrations.**
- Réversibles. Une migration sans retour possible est relue, puis inscrite dans `backend/tests/integrite/migrations_irreversibles.txt` ;
- une donnée à reprendre se reprend **par une migration de données** (`RunPython`). Une instance se met à jour par le bouton seul : jamais de commande ni de SQL à lancer à la main après une mise à jour ;
- une nouvelle suppression en cascade est relue et inscrite dans `cascades_relues.txt`.

**API.** Toute vue est décrite par un serializer ou un `@extend_schema` (une vue que drf-spectacular ne sait pas décrire disparaît du schéma). Après un changement d'endpoint, lancez `scripts/export-openapi.sh` et committez les JSON de `documentation/docs/api/`.

**Données sensibles.** Budget, temps, financeurs, mesures et personnes ne sortent jamais vers l'exploration d'un autre organisme ni vers le hub. Une clé nouvelle de ce type va dans `CLES_SENSIBLES` ; le test canari le vérifie.

**Interface.**
- Lisez [docs/guides/DESIGN_SYSTEM.md](docs/guides/DESIGN_SYSTEM.md) avant tout code frontend : couleurs par variables SCSS, combinaisons texte / fond accessibles, composants du kit UI ;
- tout texte visible passe par `frontend/src/assets/i18n/fr.json` ;
- un composant qui modifie des champs ordinaires (pas des signaux) déclare `ChangeDetectionStrategy.Eager` ;
- dans un template, `[required]="true"` et jamais l'attribut nu, qui casse le build de production.

## 5. Quelle documentation mettre à jour

Une information n'est écrite qu'à un endroit ; les autres pages y renvoient.

| Vous changez… | Mettez à jour |
|---|---|
| ce que voit ou fait un utilisateur (écran, bouton, règle) | la page du **Guide utilisateur** concernée (`documentation/docs/`), libellés exacts de `fr.json` |
| l'installation, la configuration ou l'exploitation d'un serveur | l'**Administration technique** (`documentation/docs/administration/`) |
| un endpoint | `scripts/export-openapi.sh`, et la page du domaine dans `documentation/docs/api/` si l'usage change |
| une règle métier, un modèle, un fichier central | la fiche de [docs/fonctionnalites/](docs/FONCTIONNALITES.md) |
| une règle que tout développeur doit connaître | ce fichier, ou `CLAUDE.md` pour une consigne aux agents |

Pour le site d'aide, gardez son ton : vouvoiement, libellés exacts entre « » et en gras, sections numérotées et renvois « § » cliquables. Écrivez court : une règle, puis sa conséquence. N'écrivez pas de nombre qui périme (tests, endpoints, lignes).

## 6. Pull request

Remplissez le modèle proposé : ce qui change, l'issue, comment l'avoir testé, la documentation mise à jour. Une pull request reste petite et porte sur un seul sujet.
