# 12. Exploration des données

## En bref

- L'exploration permet à tout utilisateur connecté de **chercher dans le contenu des plans validés** (enjeux, pressions, objectifs, indicateurs, actions), sur son instance ou, avec le hub, sur toutes les instances.
- Deux modes de résultat : une tuile par plan, ou une ligne par objet trouvé.
- Un résultat ouvre les **écrans réels** du plan en lecture seule, sans budget, RH, mesures ni personnes (#683).
- L'index est une table PostgreSQL dénormalisée (`ccd_search`), pas un moteur externe.
- Chaque résultat dit de quelle structure il vient, en local comme en fédéré (#692).

Détail de l'index : [RECHERCHE.md](../guides/RECHERCHE.md). Fédération : [21. Exploration fédérée](21-federation.md).

## Règles

### Deux modes de résultat

| Mode | Route | Ce qu'il renvoie |
|------|-------|------------------|
| **Plans** | `/exploration/plans` | Une tuile par plan, avec ses facettes (type d'aire, région, statut…) |
| **Contenus** | `/exploration/contenus` | Une ligne par objet trouvé (enjeu, action…), avec son plan |

Un clic ouvre les **écrans réels** du plan (page, arborescence sur l'objet trouvé, fiche action) en lecture seule, **sans données sensibles** : ni budget, ni RH, ni mesures, ni personnes (#683, `apps/plans/exploration.py`). Un plan d'une autre instance s'ouvre de même sous `/plans/<instance:slug>/…` (#693). La fiche publique (`/exploration/plans/:slug`, qui accepte aussi `instance:slug`) reste accessible par lien direct.

### L'index de recherche

- Table dénormalisée `ccd_search.t_recherche_contenu` : une ligne par objet d'un plan **validé, modifié ou archivé**, avec ses facettes et deux `tsvector` générés (titres seuls, ou texte élargi). PostgreSQL seulement, pas d'Elasticsearch.
- Construction : `apps/search/indexing.py` (`construire_documents()`), mise à jour par signaux, reconstruction par `manage.py rebuild_search_index`.
- Les codes de référentiel (`codes_referentiel` : types d'action, PressRef, TaxRef, HabRef) permettent de filtrer par type ou catégorie, **équivalences entre versions comprises** (#780).

### Filtres

Texte et portée (`?portee=description,parents,enfants`), type de contenu, type d'aire protégée, zone géographique (région, département), organismes, statut du plan, catégorie d'enjeu, type d'indicateur, catégories et types d'action, structure d'origine (`?instances=`). Espèces, habitats, protocoles et références PressRef ne sont pas des facettes : ils sont cherchés comme texte rattaché à l'objet ([RECHERCHE.md](../guides/RECHERCHE.md), section « rattachements »).

Les filtres sont écrits dans `apps/search/filters.py`, **en deux exemplaires** (CICADA et hub), gardés identiques par les tests de parité du banc de fédération. Même règle pour `equivalences.py` et `surlignage.py`.

### Provenance

Chaque résultat dit de quelle structure il vient (`instance_id`, `instance_libelle`), en local comme en fédéré (#692) : pastille `app-provenance-tag` sur chaque tuile et chaque ligne. Une URL d'exploration se partage d'une instance à l'autre.

### API

| Endpoint | Rôle |
|----------|------|
| `GET /api/exploration/plans/`, `…/contenus/` | Recherche |
| `GET /api/exploration/plans/{reference}/` | Fiche d'un plan (`instance:slug` ou slug) |
| `GET /api/exploration/distant/{reference}/{chemin}` | Écrans d'un plan distant (#693) |
| `GET /api/exploration/instances/` | Structures présentes dans l'index |

En mode `hub`, l'instance relaie ces appels vers le hub ; si le hub ne répond pas, **502** explicite, jamais de repli silencieux sur l'index local. Règles : [21. Exploration fédérée](21-federation.md#bascule-hub--local-703).

## Où dans le code

| Fichier | Rôle |
|---------|------|
| `backend/apps/search/indexing.py` | Construction des documents d'index (`construire_documents()`) |
| `backend/apps/search/filters.py`, `equivalences.py`, `surlignage.py` | Filtres, équivalences entre versions de référentiel, surlignage (en double dans `hub/apps/index/`) |
| `backend/apps/search/views.py`, `serializers.py`, `serializers_fiche.py` | Recherche, provenance (`identite_locale()`), fiche publique |
| `backend/apps/search/relay.py`, `distant.py`, `ecrans.py` | Relais vers le hub, écrans d'un plan distant |
| `backend/apps/plans/exploration.py` | Lecture d'exploration des écrans réels, élagage de `CLES_SENSIBLES` |
| `frontend/src/app/features/exploration/` | Pages Plans, Contenus, Fiche, filtres, bannière de portée |
| `frontend/src/app/core/models/exploration.model.ts` | Modèles, `referencePlan()`, `nomsStructures()` |
| `frontend/src/app/shared/directives/surligner.directive.ts` | Mot cherché surligné dans les écrans réels (`?q=`) |

## Tests

- `backend/tests/apps/search/` : `test_api_exploration.py`, `test_indexation.py`, `test_ascendance_portees.py`, `test_equivalences_referentiel.py`, `test_ecrans_distants.py`, `test_bascule_exploration.py`
- Cloisonnement des données sensibles : `TestFichePubliqueCloisonnement` (`test_api_exploration.py`), `backend/tests/apps/plans/test_lecture_exploration.py` (écrans réels), `backend/tests/integrite/test_canari.py`
- E2E : `frontend/e2e/tests/features/exploration-provenance.spec.ts`

## Page d'aide liée

Notice utilisateur, [Explorer les données des plans de gestion](../../documentation/docs/utilisateur/notice/exploration.md).

---

← [Configuration](11-configuration.md) | [Index](../FONCTIONNALITES.md) | [Données de test](13-seeders.md) →
