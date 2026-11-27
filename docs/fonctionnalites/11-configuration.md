# 11. Configuration de l'instance

Chaque instance règle elle-même son apparence et ses engagements, sans redéploiement : un super admin le fait depuis **Administration › Paramètres**.

> Usage pas à pas : [administration de l'instance › Paramètres](../../documentation/docs/admin-instance/parametres.md).

## Un singleton

`SiteConfiguration` (`backend/apps/core/models.py`) n'a qu'une ligne (id 1). On la lit avec `SiteConfiguration.get_instance()` ou par l'API.

| Endpoint | Méthode | Permission |
|----------|---------|------------|
| `/api/settings/` | GET | public (champs d'affichage) |
| `/api/settings/` | PATCH | super admin |
| `/api/settings/homepage-image/`, `/api/settings/structure-logo/` | POST / DELETE | super admin |

## Ce qui se règle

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

## Règles pour le code

- **Taille d'un document** : toujours contrôlée côté serveur par `SiteConfiguration.verifier_taille_document()`, dans les serializers des documents du plan et d'un enjeu ; la modale « Ajouter un document » ne fait que prévenir.
- **Matomo** (#670) : aucune variable d'environnement, réglage par instance. `MatomoService` (`core/services/matomo.service.ts`) trace **sans cookie** (`disableCookies`) et **n'appelle jamais `setUserId`** ; une page vue à chaque `NavigationEnd`. Les événements métier se déduisent des réponses HTTP réussies, dans `matomoInterceptor` (`matomoTrackingFor()`) : un nouvel événement s'y ajoute, aucun composant ne trace lui-même. Exploitation et CSP : [mesure d'audience](../../documentation/docs/administration/mesure-audience.md).
- **Champs additionnels** (#126) : toute règle passe par `apps/core/champs_additionnels.py` — `valider()` (contrôle serveur : type, obligatoire, liste), `presenter()`, `reprendre()` (nouvelle version), `publiques()` (API publique). `code` et `type_champ` ne changent plus après création ; un champ qui porte des valeurs se désactive, il ne se supprime pas (409 `porte_des_valeurs`). Leurs valeurs ne sortent jamais vers l'exploration ni le hub. Côté plan (création, plan validé) : voir [14. Plans](14-plans.md) ; stockage et API : [administration › Champs additionnels](../../documentation/docs/administration/champs-additionnels.md).

## Autres écrans de réglage

- **Connexion** (#769, #690) : *Administration › Paramètres › Connexion* — mode GeoNature / UsersHub (singleton `ConnexionGeoNature`) et fournisseurs OpenID Connect (`FournisseurIdentite`), lus par `apps/authentication/reglages.py`. Voir [24. Connexion et sessions](24-connexion.md).
- **Raccordement au hub** (#695) : URL et jetons du hub, saisis dans *Paramètres › Raccordement manuel*.

## Variables d'environnement

Le `.env` garde la main sur ce qui touche à l'infrastructure (base, hub, identité de l'instance). Quand une valeur y est renseignée, l'écran correspondant l'affiche verrouillée. Liste : `.env.example` et [administration › Installation](../../documentation/docs/administration/installation.md).

---

← [RGPD](09-rgpd.md) | [Index](../FONCTIONNALITES.md) | [Exploration des données](12-exploration.md) →
