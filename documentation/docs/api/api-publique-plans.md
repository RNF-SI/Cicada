# API publique des métadonnées des plans

L'API publique expose, **sans authentification et en lecture seule**, les métadonnées des plans de gestion d'une instance. Elle est destinée à une application tierce de gestion documentaire (par exemple DOCenCEN côté CEN), qui y rattache ses documents aux plans rédigés dans CICADA.

## Activation

Elle est **fermée par défaut**. Un super administrateur l'ouvre depuis les paramètres de l'instance (case « Ouvrir l'API publique des métadonnées des plans », champ `api_publique_plans` de `PATCH /api/settings/` — voir [Paramètres de l'instance](../admin-instance/parametres.md)). Tant qu'elle est fermée, les endpoints répondent `404`.

## Ce qui est exposé — et ce qui ne l'est jamais

| Exposé | Jamais exposé |
|--------|---------------|
| Nom du plan, période (années de début et de fin), rang, version, statut | Contenu du plan (enjeux, objectifs, indicateurs, actions) |
| Sites couverts (nom, type, code INPN) et organisme gestionnaire principal | Budget, financements, ressources humaines |
| Rédacteurs, relecteurs, dates de validation administrative | Suivi, mesures, réalisations |
| Identifiant stable `uuid_plan` et référence `cicada:<instance>:<uuid>` | Plans en **brouillon** |
| [Champs additionnels](../administration/champs-additionnels.md) que l'instance a choisi de servir (`champs_additionnels`, par nom technique ; le code du choix pour une liste) | Champs additionnels non servis ou désactivés |

## Endpoints

| Endpoint | Rôle |
|----------|------|
| `GET /api/public/plans/` | Liste paginée des plans validés, modifiés et terminés |
| `GET /api/public/plans/{uuid}/` | Métadonnées d'un plan |

Toute écriture répond `405`. Aucune authentification n'est attendue ni lue.

| Paramètre | Valeur | Effet |
|---|---|---|
| `modifie_depuis` | `2026-08-24` ou `2026-08-24T09:00:00Z` | plans modifiés depuis cet instant |
| `statut` | `valide`, `modifie`, `archive` | restreint au statut ; `draft` est refusé (`400`) |
| `id_inpn` | code INPN d'un site | plans rattachés à ce site |
| `rang` | entier | restreint au rang |
| `page`, `page_size` | `page_size` ≤ 200, 50 par défaut | pagination |

Les résultats sont triés par **date de modification croissante** : un plan modifié pendant un parcours passe en fin de liste et sera vu deux fois, jamais manqué.

!!! note "Documents des plans explorables"
    `GET /api/public/documents/{uuid}/` sert les documents des plans partagés avec l'exploration (#747). Il ne dépend pas de l'interrupteur de cette API mais du partage avec l'exploration nationale — voir [Exploration](exploration.md#documents-des-plans).

## Identifier un plan de façon stable

Chaque plan porte un identifiant **`uuid_plan`**, stable dans le temps et entre instances, et une référence lisible `cicada:<instance>:<uuid>`. Ni l'identifiant numérique interne (`id_pg`) ni le *slug* ne conviennent : le premier est une séquence locale à l'instance, le second suit le nom du plan et change avec lui.

!!! warning "Rapprocher les plans sur `uuid_plan`, pas sur la référence entière"
    La partie `<instance>` est l'identifiant de l'instance. Une instance qui n'en a pas encore se dit `local` (`cicada:local:<uuid>`) ; le jour où elle pose son identité — pour rejoindre l'exploration nationale, par exemple — ses références deviennent `cicada:<identifiant>:<uuid>`. Le `uuid_plan`, lui, ne change jamais : c'est lui qu'il faut garder comme clé.

## Récupérer les plans au fil de l'eau

1. Premier passage : parcourir `/api/public/plans/` page par page et enregistrer chaque plan sous son `uuid`.
2. Passages suivants : garder la `date_modification` la plus récente reçue, et appeler `?modifie_depuis=<cette date>`.
3. Traiter chaque plan en **mise à jour ou création** par `uuid` : un plan peut revenir deux fois, il ne doit jamais être dupliqué.

Un plan qui disparaît de l'API a été supprimé, repassé en brouillon, ou l'API a été refermée. Vus de l'extérieur, ces trois cas se ressemblent : n'en déduisez pas une suppression.

## Champs à connaître

- **`url`** : adresse du plan dans l'instance. Elle vaut `null` si l'instance n'a pas déclaré son adresse publique (`CICADA_PUBLIC_URL`) : une adresse devinée derrière un proxy serait souvent un lien mort ;
- **`sites[].id_inpn`** : seul identifiant national d'un site, donc la seule clé de rapprochement avec un autre outil. Il peut être vide, tous les sites n'en ont pas ;
- **organismes** : ils n'ont pas d'identifiant commun entre instances, seul leur **nom** est transmis ;
- **`id_docgestion_fcen`** : identifiant du document dans Doc'Gestion FCEN. C'est un champ additionnel comme les autres, gardé aussi à la racine de la réponse pour les applications qui le lisent déjà (`null` si l'instance ne le sert pas). Il est propre à chaque version d'un plan et n'est pas recopié dans une nouvelle version.

!!! note "Servie par l'instance, pas par le hub"
    Cette API est servie par **chaque instance** et non par le hub d'exploration fédérée, qui ne stocke ni les rédacteurs ni les dates de validation.

## Référence interactive

<swagger-ui src="openapi/public.json"/>
