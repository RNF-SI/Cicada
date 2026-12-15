# Couches SIG (extension QGIS)

L'API SIG sert, **en lecture seule et avec les droits de l'utilisateur connecté**, les données géographiques des sites et des plans de gestion. Elle alimente l'extension QGIS « CICADA » ([dépôt `cicada-qgis`](https://github.com/RNF-SI/cicada-qgis)) et peut servir à tout client cartographique.

Un contrat à part plutôt que les réponses de l'arborescence : celles-ci sont faites pour les écrans de l'application (imbriquées, changeantes), un client SIG veut des entités à plat et un format stable. `GET /api/sig/` donne la **version du contrat** (`version`, aujourd'hui `1`) : elle change dès qu'un client existant pourrait mal lire la réponse.

## Endpoints

| Endpoint | Rôle |
|----------|------|
| `GET /api/sig/` | Version du contrat, nom de l'instance, couches qu'un plan peut porter |
| `GET /api/sig/sites/` | Sites visibles (FeatureCollection) : contour, à défaut point de référence |
| `GET /api/sig/plans/?site=<id_site>` | Plans visibles, sans géométrie (filtre facultatif par site) |
| `GET /api/sig/plans/{id_pg}/` | `plan` (résumé) et `couches` : liste de `{id, titre, entites}` |

Toutes les géométries sont en **EPSG:4326**. Une couche d'action peut mêler points, lignes et polygones (emprise libre) : au client de les répartir.

## Couches d'un plan

| `id` | Contenu | Qui la reçoit |
|---|---|---|
| `sites` | sites du plan | quiconque lit le plan |
| `perimetre` | emprise du plan (saisie, sinon calculée depuis les sites) | idem |
| `enjeux` | enjeux cartographiés, avec leur code (« Enjeu 1 », « FCR 2 ») | idem |
| `actions` | emprise prévue des actions : code (CS1, IP2…), libellé, type, priorité, période, enjeux | idem |
| `actions_annees` | emprise prévue par année de programmation | idem |
| `realisations` | emprise réalisée par année, niveau de réalisation | qui peut **lire les suivis** du plan |

## Droits

Les mêmes que dans l'application, sans exception :

- sites : ceux que l'utilisateur voit (`Role.accessible_site_ids()`) ;
- plans et contenu : le périmètre de lecture des plans (membre, référent, site ou organisme gestionnaire) ; un plan hors périmètre répond `404` ;
- `realisations` : le périmètre de lecture des suivis — jamais pour un rédacteur externe.

La lecture d'exploration (consultation d'un plan validé d'une autre structure) **n'ouvre pas** l'API SIG : elle sert à consulter un plan dans l'application, pas à en extraire les emprises.

## Connexion d'une application installée

Les modes « comptes CICADA » et « comptes GeoNature » se connectent comme le frontend (`POST /api/auth/login/`, `POST /api/auth/login-geonature/`). Pour un **fournisseur d'identité** (Keycloak…), une application installée ne peut pas lire le cookie du navigateur qui a fait la connexion ; elle suit le parcours des applications natives (RFC 8252) :

1. elle écoute sur `http://127.0.0.1:<port>/` et tire un vérificateur PKCE ;
2. elle ouvre dans le navigateur du poste `GET /api/auth/oidc/<code>/connexion/?application=<port>&defi=<S256(vérificateur)>` ;
3. le fournisseur revient sur CICADA comme d'habitude — **aucune adresse de retour supplémentaire à déclarer** chez lui — puis CICADA redirige vers `http://127.0.0.1:<port>/?ticket=…` (ou `?erreur=<raison>`) ;
4. l'application échange le ticket par `POST /api/auth/oidc/ticket/` avec `{ticket, verificateur}`.

Le ticket est à usage unique, valable une minute, et ne sert qu'avec le vérificateur : intercepté sur la boucle locale, il est inutilisable.

## Référence interactive

<swagger-ui src="openapi/sig.json"/>
