# Référentiels et Nomenclatures

Ce document explique l'intégration et la gestion des données de référence dans Cicada : nomenclatures métier, référentiel taxonomique (TaxRef), référentiel des habitats (HabRef), inventaire géologique (INPG) et catalogue des protocoles (CAMPanule).

> **Inspiré de GeoNature** : L'architecture suit les conventions de GeoNature (noms de schemas, structure des tables, sources de données) pour assurer la compatibilité et faciliter les échanges de données.

---

## Vue d'ensemble des référentiels

| Référentiel | Schema PostgreSQL | Source | Taille | Chargement |
|---|---|---|---|---|
| **Nomenclatures** | `ref_nomenclatures` | Fichiers SQL internes | ~500 entrées | Automatique au démarrage |
| **HabRef** (habitats) | `ref_habitats` | INPN via geonature.fr | ~29 000 habitats | Automatique au démarrage |
| **TaxRef** (taxonomie) | `taxonomie` | INPN via geonature.fr | ~700 000 taxons | Automatique au démarrage |
| **INPG** (géologie) | `ref_inpg` | Projet socle (base INPG de l'INPN) | ~3 956 sites | Automatique au démarrage |
| **CAMPanule** (protocoles) | `ref_campanule` | INPN (PatriNat) | ~4 500 entrées | Automatique au démarrage |
| **Découpage administratif** | `ref_geo` | GeoJSON embarqué (IGN via OpenDataSoft) | 109 départements + 26 régions | Automatique au démarrage |

### Provenance des données

- **TaxRef** : Référentiel taxonomique national publié par le MNHN/INPN. Contient l'ensemble des noms scientifiques de la faune, la flore et la fonge de France. Téléchargé depuis `geonature.fr/data/inpn/taxonomie/`. Mis à jour environ 1 fois par an.
- **HabRef** : Référentiel des habitats naturels publié par le MNHN/INPN. Contient les habitats des principales typologies françaises et européennes (EUNIS, Corine Biotope, Natura 2000, etc.). Téléchargé depuis `geonature.fr/data/inpn/habitats/`. Mises à jour très rares.
- **INPG** : Inventaire National du Patrimoine Géologique, géré par le BRGM pour le compte du MNHN. Contient les sites géologiques d'intérêt patrimonial de France. Les données sont extraites du « projet socle » (base INPG de l'INPN), filtrées pour ne conserver que les sites à diffusion publique (`niveau_de_diffusion = 'Public'`). Stockées dans un fichier SQL interne au projet (`backend/inpg_data/inpg_inserts.sql`). **⚠️ L'intégration INPG est susceptible d'évoluer** : le mode de récupération des données pourrait changer à terme (API, téléchargement automatique, etc.).
- **CAMPanule** : CATalogue des Méthodes et des Protocoles de collecte de données naturalistes, publié par PatriNat (OFB/CNRS/MNHN) via l'INPN. Contient les protocoles standardisés, les méthodes et techniques de collecte utilisés en France. Données publiques embarquées dans le projet en CSV (`backend/apps/campanule/data/`). Version 1, septembre 2022.
- **Découpage administratif** : contours des départements et collectivités françaises (métropole, DROM, COM, TAAF), dérivés du découpage IGN et embarqués en GeoJSON dans le projet (`backend/apps/geo/data/departements.geojson`, ~550 Ko). Les régions sont reconstruites en base par agrégation `ST_Union` des départements. Sert au filtre « zone géographique » de l'exploration des données. Voir la section dédiée ci-dessous.

### Mode lite pour les tests

TaxRef propose un mode `--lite` qui ne charge que ~8 000 taxons représentatifs au lieu de ~700 000. C'est utile pour :
- Le **développement local** (démarrage plus rapide)
- Les **tests CI** (pas besoin de l'intégralité du référentiel)
- Les **environnements de démonstration**

Pour activer le mode lite, ajouter dans votre `.env` :
```bash
TAXREF_IMPORT_OPTS=--lite
```

Le mode lite ne garde que :
- Les noms de référence (cd_nom = cd_ref, pas les synonymes)
- Les rangs espèce et supérieurs (pas les sous-espèces, variétés)
- Un cap par groupe taxonomique (~700 oiseaux, ~250 mammifères, ~3000 angiospermes, etc.)

---

## Installation

### Première installation (Docker)

```bash
# 1. Lancer les services — tout est chargé automatiquement
docker compose up -d

# 2. (Optionnel) Créer les données de test
docker compose exec web python manage.py seed_testdata
```

**Ce qui se passe automatiquement au démarrage :**

1. `python manage.py migrate` — Crée les schemas et tables (dont `taxonomie`, `ref_habitats` et `ref_inpg`)
2. `python manage.py import_nomenclatures` — Charge les nomenclatures métier
3. `python manage.py import_habref` — Charge le référentiel HabRef (~29 000 habitats)
4. `python manage.py import_taxref` — Charge le référentiel TaxRef (~700k taxons)
5. `python manage.py import_inpg` — Charge l'INPG (~3 956 sites géologiques)
6. `python manage.py import_campanule` — Charge CAMPanule (~4 500 entrées protocoles/méthodes/techniques)
7. `python manage.py import_ref_geo` — Charge les régions et départements (`ref_geo`)
8. `python manage.py rebuild_search_index --if-stale` — Reconstruit l'index de l'exploration s'il est périmé
9. `python manage.py collectstatic` — Fichiers statiques

En développement seulement (`DEBUG=True` et `DJANGO_SUPERUSER_EMAIL` renseigné), l'entrypoint crée aussi un superutilisateur. En production, le compte administrateur est créé par l'installeur.

**Pour accélérer le démarrage en développement**, ajouter dans `.env` :
```bash
TAXREF_IMPORT_OPTS=--lite
```
Cela charge uniquement ~8 000 taxons représentatifs au lieu de ~700 000.

### Comparaison avec GeoNature

| Étape | GeoNature | Cicada |
|---|---|---|
| Schemas BD | Alembic branches | Django migrations |
| Nomenclatures | Auto (Alembic `nomenclatures_inpn_data`) | Auto (`import_nomenclatures`) |
| HabRef | Auto (Alembic `habitats_inpn_data`) | Auto (`import_habref`) |
| TaxRef | Manuel (`geonature taxref import-v18`) | Manuel (`import_taxref`) |
| Réf. géographiques | Optionnel (flags dans `install_all.ini`) | Non implémenté |

---

## Nomenclatures métier

### Structure des données

**Types de nomenclatures** (`ref_nomenclatures.bib_nomenclatures_types`) :
- **id_type** : Identifiant unique
- **mnemonique** : Code mnémonique du type
- **label** : Libellé descriptif
- **definition** : Définition détaillée

**Nomenclatures** (`ref_nomenclatures.t_nomenclatures`) :
- **id_nomenclature** : Identifiant unique
- **id_type** : Référence vers le type
- **cd_nomenclature** : Code technique unique (ex: `RNN`, `RNR`)
- **mnemonique** : Mnémonique métier
- **label** : Libellé affiché
- **hierarchy** : Code hiérarchique (optionnel)
- **actif** : Indicateur d'activation

### Commandes

```bash
# Import initial (idempotent — skip si déjà fait)
docker compose exec web python manage.py import_nomenclatures

# Upsert : ajouter les nouvelles + mettre à jour les labels/définitions modifiés
docker compose exec web python manage.py import_nomenclatures --force

# Upsert + nettoyage : idem + supprime les entrées absentes des fichiers SQL
docker compose exec web python manage.py import_nomenclatures --force --prune

# Vérification
docker compose exec web python test_nomenclatures.py
```

### Mode upsert intelligent (`--force`)

La commande utilise `INSERT ... ON CONFLICT DO UPDATE` pour :
- **Ajouter** les nouvelles nomenclatures (nouveaux types ou valeurs)
- **Mettre à jour** les labels, définitions ou hiérarchies modifiés
- **Conserver** les données existantes liées par FK (suivis, opérations, etc.)

C'est la méthode recommandée après toute modification des fichiers SQL.

### Nettoyage des obsolètes (`--prune`)

Le flag `--prune` (implique `--force`) supprime en plus les entrées qui ne sont plus présentes dans les fichiers SQL. Si une nomenclature est référencée par des données existantes (FK), elle est conservée avec un avertissement.

**Workflow typique après modification des nomenclatures :**
```bash
# 1. Modifier les fichiers SQL
#    backend/nomenclatures_data/types_inserts.sql
#    backend/nomenclatures_data/nomenclatures_inserts.sql

# 2. Appliquer les changements (ajouter + mettre à jour)
docker compose exec web python manage.py import_nomenclatures --force

# 3. (Optionnel) Supprimer les entrées obsolètes
docker compose exec web python manage.py import_nomenclatures --force --prune
```

### Utilisation dans le code

```python
from apps.core.models import TypeNomenclature, Nomenclature

# Par type
type_espace = TypeNomenclature.objects.get(mnemonique='Espace naturel')
espaces = Nomenclature.objects.filter(id_type=type_espace)

# Par mnémonique
rnn = Nomenclature.objects.get(mnemonique='RNN')
```

### API REST

- `GET /api/nomenclatures/` — liste des nomenclatures : `?type=<mnémonique du type>`, `?search=`, `?prefix=`, `?ordering=`
- `GET /api/nomenclatures/{id}/` — une nomenclature

### Fichiers de données

- `backend/nomenclatures_data/types_inserts.sql` — Types de nomenclatures
- `backend/nomenclatures_data/nomenclatures_inserts.sql` — Nomenclatures

### Types d'action : changer de version du référentiel

Les types d'action (`TYPE_ACTION`) suivent un référentiel **versionné** : codification Eden 62, puis Gestref V1 (23/11/2026) et ses versions suivantes. Passer d'une version à une autre met à jour les actions et les suivis déjà saisis, d'après une table de correspondance validée.

La **catégorie d'action réserve** (`CATEGORIE_ACTION_RESERVE`, les 9 domaines d'activité des réserves CT88 : SP, CS, EI, IP, CI, MS, PR, PA, CC) n'en fait **pas** partie : un passage ne la crée, ne la désactive ni ne la modifie jamais, sur aucune action (#788). Les catégories d'une version (CS, IP, GE… de Gestref) ne servent qu'à regrouper les types dans le sélecteur et dans le fichier téléchargeable.

Chaque version est décrite dans `backend/nomenclatures_data/referentiels_types_action/<version>/` (voir le `README.md` du dossier) :

| Fichier | Contenu |
|---------|---------|
| `version.json` | code, libellé, version de départ principale (`depuis`), tables de correspondance par version de départ (`tables`), catégories écartées (`exclure_categories`, facultatif) |
| `referentiel.csv` | `code,libelle,mots_cles` — niveau 1 (`CS`) = catégorie (titre de groupe des types), niveaux 2 et 3 (`CS.1`, `CS.1.1`) = types ; `mots_cles` : précisions de recherche du type, séparées par `|` |
| `correspondance.csv`, `correspondance_<VERSION>.csv` | une table **par version de départ** : `ancien_code,nouveau_code,confiance,options,note` — confiance `sure`, `probable` ou `a_arbitrer` ; `options` : équivalents possibles séparés par `|` quand l'ancienne ligne en a plusieurs |

**Rien ne change au démarrage ni à la mise à jour d'une instance** : ces fichiers ne sont lus que par la page super-admin *Administration › Référentiels* (simulation, application, annulation : voir [Changer de version d'un référentiel](../admin-instance/referentiels.md), § 6.10) ou par la commande suivante, à lancer volontairement, instance par instance.

```bash
# 1. Simulation : ce que ferait le passage (aucune écriture)
docker compose exec web python manage.py passage_types_action gestref_v1

# 2. Application : types mis à jour, référents prévenus
docker compose exec web python manage.py passage_types_action gestref_v1 --appliquer
#    --sans-email : notifications dans l'application seulement

# 3. Retour en arrière : anciens types restaurés
docker compose exec web python manage.py passage_types_action gestref_v1 --annuler
```

Règles du passage :

- correspondance `sure` ou `probable` → l'action prend le nouveau type ; sa catégorie d'action réserve ne change pas ;
- `a_arbitrer` (ou ancien code absent de la table) → **cohabitation** : l'action garde son ancien type, devient « à actualiser », et ses référents choisissent parmi les équivalents proposés (ou ailleurs dans le référentiel) ; une action garde son suivi. Une action qui devient CS sans suivi reçoit un suivi existant ou nouveau, au moment du choix ;
- les changements automatiques restent **modifiables** par les référents, même dans un plan validé ou archivé ;
- les types de l'ancienne version sont **désactivés**, pas supprimés ;
- chaque référent d'un plan concerné (à défaut, l'administrateur de l'organisme gestionnaire) reçoit **une** notification, qui renvoie à la page « Types d'action à actualiser » (§ 4.8.3 de la notice référent) ;
- chaque action ou suivi touché est consigné (ancien type, proposition, qui a actualisé et quand) : c'est ce journal qui permet l'annulation. Annuler restaure aussi les types déjà choisis à la main depuis.

La simulation détaille, plan par plan, les actions sûres, probables et à arbitrer, les actions qui deviennent CS (volet suivi à compléter) et les plans sans destinataire.

Dans le formulaire d'une action, la catégorie d'action réserve est **pré-remplie** quand le type choisi a un équivalent évident (type `CS.1.1` → catégorie CS) et reste modifiable ; une catégorie choisie à la main n'est pas écrasée.

#### Réparer une instance passée à Gestref avant #788

Avant la correction #788, un passage remplaçait les catégories des réserves par celles de Gestref (MS, EI, CI, PR, PA, CC désactivées, libellés de CS, IP, SP remplacés, catégorie des actions modifiée).

**La réparation est automatique** : la mise à jour par le bouton l'applique une seule fois, par la migration `plans.0146_reparer_categories_reserve`. Elle s'applique aussi quand l'instance saute plusieurs versions. **Aucune commande n'est à lancer.** Sur une instance qui n'a jamais appliqué de passage, elle ne change rien. Si des actions sont corrigées, l'index de recherche est reconstruit au même démarrage.

La commande `reparer_categories_reserve` reste disponible pour **consulter** ce que la réparation fait ou a fait. Sans option, elle n'écrit rien :

```bash
docker compose exec web python manage.py reparer_categories_reserve
```

La réparation réactive les 9 catégories avec leurs libellés d'origine (fichier des nomenclatures), désactive celles créées par le passage (identifiants ≥ 500 000) et rend à chaque action du journal sa catégorie d'avant le passage, sauf si elle a été changée à la main depuis. Elle liste ce qu'elle ne peut pas retrouver : les actions qui portent encore une catégorie Gestref sans trace dans le journal, et le nombre d'actions sans type ni catégorie (le passage pouvait effacer la catégorie d'une action sans type sans la journaliser) — à reprendre à la main dans l'application. Une fois appliquée, elle ne change plus rien.

#### Gestref V1 (23/11/2026)

La version livrée en octobre 2026 sous le nom « Gestref V1 » était une **bêta**, et sa table de correspondance depuis Eden 62 un **essai**. La vraie V1 la remplace ; les instances qui avaient appliqué la bêta la voient désormais sous le nom « Gestref bêta (octobre 2026) » (renommage automatique à la mise à jour, migration `plans.0156`).

| | Gestref V1 |
|---|---|
| Types d'action | 211, sur les niveaux 2 et 3 (`CS.1`, `CS.1.1`), dans 7 catégories (`CP` comprise) |
| Niveau 4 | **pas des types** : ses 464 libellés sont les *précisions* de leur type de niveau 3. Taper « fauche » dans le sélecteur propose « IP.2.1 Interventions mécaniques sur la végétation » et affiche « Comprend : Fauche » |
| Depuis Eden 62 | **seule source : la correspondance officielle du 23/11/2026** — équivalence stricte → `sure`, englobante → `probable`, incertaine ou sans équivalent → `a_arbitrer`. Un code qu'elle ne cite pas hérite de son code parent (`probable` au mieux) ; s'il n'a pas de parent cité, il est proposé d'après ses sous-codes ou laissé au choix du référent. La table d'octobre n'y entre pour rien |
| Depuis la bêta | la bêta est déclarée **provisoire** (`versions_provisoires`) : voir ci-dessous |

Une instance restée en Eden 62 passe **directement** à la V1, sans jamais voir la bêta.

**Instance qui avait appliqué la bêta.** Ce que le passage vers la bêta avait converti d'office reposait sur la table d'essai : ces conversions ne sont pas reprises. Chaque action ou suivi est traité selon ce qui lui est arrivé depuis :

| L'action… | Passage à la V1 |
|---|---|
| a été convertie d'office par la bêta, et personne n'y a touché | repart de son **type Eden 62** d'origine (gardé par le journal du passage) et suit la correspondance officielle |
| était restée « à actualiser » (elle porte encore son type Eden 62) | suit la correspondance officielle |
| a reçu un type **choisi par un référent** dans la bêta | ce choix est respecté : il est traduit par la table de la bêta |
| a été **saisie directement** dans la bêta | traduite par la table de la bêta |

La table de la bêta ne doit rien à la table d'essai : elle compare les deux référentiels (codes renumérotés → `sure`, libellés réécrits → `probable`, types scindés → `a_arbitrer`). La simulation indique combien d'objets repartent de leur origine (`repris_de_l_origine`).

!!! warning "Un même code ne désigne pas toujours le même type"
    De la bêta à la V1, des séries entières ont été renumérotées : « CS.1.2 » désignait les études de la qualité des eaux, il désigne maintenant les études des dynamiques hydrologiques (la qualité des eaux est devenue « CS.1.3 »). D'où trois règles :

    - **la table passe avant le code** : un code n'est « repris tel quel » que si la table de la version de départ n'en dit rien ;
    - un code que la table cite reçoit **sa propre ligne** dans la nouvelle version : l'ancien type garde son libellé, désactivé, et reste lisible tant que le référent n'a pas choisi ;
    - à l'import d'un classeur d'actions venu d'une autre instance, quand le code et le libellé d'une cellule ne s'accordent plus, c'est le **libellé** qui est suivi.

Une version suivante se prépare de la même façon. Elle déclare dans `tables` une table par version dont on veut pouvoir partir :

```json
{
  "code": "GESTREF_V2", "libelle": "Gestref V2", "depuis": "GESTREF_V1",
  "tables": {"GESTREF_V1": "correspondance.csv", "EDEN62": "correspondance_EDEN62.csv"}
}
```

Entre deux versions officielles, les conversions s'enchaînent : chaque action part du type qu'elle porte. `versions_provisoires` ne sert qu'à une version dont les conversions automatiques ne valaient pas (une bêta).

Un type présent dans les deux versions **et que la table ne cite pas** est repris tel quel.

#### Un seul dossier par référentiel, une table par version de départ (#791)

CICADA ne garde pas de suite de dossiers (Eden 62 → bêta → Gestref V1 → V2 → …) : **seul le dossier de la dernière version** est livré. Quand une version sort, son dossier **remplace** le précédent, dans `referentiels_types_action/` comme dans `referentiels_versions/<pressref|taxref|habref>/`.

Ce dossier porte en revanche **une table par version de départ** que l'on veut accompagner (`tables` de `version.json`) : toutes les instances ne partent pas du même point. Gestref V1 se rejoint ainsi depuis Eden 62 ou depuis la bêta ; une future version de TaxRef pourra l'être depuis les deux précédentes.

Une instance dont la version en service **n'a pas de table** dans la version livrée passe quand même, mais **sans aide** : la simulation et la page *Référentiels* l'annoncent, aucune correspondance n'est appliquée ni proposée (« Accepter toutes les propositions » n'accepte rien), et chaque élément concerné devient « à actualiser » en gardant son ancien code jusqu'au choix du référent — pour les types d'action et PressRef, tout code absent de la nouvelle version ; pour TaxRef et HabRef, les codes cités par la table. Un code repris tel quel par la nouvelle version n'est pas touché. Seul un passage vers la version déjà en service est refusé.

Le **hub** d'exploration fédérée garde, lui, toutes les versions et correspondances déjà importées, même retirées des fichiers : la recherche nationale continue de rapprocher une action codée plusieurs versions plus tôt.

La version initiale Eden 62 (relevé en base au premier passage) reste prise en charge tant que la transition n'est pas close sur toutes les instances ; elle sera retirée ensuite.

### PressRef, TaxRef et HabRef : changer de version

Le même mécanisme vaut pour les autres référentiels portés par les plans : types de pression (**PressRef**), taxons (**TaxRef**) et habitats (**HabRef**).

| Référentiel | Ce qui est remappé | Version de départ |
|---|---|---|
| PressRef | type de pression des pressions | `PRESSREF_CARET_V1` (nomenclature `TYPE_PRESSION`) |
| TaxRef | taxons des enjeux et des responsabilités de site | `TAXREF_V<version importée>` |
| HabRef | habitats des enjeux, des responsabilités de site et des suivis | `HABREF_V<version importée>` |

Chaque version est un dossier de `backend/nomenclatures_data/referentiels_versions/<pressref|taxref|habref>/`, au même format que les types d'action (voir son `README.md`) — un seul par référentiel, celui de la dernière version, avec une table par version de départ accompagnée (voir ci-dessus). On n'y liste que les codes qui changent : un code absent de la table et présent dans la nouvelle version n'est pas touché. La table couvre trois cas :

- une ligne nouvelle (rien à remapper) ;
- une ligne supprimée qui a un équivalent (`sure` / `probable`) ;
- une ligne à plusieurs équivalents (`a_arbitrer` + `options`), où le référent choisit.

Pour TaxRef et HabRef, **importer d'abord** la nouvelle version (`import_taxref --taxref-version …`, `import_habref`) : le passage remappe ensuite les codes, et deux anciens taxons fusionnés dans un même enjeu n'y laissent qu'une ligne.

```bash
docker compose exec web python manage.py passage_referentiel taxref taxref_v19              # simulation
docker compose exec web python manage.py passage_referentiel taxref taxref_v19 --appliquer  # applique + notifie
docker compose exec web python manage.py passage_referentiel taxref taxref_v19 --annuler
```

Les référents retrouvent les éléments à reprendre dans un onglet par référentiel de la page « Référentiels : éléments à actualiser ». Le bandeau de toutes les pages compte tous les référentiels.

!!! warning "Identifiants réservés"
    Les nomenclatures créées par un passage prennent leur identifiant à partir de **500 000**. Ne pas poser d'identifiant dans cette plage dans `nomenclatures_inserts.sql`. `import_nomenclatures --prune` ignore cette plage, et `import_nomenclatures --force` rétablit la version en service après l'upsert (sans cela, le fichier SQL réactiverait les types Eden 62).

---

## Référentiel taxonomique (TaxRef)

### Présentation

TaxRef est le référentiel taxonomique national de l'INPN. Il contient l'ensemble des espèces de la faune, la flore et la fonge de France (~700 000 noms).

- **Version actuelle** : v18 (2025)
- **Mise à jour** : ~1 fois/an par l'INPN
- **Schema** : `taxonomie`
- **Source** : `geonature.fr/data/inpn/taxonomie/TAXREF_v18_2025.zip`

### Nouvelle version de TaxRef : qui fait quoi

Chaque instance a **sa propre copie** de TaxRef, dans sa base. Le serveur de suivi ne distribue pas le référentiel : il distribue le **paquet CICADA**, et c'est la version de CICADA installée qui fixe la version de TaxRef attendue.

| Étape | Qui | Où | Ce qui se passe |
|---|---|---|---|
| 1. Choisir la version | L'équipe CICADA | Le code (`DEFAULT_VERSION` de `import_taxref`) + le dossier de correspondances `referentiels_versions/taxref/` | Une release de CICADA embarque « TaxRef vN » et la table des `cd_nom` qui changent depuis la version précédente |
| 2. Installer la release | L'administrateur de l'instance | *Administration › Mise à jour* (bouton) | Le paquet vient du dépôt APT du serveur de suivi, comme toute mise à jour |
| 3. Télécharger TaxRef | L'instance, automatiquement | Au démarrage (`import_taxref`) | L'instance voit que la vN n'est pas installée et la **télécharge elle-même depuis `geonature.fr`** (~100 Mo, plusieurs minutes), puis remplace la table `taxonomie.taxref` |
| 4. Faire suivre les données des plans | Le super admin de l'instance | *Administration › Référentiels* › TaxRef | Simulation puis application du passage : les taxons des enjeux et des responsabilités de site sont remappés, les cas ambigus sont signalés aux référents (page « éléments à actualiser ») |

Conséquences pratiques :

- **Aucune commande à lancer sur le serveur** : l'étape 3 est automatique, l'étape 4 se fait dans l'interface.
- **L'instance doit pouvoir joindre `geonature.fr` en HTTPS** au démarrage qui suit la mise à jour. Sans accès sortant, l'import échoue sans bloquer le démarrage : l'instance garde l'ancienne version. Voir [Troubleshooting](#taxref--import-échoue-au-téléchargement) pour déposer l'archive à la main.
- **Chaque instance passe à son rythme**, quand son administrateur installe la release. Deux instances peuvent donc avoir des versions différentes de TaxRef pendant un temps. La fédération n'en souffre pas : le hub garde toutes les versions et leurs correspondances.
- **Les taxons déjà saisis ne sont jamais perdus** par le rechargement : les plans conservent le `cd_nom` et une copie du nom, pas une clé étrangère vers `taxonomie.taxref`. Tant que l'étape 4 n'est pas faite, ils affichent simplement le nom de l'ancienne version.
- Une instance dont la version en service n'a **aucune table livrée** passe sans aide (voir [Un seul dossier par référentiel, une table par version de départ](#un-seul-dossier-par-référentiel-une-table-par-version-de-départ-791)).

### Tables

| Table | Description | Taille |
|---|---|---|
| `taxonomie.taxref` | Table principale (cd_nom = PK) | ~700k lignes |
| `taxonomie.bib_taxref_rangs` | Rangs taxonomiques (Règne, Classe, Espèce...) | ~16 entrées |
| `taxonomie.bib_taxref_habitats` | Types d'habitats associés (Marin, Terrestre...) | 8 entrées |
| `taxonomie.bib_taxref_statuts` | Statuts taxonomiques (Présent, Endémique...) | ~15 entrées |
| `taxonomie.t_meta_taxref` | Versioning du référentiel | 1 entrée |
| `taxonomie.vm_taxref_list_forautocomplete` | **Vue matérialisée** pour l'autocomplete | ~350k lignes |

### Commandes

```bash
# Import complet TaxRef v18 (version par défaut — ~700k taxons)
docker compose exec web python manage.py import_taxref

# Import allégé (~8000 taxons — pour dev/tests)
docker compose exec web python manage.py import_taxref --lite

# Version spécifique
docker compose exec web python manage.py import_taxref --taxref-version 17

# Forcer le rechargement
docker compose exec web python manage.py import_taxref --force

# Passer de lite à complet
docker compose exec web python manage.py import_taxref --force

# Spécifier le répertoire de cache (défaut: /tmp/cicada_taxref_cache/)
docker compose exec web python manage.py import_taxref --cache-dir /data/cache

# Rafraîchir la vue matérialisée (après modification des données)
docker compose exec web python manage.py refresh_taxref_views
```

### Processus d'import détaillé

1. **Téléchargement** du ZIP (~100 Mo) avec cache local
2. **Décompression** dans le répertoire de cache
3. **Chargement des données de référence** (rangs, habitats, statuts)
4. **Chargement du CSV principal** via `COPY FROM STDIN` (encodage WIN1252, délimiteur tabulation)
5. **Création de la vue matérialisée** `vm_taxref_list_forautocomplete` (noms valides uniquement, concaténation nom latin + nom vernaculaire)
6. **Indexation trigramme** (`gin_trgm_ops`) + `unaccent()` pour la recherche floue
7. **Mise à jour des métadonnées** (version, date)

### Cache local

Les fichiers téléchargés sont conservés dans `/tmp/cicada_taxref_cache/` :
- Le ZIP n'est pas re-téléchargé s'il existe déjà
- Le répertoire décompressé est réutilisé
- Pour forcer un nouveau téléchargement, supprimer le cache ou utiliser un autre répertoire

### API REST

| Endpoint | Description |
|---|---|
| `GET /api/taxref/version/` | Version courante du référentiel |
| `GET /api/taxref/` | Liste paginée avec filtres (`regne`, `group2_inpn`, `id_rang`, `valid_only`) |
| `GET /api/taxref/<cd_nom>/` | Détail d'un taxon |
| `GET /api/taxref/autocomplete/?search=<terme>&limit=20` | Autocomplete trigramme (min 2 caractères) |
| `GET /api/taxref/search/<field>/<ilike>/` | Recherche libre sur un champ |

### Utilisation dans le code

```python
from apps.taxonomy.models import Taxref, TMetaTaxref

# Chercher un taxon par cd_nom
loup = Taxref.objects.get(cd_nom=60577)

# Taxons valides d'un groupe
oiseaux = Taxref.objects.filter(
    group2_inpn='Oiseaux',
    cd_nom=F('cd_ref')  # Noms valides uniquement
)

# Version installée
meta = TMetaTaxref.objects.filter(referential_name='taxref').first()
```

### Bonnes pratiques

- **Pas de FK vers TaxRef** depuis vos tables métier — stocker `cd_nom` comme entier et valider à l'import. Cela permet de mettre à jour TaxRef sans casser les relations.
- **Rafraîchir la vue matérialisée** après toute modification manuelle des données.
- **Prévoir les mises à jour annuelles** : TaxRef est mis à jour ~1 fois/an. La commande `import_taxref --force` permet de recharger.

---

## Référentiel des habitats (HabRef)

### Présentation

HabRef est le référentiel des habitats naturels de l'INPN. Il contient les habitats des principales typologies françaises et européennes.

- **Version actuelle** : 5.0
- **Mise à jour** : Très rare
- **Schema** : `ref_habitats`
- **Source** : `geonature.fr/data/inpn/habitats/HABREF_50.zip`

### Tables

| Table | Description |
|---|---|
| `ref_habitats.typoref` | Typologies d'habitats (EUNIS, Corine Biotope, Natura 2000...) |
| `ref_habitats.habref` | Table principale des habitats (cd_hab = PK) |
| `ref_habitats.habref_corresp_hab` | Correspondances entre typologies |
| `ref_habitats.habref_corresp_taxon` | Correspondances habitat-taxon |
| `ref_habitats.autocomplete_habitat` | Table dénormalisée pour l'autocomplete |

### Commandes

```bash
# Import HabRef (automatique au démarrage Docker)
docker compose exec web python manage.py import_habref

# Forcer le rechargement
docker compose exec web python manage.py import_habref --force

# Spécifier le répertoire de cache
docker compose exec web python manage.py import_habref --cache-dir /data/cache
```

### API REST

| Endpoint | Description |
|---|---|
| `GET /api/habref/<cd_hab>/` | Détail d'un habitat |
| `GET /api/habref/autocomplete/?search=<terme>&cd_typo=<id>&limit=20` | Autocomplete trigramme |
| `GET /api/habref/typo/` | Liste des typologies |
| `GET /api/habref/correspondance/<cd_hab>/` | Correspondances entre typologies |

### Utilisation dans le code

```python
from apps.habitats.models import Habref, Typoref

# Chercher un habitat
habitat = Habref.objects.get(cd_hab=1234)

# Habitats d'une typologie
eunis = Habref.objects.filter(cd_typo=7)  # EUNIS
```

---

## Inventaire géologique (INPG)

### Présentation

L'INPG (Inventaire National du Patrimoine Géologique) recense les sites géologiques d'intérêt patrimonial de France. Il est géré par le BRGM pour le compte du MNHN.

- **Source** : Projet socle (base INPG de l'INPN)
- **Schema** : `ref_inpg`
- **Filtre** : Seuls les sites à diffusion publique sont inclus
- **Données** : Fichier SQL interne (`backend/inpg_data/inpg_inserts.sql`, ~34 Mo)

> **⚠️ Évolution prévue** : Le mode de récupération des données INPG pourrait évoluer à terme (API directe, téléchargement automatique depuis l'INPN, etc.). L'architecture actuelle (fichier SQL embarqué) est une solution temporaire.

### Table

| Table | Description | Taille |
|---|---|---|
| `ref_inpg.inpg` | Sites géologiques (id_inpg = PK) | ~3 956 lignes |

La table contient 88 colonnes dont : `id_inpg`, `id_metier`, `lb_site` (nom), `geom` (MultiPolygon SRID 4326), `region`, `departements`, `communes`, `interet_geol_principal`, `typologie_1/2/3`, notes d'évaluation, dates de validation, etc.

### Commandes

```bash
# Import INPG (automatique au démarrage Docker)
docker compose exec web python manage.py import_inpg

# Forcer le rechargement
docker compose exec web python manage.py import_inpg --force
```

### API REST

| Endpoint | Description |
|---|---|
| `GET /api/inpg/` | Liste paginée des sites INPG |
| `GET /api/inpg/<id_inpg>/` | Détail d'un site |
| `GET /api/inpg/autocomplete/?search=<terme>&limit=20` | Autocomplete trigramme (min 2 caractères) |
| `POST /api/inpg/validate-bulk/` | Validation en masse (id_inpg, id_metier ou nom de site) |

### Utilisation dans le code

```python
from apps.geology.models import Inpg

# Chercher un site par id_inpg
site = Inpg.objects.get(id_inpg=42)

# Recherche par nom
sites = Inpg.objects.filter(lb_site__icontains='grotte')
```

### Mise à jour des données

Pour mettre à jour les données INPG :
1. Exporter la table `inpg` depuis la base du projet socle (DBeaver ou autre outil), en filtrant sur `niveau_de_diffusion = 'Public'`
2. Remplacer le fichier `backend/inpg_data/inpg_inserts.sql`
3. Relancer l'import : `docker compose exec web python manage.py import_inpg --force`

---

## Catalogue des protocoles (CAMPanule)

### Présentation

CAMPanule (CATalogue des Méthodes et des Protocoles) est le référentiel national des protocoles de collecte de données naturalistes, publié par PatriNat (OFB/CNRS/MNHN) via l'INPN.

- **Version actuelle** : v1 (septembre 2022)
- **Mise à jour** : Très rare (v1 depuis 2022, pas de v2 annoncée)
- **Schema** : `ref_campanule`
- **Source** : CSV embarqués dans le projet (`backend/apps/campanule/data/`)
- **Source originale** : https://inpn.mnhn.fr/programme/campanule (format Access .accdb)

> **Note (issue #565) — protocoles standardisés MhéO** : côté interface, on parle désormais de **« protocole standardisé »** plutôt que de « Campanule » (MhéO n'est pas dans CAMPanule, mais a vocation à y être intégré). En plus du catalogue INPN, 5 protocoles standardisés **MhéO** (boîte à outils Milieux humides — Amphibiens, Flore, Odonates, Pédologie, Piézométrie) sont chargés dans les mêmes tables `ref_campanule.*`, dans une **plage de codes réservée** (`cd_protocole >= 900000`, cf. `MHEO_BASE`). Définis en Python dans `backend/apps/campanule/data_mheo.py` (et non en CSV), ils sont ajoutés par `import_campanule` : au premier import complet, et en **top-up idempotent** au démarrage suivant si le catalogue est déjà installé mais que MhéO manque (pas besoin de `--force`).
>
> **Protocoles RNF (issue #781)** : 3 protocoles portés par Réserves Naturelles de France — le **Diagnostic d'Ancrage Territorial (DAT)** et les deux outils **Natur'Adapt** (diagnostic de vulnérabilité et d'opportunité, plan d'adaptation au changement climatique) — suivent dans la même plage (`cd_protocole > 900100`, cf. `RNF_BASE`), définis dans `backend/apps/campanule/data_rnf.py`. Le top-up se déclenche dès qu'un de ces protocoles manque **ou que sa fiche a changé** : une instance qui a déjà MhéO les reçoit, et une fiche corrigée est rechargée, au démarrage suivant. Ces protocoles hors INPN n'ont pas de lien permanent INPN (`url_perm` vide) ; leurs références sont rangées dans `docs_web` / `prot_biblio_rel` (codes > 900000) et s'affichent sous les liens de la fiche, leurs informations pratiques dans `protocoles.infos_complementaires`.

### Tables

| Table | Description | Taille |
|---|---|---|
| `ref_campanule.protocoles` | Protocoles de collecte (cd_protocole = PK) | ~224 |
| `ref_campanule.methodes` | Méthodes de collecte (cd_methode = PK) | ~15 |
| `ref_campanule.techniques` | Techniques de collecte (cd_technique = PK) | ~178 |
| `ref_campanule.attributs` | Vocabulaire contrôlé (domaine, objectif, cible, matériel) | ~145 |
| `ref_campanule.prot_echantillonnage` | Plans d'échantillonnage par protocole | ~254 |
| `ref_campanule.docs_web` | Références bibliographiques (liens INPN Docs-Web) | ~252 |
| `ref_campanule.prot_attributs_rel` | Relation protocole-attribut (N-N) | ~1 536 |
| `ref_campanule.prot_biblio_rel` | Relation protocole-document (N-N) | ~225 |
| `ref_campanule.prot_meth_rel` | Relation protocole-méthode (N-N) | ~46 |
| `ref_campanule.prot_tech_rel` | Relation protocole-technique (N-N) | ~406 |
| `ref_campanule.meth_attributs_rel` | Relation méthode-attribut (N-N) | ~36 |
| `ref_campanule.meth_biblio_rel` | Relation méthode-document (N-N) | ~30 |
| `ref_campanule.tech_attributs_rel` | Relation technique-attribut (N-N) | ~730 |
| `ref_campanule.tech_biblio_rel` | Relation technique-document (N-N) | ~196 |
| `ref_campanule.autocomplete_protocole` | Table dénormalisée pour l'autocomplete (protocoles non obsolètes) | ~199 |

### Contenu métier

**Catégories de protocoles** (`categorie_prot`) :
- *Protocoles standardisés* : reproductibles, documentés, pour des territoires variés
- *Enquêtes (ponctuelles ou continues)* : science participative, remontées de données
- *Guides et recommandations* : cadres pour la mise en place de suivis

**Groupes cibles** (`cible`) : Oiseaux, Mammifères, Insectes et araignées, Amphibiens et reptiles, Plantes, Habitats, Multi-groupes, etc.

**Catégories d'attributs** :
- `DOMAINE` : Continental terrestre, aquatique, littoral, marin
- `OBJECTIF` : Distribution, dynamique, état de santé, richesse spécifique, etc.
- `TYPE_CIBLE` : Espèce, communauté, habitat
- `MATERIEL` : Piège Malaise, détecteur ultrasons, etc. (techniques uniquement)
- `COLLECTE` : Photographie, spécimen, indice de présence (techniques uniquement)
- `GPE_GRAND_PUBLIC` : Groupes taxonomiques vulgarisés

### Commandes

```bash
# Import CAMPanule (automatique au démarrage Docker)
docker compose exec web python manage.py import_campanule

# Forcer le rechargement
docker compose exec web python manage.py import_campanule --force
```

### Utilisation dans le code

```python
from apps.campanule.models import (
    CampanuleProtocole, CampanuleTechnique, CampanuleProtTechRel,
    AutocompleteProtocole
)

# Chercher un protocole
stoc = CampanuleProtocole.objects.filter(
    lb_protocole_court__icontains='STOC'
).first()

# Techniques utilisées par un protocole
tech_ids = CampanuleProtTechRel.objects.filter(
    cd_protocole=stoc.cd_protocole
).values_list('cd_technique', flat=True)
techniques = CampanuleTechnique.objects.filter(cd_technique__in=tech_ids)

# Recherche autocomplete (protocoles non obsolètes)
from django.db import connection
with connection.cursor() as cursor:
    cursor.execute("""
        SELECT cd_protocole, lb_protocole_court, cible, categorie_prot
        FROM ref_campanule.autocomplete_protocole
        WHERE search_name ILIKE %s
        ORDER BY similarity(search_name, %s) DESC
        LIMIT 20
    """, ['%oiseaux%', 'oiseaux'])
```

### Mise à jour des données

En cas de nouvelle version de CAMPanule :
1. Télécharger le nouveau `.accdb` depuis https://inpn.mnhn.fr/programme/campanule
2. Exporter les tables en CSV (depuis Access ou via `mdbtools`)
3. Convertir en UTF-8 : `iconv -f CP1252 -t UTF-8 fichier.csv > fichier_utf8.csv`
4. Remplacer les CSV dans `backend/apps/campanule/data/`
5. Si le schéma a changé (nouvelles colonnes/tables), adapter les modèles Django et créer une migration
6. Relancer : `docker compose exec web python manage.py import_campanule --force`

---

## Autocomplete des référentiels

Tous les autocompletes (TaxRef, HabRef, INPG, CAMPanule) fonctionnent sur le même principe :

1. **Minimum 2 caractères** saisis pour déclencher la recherche
2. **Recherche trigramme** (`pg_trgm`) avec `unaccent()` pour l'insensibilité aux accents
3. **Tri par pertinence** via `similarity()` (les résultats les plus proches en premier)
4. **Limite** configurable (défaut : 20 résultats, max : 100)
5. **Cache côté client** pour éviter les requêtes redondantes

| Référentiel | Champs recherchés | Endpoint |
|---|---|---|
| TaxRef | Nom scientifique + nom vernaculaire (via vue matérialisée) | `/api/taxref/autocomplete/` |
| HabRef | Nom français + code nomenclature (via table dénormalisée) | `/api/habref/autocomplete/` |
| INPG | Nom du site (`lb_site`) + code métier (`id_metier`) | `/api/inpg/autocomplete/` |
| CAMPanule | Libellé court + complet + auteur + cible (via table dénormalisée) | *(API à venir)* |

### Import en masse

Chaque référentiel dispose aussi d'un endpoint `validate-bulk` (POST) qui permet de valider une liste d'entrées (codes ou noms) en une seule requête. L'auto-détection du format (numérique = code, texte = nom) permet de mélanger les formats. Les entrées non trouvées sont accompagnées de suggestions (candidats les plus proches par trigramme).

---

## Architecture technique

### Schemas PostgreSQL

Cicada utilise 12 schemas PostgreSQL :

| Schema | Source | Description |
|---|---|---|
| `utilisateurs` | GeoNature | Utilisateurs et organismes |
| `referentiels` | ODASE | Espaces protégés |
| `ref_nomenclatures` | GeoNature | Nomenclatures métier |
| `ref_geo` | GeoNature (adapté) | Régions, départements et rattachement des sites — voir [Découpage administratif](#découpage-administratif-ref_geo) |
| `general` | ODASE | Plans de gestion |
| `fichiers` | ODASE | Fichiers attachés |
| `ccd_commons` | Cicada | Modules et logs |
| `ccd_notifications` | Cicada | Notifications et validations |
| `taxonomie` | GeoNature | Référentiel taxonomique TaxRef |
| `ref_habitats` | GeoNature | Référentiel des habitats HabRef |
| `ref_inpg` | Cicada | Inventaire géologique INPG |
| `ref_campanule` | Cicada/INPN | Catalogue des protocoles CAMPanule |

### Extensions PostgreSQL requises

| Extension | Usage |
|---|---|
| `postgis` | Données géospatiales |
| `pg_trgm` | Index trigramme pour l'autocomplete (TaxRef, HabRef, INPG, CAMPanule) |
| `unaccent` | Recherche insensible aux accents |
| `uuid-ossp` | Génération d'UUID |

### Performance de l'autocomplete

L'autocomplete sur 700k taxons fonctionne en <50ms grâce à :
1. **Vue matérialisée** : pré-calcule `search_name` = nom latin + nom vernaculaire
2. **Index trigramme** (`gin_trgm_ops`) : recherche partielle performante
3. **`unaccent()`** : insensibilité aux accents sans pénalité de performance
4. **`similarity()`** : tri par pertinence (les résultats les plus proches en premier)

---

## Découpage administratif (`ref_geo`)

### En bref

`ref_geo` contient les **26 régions et 109 départements** français, et le **rattachement
de chaque site** à ses départements et régions. Il sert à filtrer l'exploration des données
par territoire.

Il reprend la structure du `ref_geo` de GeoNature, en version réduite. C'est l'app Django
`backend/apps/geo/` qui le crée et le remplit : CICADA ne lit pas le `ref_geo` d'une base
GeoNature.

### Pourquoi

1. **Filtrer par territoire.** Un site n'a qu'une géométrie, aucun champ « département ».
   Pour proposer « les plans de l'Isère », il faut les contours des départements.
2. **Calculer une fois, pas à chaque recherche.** Croiser tous les sites avec les contours
   à chaque requête serait trop lent. Le rattachement est calculé quand la géométrie d'un
   site change, puis stocké.
3. **Se comprendre avec le hub.** Les identifiants `id_area` sont propres à chaque base.
   Vers le hub, les zones partent donc en **codes** (`DEP:38`, `REG:84`) ; le hub les
   retrouve dans sa propre copie de `ref_geo`, chargée depuis le même fichier.

### Ce qui change par rapport à GeoNature

Mêmes noms de tables et de colonnes, mais :

1. **Géométries en EPSG:4326** (et non dans la projection locale), comme les sites : pas
   de reprojection pour l'intersection.
2. **Colonne ajoutée** `l_areas.id_area_parent` : lien département → région, pour l'arbre
   du filtre.
3. **Table ajoutée** `cor_site_area` : rattachement site ↔ zone, avec son origine
   (`source`).
4. **Contenu réduit** : types `REG` et `DEP` seulement ; colonnes limitées à `type_code`,
   `type_name`, `type_desc` et `area_code`, `area_name`, `geom`, `centroid`, `enable`.
5. **Données** : GeoJSON embarqué dans le dépôt, régions recalculées par `ST_Union` des
   départements.

### Les trois tables

| Table | Modèle Django | Contenu |
|---|---|---|
| `ref_geo.bib_areas_types` | `AreaType` | Les types de zones : `REG`, `DEP` |
| `ref_geo.l_areas` | `LArea` | Une ligne par région ou département : code INSEE, nom, contour, région parente |
| `ref_geo.cor_site_area` | `CorSiteArea` | Une ligne par couple site ↔ zone, avec l'origine du lien |

Ce sont des modèles Django ordinaires, créés par la migration
`apps/geo/migrations/0001_initial.py`. Le schéma est imposé par `db_table`, et `ref_geo`
figure dans le `search_path` de `config/settings/base.py` :

```python
class LArea(models.Model):
    ...
    class Meta:
        db_table = '"ref_geo"."l_areas"'
```

### Comment ça marche

**1. Chargement des contours** — `python manage.py import_ref_geo`, lancé à chaque
démarrage (sans effet si les données sont déjà là). La commande lit
`apps/geo/data/departements.geojson`, crée les départements, puis fabrique chaque région en
fusionnant ses départements (`ST_Union`).

**2. Rattachement d'un site** — `apps/geo/services.py`, déclenché automatiquement à la
création d'un site et à chaque changement de sa géométrie (`apps/geo/signals.py`) :

| Situation | Résultat | `source` |
|---|---|---|
| Le contour du site (ou, à défaut, son point) touche un ou plusieurs départements | ces départements **et leurs régions** | `intersect` |
| Aucun département touché (réserve marine, géométrie au large) | le département le plus proche, à moins d'environ 110 km ; au-delà, rien | `nearest` |
| Lien saisi à la main | conservé, jamais écrasé par un recalcul | `manual` |

Un échec de calcul n'empêche jamais d'enregistrer le site ; il se rattrape avec
`refresh_site_areas --missing`.

**3. Utilisation** — le filtre de l'exploration est une simple jointure de l'ORM
(`apps/search/filters.py`) :

```python
queryset.filter(sites__site__areas__id_area__in=zones)
```

La liste des zones proposées dans le filtre vient de `GET /api/geo/zones/` (arbre régions →
départements, sans géométries).

### Réutiliser `apps.geo` dans un autre projet

- **Projet Django sans GeoNature** : copier `apps/geo/`, remplacer `users.Site` par son
  propre modèle (dans `CorSiteArea` et `signals.py`), ajouter `ref_geo` au `search_path`.
  La migration crée le schéma et les tables.
- **Base qui contient déjà le `ref_geo` de GeoNature** : la migration ne convient pas, car
  elle recréerait des tables qui existent déjà. Il faut des modèles `managed = False`
  calqués sur les tables existantes, sans `id_area_parent`, et reprojeter la géométrie du
  site vers la projection locale (`ST_Transform`) avant l'intersection.

### Commandes

```bash
# Chargement des contours + rattachement des sites (automatique au démarrage)
docker compose exec web python manage.py import_ref_geo
docker compose exec web python manage.py import_ref_geo --force     # tout recharger
docker compose exec web python manage.py import_ref_geo --no-link   # sans recalculer les sites

# Recalcul du rattachement seul
docker compose exec web python manage.py refresh_site_areas             # tous les sites
docker compose exec web python manage.py refresh_site_areas --site 12   # un site
docker compose exec web python manage.py refresh_site_areas --missing   # sites sans rattachement
```

### Mise à jour des contours

Le GeoJSON est **versionné dans le dépôt** plutôt que téléchargé au démarrage : certains
serveurs clients n'ont pas d'accès Internet sortant. Source (OpenDataSoft, découpage IGN)
et procédure de mise à jour : `backend/apps/geo/data/README.md`.

---

## Administration Django

### Accès
- **URL** : http://localhost:8000/admin/
- **Sections** : Core > Nomenclatures, Taxonomy > Taxons, Habitats > Habitats

### Fonctionnalités
- Consultation des nomenclatures, taxons et habitats
- Recherche par mnémonique, label ou définition
- Filtrage par type, statut, source, règne, groupe INPN

---

## Troubleshooting

### TaxRef : import échoue au téléchargement
```bash
# Vérifier la connectivité réseau
docker compose exec web wget -q --spider https://geonature.fr/data/inpn/taxonomie/TAXREF_v18_2025.zip

# Télécharger manuellement et placer dans le cache
docker compose exec web mkdir -p /tmp/cicada_taxref_cache
# Copier le ZIP dans le container puis :
docker compose exec web python manage.py import_taxref --cache-dir /tmp/cicada_taxref_cache
```

### HabRef : tables vides après import
```bash
# Vérifier que l'import a bien tourné
docker compose logs web | grep -i habref

# Forcer le rechargement
docker compose exec web python manage.py import_habref --force
```

### Autocomplete lent (>200ms)
```bash
# Vérifier que les index trigramme existent
docker compose exec db psql -U cicada_user -d cicada -c "\di taxonomie.*trgm*"

# Rafraîchir la vue matérialisée
docker compose exec web python manage.py refresh_taxref_views
```

### Nomenclatures manquantes ou labels incorrects
```bash
# Met à jour les labels/définitions et ajoute les nouvelles entrées
docker compose exec web python manage.py import_nomenclatures --force
docker compose exec web python test_nomenclatures.py
```

### Nomenclatures obsolètes à supprimer
```bash
# Supprime les entrées qui ne sont plus dans les fichiers SQL
# (les entrées référencées par des données existantes sont conservées)
docker compose exec web python manage.py import_nomenclatures --force --prune
```
