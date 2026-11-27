# CICADA Hub — back d'exploration fédérée

Back **API seul**, sans interface. Il agrège l'index d'exploration de plusieurs
instances CICADA et sert la recherche transverse ainsi que la fiche publique
d'un plan, quelle que soit l'instance qui l'héberge.

Il accompagne l'issue **#636**.

```
   ┌──────────┐  push état complet   ┌─────────┐
   │ CICADA   │ ───────────────────► │         │
   │ RNF      │ ◄─────────────────── │   HUB   │
   └──────────┘  recherche + fiche   │         │
   ┌──────────┐                      │ (API)   │
   │ CICADA   │ ───────────────────► │         │
   │ CEN      │ ◄─────────────────── │         │
   └──────────┘                      └─────────┘
```

## Pourquoi un projet séparé

À terme l'index de recherche ne vit plus dans CICADA : chaque instance produit
ses documents et les dépose ici, et c'est ici que la recherche s'exécute. Un
projet distinct évite d'entretenir un moteur de recherche dans un logiciel qui
ne s'en sert plus, et permet au hub d'évoluer (volume, moteur) sans toucher aux
instances.

Il vit pour l'instant dans le dépôt CICADA, le temps que le contrat d'échange se
stabilise : un seul commit fait évoluer les deux côtés. Trois choses l'y
retiennent : `filters.py`, `equivalences.py` et `surlignage.py` existent **en
deux exemplaires**, dont la parité est vérifiée par un banc qui pilote les deux
projets à la fois ; les sérialiseurs de fiche évoluent de pair ; les
référentiels nationaux sont les mêmes fichiers. Il sera extrait dans son propre
dépôt une fois le format figé.

Un dépôt commun n'empêche pas un **déploiement séparé** : chaque image a son
contexte de build, une release produit trois images (`cicada-backend`,
`cicada-frontend`, `cicada-hub`) au même tag, et chaque serveur ne tire que la
sienne. Le numéro de version partagé est un avantage tant que le contrat bouge :
« quelle version du hub parle à quelle version d'instance » ne se pose pas.

## Ce que le hub connaît — et ce qu'il ne connaît pas

Il **ne connaît pas** les modèles métier de CICADA. Ni `PlanGestion`, ni `Enjeu`,
ni `Operation`. Il ne stocke que deux choses :

| Table | Contenu |
|---|---|
| `ccd_search.t_plan_indexe` | une ligne par plan publié : son bandeau, ses facettes, et sa **fiche rendue** en JSONB |
| `ccd_search.t_recherche_contenu` | une ligne par objet explorable (enjeu, pression, action…), rattachée à son plan |

La fiche est un **instantané publié**, pas un modèle répliqué. Les sérialiseurs
de fiche de CICADA produisent déjà un arbre JSON autonome : l'instance l'envoie
tel quel, le hub le range et le ressert. C'est ce qui permet de servir la fiche
complète d'un plan distant sans recopier ici la moitié d'`apps.plans`.

Contrepartie assumée : la fiche vieillit jusqu'à la publication suivante.

Même principe pour les **écrans** d'un plan (#683, #693, `PlanIndexe.ecrans`) :
les réponses d'API de sa page, de son arborescence et de ses fiches action,
publiées par l'instance pour qu'un plan distant s'ouvre dans les écrans réels
d'une autre. Le hub les range sans les lire.

Le hub **élague** tout de même fiche et écrans à l'ingestion
(`CLES_DE_GESTION`, `apps/index/federation.py` : budget, financement, RH,
mesures, réalisations). Les instances le font déjà (`CLES_SENSIBLES`) ; le hub
ne dépend pas de leur discipline ni de leur version.

Il connaît en revanche les **référentiels nationaux** — `ref_geo` (régions,
départements) et `ref_nomenclatures` — parce que les facettes de l'exploration
s'appuient dessus et que ces référentiels sont identiques dans toutes les
instances. Ce sont les mêmes fichiers source que CICADA, montés en lecture
seule (cf. `docker-compose.hub.yml`) : les codes doivent coïncider des deux
côtés, les faire diverger casserait la résolution.

Il garde aussi **toutes les versions des référentiels versionnés** (#780) — types
d'action (Eden 62, Gestref…), PressRef, TaxRef, HabRef — et leurs **tables de
correspondance** (`ref_nomenclatures.t_referentiel_versions` / `_lignes` /
`_correspondances`), importées au démarrage par `import_referentiels` depuis les
mêmes fichiers. Les instances ne changent pas de version au même moment : chaque
document porte ses `codes_referentiel` (`TYPE_ACTION:CS.1.1`…), et
`apps/index/equivalences.py` relie les codes d'une version à l'autre. Un filtre
sur la catégorie Gestref `CS` (ou `?types_action=CS.1`) retrouve ainsi une
action publiée `EI3` par une instance encore en Eden 62. Même calcul que CICADA
(`backend/apps/search/equivalences.py`) : règle de parité.

## Ce qui identifie un document

Rien n'est identifiant entre instances : `id_pg`, `id_objet`, `id_site` et
`id_organisme` sont des séquences locales. Le plan n° 42 de RNF n'a aucun
rapport avec le plan n° 42 du CEN. D'où :

- `instance_id` fait partie de toutes les clés d'unicité ;
- les zones voyagent en **codes INSEE**, re-résolus ici en identifiants locaux ;
- les sites voyagent en **codes INPN**, et sont stockés tels quels — le hub
  n'ayant aucun site à lui, il n'a rien à quoi les apparier ;
- les organismes n'ont **aucune** clé nationale tranchée : la colonne existe et
  reste vide. Recopier un identifiant local ferait matcher le mauvais organisme,
  une corruption silencieuse ; un tableau vide produit une absence visible.

## L'API

Deux familles, aux droits distincts. **Lire n'est pas écrire** : une instance
peut légitimement consulter l'exploration sans être autorisée à y publier.

### Le registre des instances

Qui a le droit de publier et de lire vit dans une table (`ccd_search.t_instance`),
pas dans un fichier d'environnement. Les jetons d'environnement restent acceptés
en **amorce**, mais uniquement pour une instance absente du registre : dès
qu'elle y figure, c'est le registre qui décide. Sans cette règle, un jeton
révoqué en base resterait admis par une variable oubliée dans un déploiement —
autrement dit, révoquer ne révoquerait rien.

```bash
python manage.py enroler_instance rnf --libelle "Réserves Naturelles de France"
python manage.py enroler_instance rnf --renouveler depot   # l'ancien cesse d'être accepté
python manage.py enroler_instance rnf --desactiver          # refuse sans rien effacer
python manage.py enroler_instance --lister
```

Les jetons sont tirés au sort par le hub et affichés **une seule fois** : seule
leur empreinte SHA-256 est conservée. Un hachage lent (PBKDF2) protégerait d'une
attaque par dictionnaire qui n'a pas de sens contre un secret de 256 bits tiré
au sort, et se paierait à chaque page d'un dépôt qui en compte des centaines.

`GET /api/federation/instances/` rend l'état de la fédération — qui participe,
depuis quand, et à quand remonte sa dernière publication — sans jamais rendre un
jeton ni une empreinte. Il accepte l'un ou l'autre des deux jetons : la question
« untel publie-t-il encore ? » se pose autant à celui qui dépose qu'à celui qui
lit.

### Enrôlement délégué à l'API de suivi (`X-Hub-Admin-Token`, #696)

Une structure demande l'adhésion depuis son instance ; un administrateur RNF
l'accepte dans l'admin de l'API de suivi ; le suivi enrôle alors l'instance ici :

```
POST /api/federation/enrolements/
X-Hub-Admin-Token: <HUB_ADMIN_TOKEN>
{"instance_id": "cen-aura", "libelle": "CEN Auvergne-Rhône-Alpes",
 "url_publique": "https://…", "empreinte_depot": "<64 hex>", "empreinte_lecture": "<64 hex>"}
```

**Le jeton ne voyage jamais** : l'instance tire elle-même ses deux jetons et
n'envoie que leurs empreintes SHA-256 — ce que le registre stocke de toute
façon. Le hub ne génère ni ne renvoie aucun jeton.

| Réponse | Cas |
|---|---|
| 201 `{"instance_id", "active": true, "cree": true}` | instance créée avec ces empreintes |
| 200 `{…, "cree": false}` | déjà enrôlée avec **exactement** ces empreintes (un réessai du suivi n'échoue pas) |
| 409 `{"detail"}` | identifiant déjà enrôlé avec d'autres empreintes : rien n'est modifié, à trancher avec `enroler_instance` |
| 400 | corps invalide (identifiant, libellé requis, empreintes = 64 hex minuscules distinctes) |
| 403 | jeton absent ou faux, **ou `HUB_ADMIN_TOKEN` vide** (endpoint désactivé) |

`HUB_ADMIN_TOKEN` (vide par défaut) n'est détenu que par l'API de suivi. À tirer
avec `python -c "import secrets; print(secrets.token_urlsafe(48))"` et à recopier
dans le `.env` de l'API de suivi.

### Dépôt — jeton propre à chaque instance (`X-Federation-Token`)

| Appel | Effet |
|---|---|
| `POST /api/federation/lots/` | ouvre un lot |
| `POST /api/federation/lots/{id}/plans/` | dépose une page de plans, avec leur contenu et leur fiche |
| `POST /api/federation/lots/{id}/bascule/` | publie le lot et purge les plans absents |
| `DELETE /api/federation/lots/{id}/` | abandonne le lot (ne purge rien) |

L'instance émettrice est déduite du **jeton**, jamais du corps de la requête, et
la purge est bornée à l'instance du lot. Sans ces deux bornes, un jeton valide
suffirait à purger l'index de quelqu'un d'autre.

**Régulation (#701)** — toutes les instances publient la nuit :

| Réglage | Effet |
|---|---|
| `HUB_LOTS_CONCURRENTS_MAX` | au-delà de ce nombre d'autres instances en cours de dépôt, `POST /lots/` répond **429** |
| `HUB_LOTS_PAR_INSTANCE_MAX` | lots ouverts à la fois par une même instance (une publication et un retrait qui la croise) ; au-delà, 429 |
| `HUB_RETRY_AFTER_SECONDES` | valeur de l'en-tête `Retry-After` du 429 |
| `HUB_LOT_DUREE_MAX_MINUTES` | un lot ouvert depuis plus longtemps est tenu pour expiré et ne compte plus |
| `HUB_RETARD_PUBLICATION_HEURES` | au-delà sans publication réussie, `GET /api/federation/instances/` marque l'instance `en_retard` |

La relance côté instance est décrite dans
[21. Exploration fédérée](../docs/fonctionnalites/21-federation.md#régulation-et-relance-701-847).

### Lecture — jeton de lecture de l'instance (`X-Hub-Token`)

| Appel | Effet |
|---|---|
| `GET /api/exploration/contenus/` | recherche dans le contenu, avec compteurs d'onglets |
| `GET /api/exploration/plans/` | recherche d'un plan par nom, site ou zone |
| `GET /api/exploration/plans/{instance}:{slug}/` | fiche publiée d'un plan, servie **à plat** comme sur une instance, provenance à côté |
| `GET /api/exploration/plans/{instance}:{slug}/ecrans/` | écrans publiés du plan (#693) ; 404 si l'instance ne les a pas publiés |
| `GET /api/exploration/instances/` | les structures qui alimentent la recherche |
| `GET /api/geo/zones/` | arbre régions → départements, pour le filtre |

La recherche s'exécute **en un seul passage sur l'index agrégé**. C'est ce qui
rend le tri par pertinence transverse aux instances et les compteurs d'onglets
exacts — deux choses qu'une fédération qui interrogerait chaque instance puis
fusionnerait les réponses ne peut pas garantir, faute de scores comparables.

Un plan se désigne par `instance:slug` et non par son identifiant : ni l'un ni
l'autre ne sont uniques entre déploiements, et l'identifiant interne du hub
serait unique mais pas durable — un plan dépublié puis republié en obtiendrait
un nouveau.

### D'où vient chaque résultat

Toute réponse de lecture porte l'origine de la donnée : `instance_id`
(l'identifiant technique, qui trace) **et** `instance_libelle` (le nom de la
structure, qui s'affiche). La fiche y ajoute `url_instance` et
`date_publication` — elle est un **instantané déposé**, pas une lecture en
direct de la base d'origine, et l'âge de ce qu'on lit doit se voir.

Le nom est résolu dans cet ordre : le **registre** (renseigné à l'enrôlement),
puis ce que l'**instance a déclaré** en ouvrant son dernier lot (`libelle` /
`url_publique` de `POST /api/federation/lots/`), puis l'identifiant lui-même.
Jamais rien de vide : une tuile sans provenance se lit comme une donnée locale,
c'est-à-dire faux. Le repli sur la déclaration couvre l'instance qui publie
encore par jeton d'environnement — elle n'a pas de ligne au registre, et lui en
créer une à la publication la ferait basculer du côté « enrôlée », donc ferait
refuser son propre jeton.

`?instances=rnf,cen` restreint l'une ou l'autre recherche à ces structures.
`GET /api/exploration/instances/` en donne la liste — libellé, URL publique,
volumes et date de dernière publication — bornée à celles **présentes dans
l'index** : une instance enrôlée mais muette ne filtre rien et ne couvre rien,
l'afficher promettrait des résultats que la recherche ne rendra jamais.

Ces vues n'appliquent aucun périmètre utilisateur : le hub ne connaît pas les
utilisateurs. Ce qui borne l'exploration, c'est l'index lui-même et le jeton de
lecture. C'est l'instance qui relaie qui reste responsable d'authentifier son
utilisateur.

**Réciprocité (`PeutLire`)** : le jeton de lecture d'une instance n'est accepté
que si elle a des plans déposés. On ne lit que si l'on donne ; la règle est
tenue ici parce qu'une instance peut toujours rallumer son propre relais.

**Parité** : `apps/index/filters.py`, `equivalences.py` et `surlignage.py` ont
leur pendant dans `backend/apps/search/`. Toute évolution se reporte des deux
côtés ; le banc (`tests/federation/bench.py`) compare les réponses.

## Démarrer

```bash
docker compose -f docker-compose.hub.yml --env-file .env.hub up -d
```

L'API écoute sur http://localhost:8002. Le banc d'essai complet (deux instances
CICADA + le hub) est décrit dans [docs/guides/MULTI_INSTANCE_LOCAL.md](../docs/guides/MULTI_INSTANCE_LOCAL.md).

En production, l'image embarque le code **et** les référentiels nationaux (ils
ne sont montés depuis CICADA qu'en développement) :

```bash
docker compose -f docker-compose.hub.prod.yml --env-file .env.hub.prod up -d
```

Voir [Exploiter le hub d'exploration fédérée](../documentation/docs/administration/hub.md) — vhost Apache,
enrôlement d'une instance, montée de version, recette — et, côté instance,
[Rejoindre l'exploration nationale](../documentation/docs/administration/rejoindre-exploration-nationale.md).
Place du hub parmi les autres serveurs : [documentation/docs/administration/infrastructure.md](../documentation/docs/administration/infrastructure.md).

### Ne pas lancer le compose de production sur un poste de développement

`docker-compose.hub.prod.yml` porte le même `name:` (`cicada_hub`) et les mêmes
noms de conteneurs et de volume que `docker-compose.hub.yml` : le lancer sur une
machine où tourne le banc d'essai **remplace** le hub de développement et
réutilise sa base. Le nom de projet figé reste indispensable (sans lui, Compose
le déduit du dossier — « cicada » — et le service `db` détruit le conteneur de la
base de l'instance principale), mais il fait de ces deux fichiers deux façons de
piloter le même stack, pas deux stacks.

## Tests

```bash
docker compose -f docker-compose.hub.yml exec hub pytest
```
