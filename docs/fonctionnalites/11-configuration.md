# 11. Configuration de l'instance

## En bref

- Chaque instance règle elle-même son apparence et ses engagements, sans redéploiement : un super admin le fait depuis **Administration › Paramètres**.
- Une seule ligne de configuration (`SiteConfiguration`), lisible sans connexion, modifiable par le super admin.
- Ce qui engage la structure (partage avec le hub, API publique, mesure d'audience) est **coupé par défaut**.
- Le `.env` garde la main sur l'infrastructure : une valeur qu'il renseigne s'affiche verrouillée à l'écran.

## Règles

### Un singleton

`SiteConfiguration` (`backend/apps/core/models.py`) n'a qu'une ligne (id 1). On la lit avec `SiteConfiguration.get_instance()` ou par l'API.

| Endpoint | Méthode | Permission |
|----------|---------|------------|
| `/api/settings/` | GET | public |
| `/api/settings/` | PATCH (JSON ou multipart : images comprises ; `reset_image` / `reset_logo` pour les retirer) | super admin |
| `/api/settings/homepage-image/`, `/api/settings/structure-logo/` | GET (sert l'image, mise en cache 24 h, #660) | public |

### Ce qui se règle

| Thème | Champs | Effet |
|-------|--------|-------|
| **Apparence** | `homepage_image` (+ position), `structure_logo`, `header_color`, `accueil_titre`, `accueil_sous_titre`, `export_color` | Accueil, bandeau, couleur des exports Excel |
| **Inscription** | `inscription_url_externe` | Renvoie l'inscription vers un formulaire externe |
| **CGU** (#746) | `cgu_texte` (Markdown), `cgu_version` | Chaque utilisateur accepte la version en vigueur ; changer le texte renouvelle la version — règles : [24. Connexion et sessions](24-connexion.md) |
| **Documents** (#745) | `taille_max_document_mo` (20 Mo par défaut) | Taille maximale d'un document du plan ou d'un enjeu |
| **Mesure d'audience** (#670) | `matomo_enabled`, `matomo_url`, `matomo_site_id` | Matomo sans cookie, désactivé par défaut |
| **API publique** (#645) | `api_publique_plans` | Ouvre `/api/public/plans/` (métadonnées des plans validés), coupée par défaut — voir [API publique des plans](../../documentation/docs/api/api-publique-plans.md) |
| **Fédération** (#636) | `federation_partage` | Consentement à publier vers le hub, faux par défaut — voir [21. Fédération](21-federation.md) |
| **Champs additionnels** (#126) | table `ChampAdditionnel` | Champs que l'instance ajoute au formulaire du plan (l'ancien interrupteur « Doc'Gestion FCEN » en est devenu un) — onglet dédié des paramètres |

`updated_at` et `updated_by` gardent la trace de la dernière modification.

### Règles de code

- **Taille d'un document** : toujours contrôlée côté serveur par `SiteConfiguration.verifier_taille_document()`, dans les serializers des documents du plan et d'un enjeu ; la modale « Ajouter un document » ne fait que prévenir.
- **Matomo** (#670) : aucune variable d'environnement, réglage par instance. `MatomoService` (`core/services/matomo.service.ts`) trace **sans cookie** (`disableCookies`) et **n'appelle jamais `setUserId`** ; une page vue à chaque `NavigationEnd`. Les événements métier se déduisent des réponses HTTP réussies, dans `matomoInterceptor` (`matomoTrackingFor()`) : un nouvel événement s'y ajoute, aucun composant ne trace lui-même. Exploitation et CSP : [mesure d'audience](../../documentation/docs/administration/mesure-audience.md).
- **Champs additionnels** (#126) : toute règle passe par `apps/core/champs_additionnels.py` — `valider()` (contrôle serveur : type, obligatoire, liste), `presenter()`, `reprendre()` (nouvelle version), `publiques()` (API publique). `code` et `type_champ` ne changent plus après création ; un champ qui porte des valeurs se désactive, il ne se supprime pas (409 `porte_des_valeurs`). Leurs valeurs ne sortent jamais vers l'exploration ni le hub. Côté plan (création, plan validé) : voir [14. Plans](14-plans.md) ; stockage et API : [administration › Champs additionnels](../../documentation/docs/administration/champs-additionnels.md).

### Autres écrans de réglage

- **Connexion** (#769, #690) : *Administration › Paramètres › Connexion* — mode GeoNature / UsersHub (singleton `ConnexionGeoNature`) et fournisseurs OpenID Connect (`FournisseurIdentite`), lus par `apps/authentication/reglages.py`. Voir [24. Connexion et sessions](24-connexion.md).
- **Raccordement au hub** (#695) : URL et jetons du hub, saisis dans *Paramètres › Raccordement manuel* — voir [21. Fédération](21-federation.md#raccordement-manuel-695).

### Variables d'environnement

Le `.env` garde la main sur ce qui touche à l'infrastructure (base, hub, identité de l'instance). Quand une valeur y est renseignée, l'écran correspondant l'affiche verrouillée. Liste et précédence fichier / écran : [Référence de la configuration](../../documentation/docs/administration/configuration.md#ce-qui-lemporte-le-fichier-ou-lecran) et `.env.example`.

## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/core/models.py` (`SiteConfiguration`) | Singleton, `get_instance()`, `verifier_taille_document()` |
| `backend/apps/core/views.py` (`SiteConfigurationView`, `SiteConfigurationImageView`) | Lecture, modification, images ; retrait du hub quand le partage est décoché (`consentement_modifie()`) |
| `backend/apps/core/serializers.py` | Lecture (`SiteConfigurationSerializer`) et écriture (`SiteConfigurationUpdateSerializer`, version des CGU) |
| `backend/apps/core/champs_additionnels.py`, `views_champs.py` | Champs additionnels |
| `frontend/src/app/core/services/matomo.service.ts`, `core/interceptors/matomo.interceptor.ts` | Mesure d'audience |
| `frontend/src/app/features/admin/admin-settings/` | Écran *Administration › Paramètres* |

## Tests

- `backend/tests/integration/test_api_settings.py`, `test_taille_max_document.py`, `test_champs_additionnels.py`, `test_cgu.py`, `test_inscription_externe.py`, `test_export_couleur_instance.py`
- Partage avec le hub : `backend/tests/apps/search/test_retrait_partage.py`, `test_partage_federation.py`
- Frontend : `matomo.service.spec.ts`, `matomo.interceptor.spec.ts`

## Page d'aide liée

Notice administrateur d'une instance, [Paramètres de l'instance](../../documentation/docs/admin-instance/parametres.md) et [Ajouter des champs au formulaire du plan](../../documentation/docs/admin-instance/champs-additionnels.md). Exploitation : [Référence de la configuration](../../documentation/docs/administration/configuration.md).

---

← [RGPD](09-rgpd.md) | [Index](../FONCTIONNALITES.md) | [Exploration des données](12-exploration.md) →
