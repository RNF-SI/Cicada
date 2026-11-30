# 15. Import en masse de sites

## En bref

- Un administrateur crée plusieurs sites d'un coup depuis un fichier **GeoJSON** ou **CSV**, à partir de la page « Mes sites » (bouton « Import en masse »).
- Quatre étapes : fichier → correspondance des colonnes → vérification → résultats. Le serveur valide, l'écran ne fait que présenter.
- Un super admin crée des sites **actifs** ; les autres gestionnaires créent des sites **inactifs**, chacun soumis à validation (`site_creation`).
- Chaque ligne peut désigner ses organismes et ses référents ; à défaut, l'importateur et son organisme (#647).
- Doublons INPN et de nom bloquants, noms similaires signalés sans bloquer.

## Règles

### Qui importe

Les trois actions (`bulk_import_validate`, `bulk_import_execute`, `bulk_import_status`) demandent `IsAdminOrganisme` : admin organisme, rédacteur principal, super admin.

| Importateur | Site créé | Rattachements |
|------|-------|-------|
| Super admin | actif | organismes et référents de la ligne ; à défaut, son organisme et lui-même comme référent |
| Admin organisme, rédacteur principal | **inactif** + une `ValidationRequest` `site_creation` par site, validateurs notifiés ; à l'approbation, le site s'active et l'importateur en devient référent, sauf choix contraire du validateur (`approve_site_creation()`) | admin organisme : son organisme seulement ; rédacteur principal : organismes de la ligne ; référents de la ligne ; à défaut, son organisme |

Sans accès global, l'importateur ne déclare gestionnaire que **son** organisme (`RelationResolver._can_link()`, comparaison sur `uuid_organisme`, cible de `Role.id_organisme`) : la création est validée par son organisme, qui n'engage pas une autre structure ; un autre organisme cité est signalé et passe par une demande `site_org_link`. Il ne rattache comme référents que des comptes de son organisme ; un compte désactivé ou ambigu n'est pas rattaché (`RelationResolver._can_assign()`). Le statut d'un job asynchrone n'est lisible que par celui qui l'a lancé, ou par un super admin.

### Fichier

- Extensions `.geojson`, `.json`, `.csv` ; **10 Mo** au plus.
- GeoJSON : une `FeatureCollection`, ou une `Feature` seule. Une géométrie nue est refusée avec un message explicite : elle ne porte aucune propriété de site (#439). Géométries `Polygon` ou `MultiPolygon` seulement, en WGS 84.
- CSV : séparateur virgule, UTF-8 avec ou sans BOM, **sans géométrie**.
- Fichiers exemples proposés dans la fenêtre : `frontend/src/assets/templates/import-sites-exemple.geojson` et `.csv`.

### Correspondance des colonnes

Le serveur propose une correspondance d'après le nom des colonnes (`FIELD_MAPPING_HINTS`, insensible à la casse) ; l'utilisateur la corrige puis relance la validation. Champs cibles (`TARGET_FIELDS`) : `nom_site`, `id_inpn`, `id_local`, `type_site_id`, `surf_off`, `marin`, `outre_mer`, `organisme`, `referent`.

- `organisme` : nom, identifiant ou UUID d'un organisme ; `referent` : e-mail ou identifiant d'un compte. Plusieurs valeurs par cellule, séparées par `;`, `|` ou un retour à la ligne (la virgule sépare déjà les colonnes du CSV). Le premier organisme devient le gestionnaire principal.
- Une valeur introuvable ou ambiguë produit un **avertissement**, pas une erreur, et le repli sur l'importateur s'applique.

### Validation

| Contrôle | Effet |
|------|-------|
| `nom_site` absent ou de moins de 3 caractères | erreur |
| `surf_off` non numérique ou négatif | erreur |
| `type_site_id` : identifiant, mnémonique (`RNN`, `PNR`…) ou libellé de nomenclature, sans tenir compte de la casse | erreur s'il est inconnu |
| `marin`, `outre_mer` : `true/false`, `1/0`, `oui/non`, `yes/no`, `o/y` | — |
| Géométrie hors `Polygon` / `MultiPolygon` ou illisible | erreur |
| Code INPN déjà en base, ou en double dans le fichier | erreur |
| Nom identique (casse ignorée) à un site actif, ou en double dans le fichier | erreur |
| Nom similaire en base ou dans le fichier | avertissement ; la ligne reste sélectionnée |

**Noms similaires** : deux noms sont proches s'ils partagent au moins **deux mots significatifs** (4 caractères ou plus, hors termes génériques comme « réserve », « naturelle », « parc » : `_SITE_NAME_COMMON_WORDS`). En base, une recherche par sous-chaîne (`icontains`) complète la règle. Les sites similaires trouvés en base sont rendus dans `similar_names`.

### Import

- Les lignes en erreur ne sont pas sélectionnables ; par défaut, toutes les lignes sans erreur ni doublon sont sélectionnées.
- **Une transaction par site** : l'échec d'une ligne n'empêche pas les autres ; le résultat donne le statut de chacune (`created`, `validation_pending`, `failed`).
- Organismes et référents sont **résolus de nouveau** à l'import, jamais repris de la réponse de validation, qui transite par le navigateur.
- La géométrie passe par `normalize_to_multipolygon()` (réparation, contrôle WGS 84).
- Au-delà de **50 sites** sélectionnés, l'import part en tâche Celery (`bulk_import_sites_task`) et l'API rend un `job_id` (202) ; l'écran interroge `bulk_import_status` toutes les 2 secondes jusqu'à `completed` ou `failed`. L'avancement est tenu dans `BulkImportJob`.
- **Robustesse (#842)** :
  - au plus `BulkSiteImportService.LIGNES_MAX` (2 000) lignes par fichier, refus explicite au-delà ; doublons de noms cherchés par une requête `IN` et des lots de 200 noms ;
  - les valeurs mappées se lisent par `_texte()` : un nombre JSON (`"id_inpn": 12345`) ne fait plus d'erreur 500 ;
  - la tâche prend le job par une écriture conditionnelle (`pending` → `processing`) : rejouée, elle ne refait rien ; pas de relance globale (elle recréait les sites déjà créés) ; avancement écrit tous les 25 sites ;
  - `.delay()` en échec (Redis indisponible) → job en échec, réponse 503 ;
  - `users.balayer_imports_bloques` (chaque heure, à h 40) passe en échec un job en attente ou en cours depuis plus de 2 h, avec ce qui a été fait.

## Où dans le code

| Fichier | Rôle |
|---------|------|
| `backend/apps/users/services_bulk_import.py` | Lecture des fichiers, correspondance, validation (`validate_batch()`), import (`import_sites()`), `RelationResolver` |
| `backend/apps/users/viewsets_org_sites.py` | Actions `bulk_import_validate`, `bulk_import_execute`, `bulk_import_status` du ViewSet des sites |
| `backend/apps/users/tasks.py` | `bulk_import_sites_task`, `balayer_imports_bloques` |
| `backend/apps/users/models.py` | `BulkImportJob` |
| `frontend/src/app/shared/components/modals/bulk-site-import-modal/` | Fenêtre en quatre étapes, ouverte depuis `features/sites/sites-list.component.ts` |
| `frontend/src/app/core/services/admin.service.ts`, `core/models/admin.model.ts` | Appels (`bulkImportValidate`, `bulkImportExecute`, `bulkImportStatus`) et interfaces `BulkImport*` |

## Tests

- `backend/tests/integration/test_bulk_import.py` (validation, import, statut, rattachements par ligne #647), fichiers `backend/tests/fixtures/bulk_import_sample.*`
- `backend/tests/integrite/test_import_sites_organismes.py` (un admin organisme ne rattache que son organisme)
- `bulk-site-import-modal.component.spec.ts`
- E2E : `frontend/e2e/tests/features/bulk-import.spec.ts`

## Page d'aide liée

Notice administrateur d'organisme, [Importer des sites en masse](../../documentation/docs/admin-organisme/import-masse.md).

---

← [Plans de gestion](14-plans.md) | [Index](../FONCTIONNALITES.md) | [Arborescence d'un plan](16-arborescence.md) →
