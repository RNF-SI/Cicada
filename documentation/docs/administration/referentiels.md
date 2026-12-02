# Référentiels et nomenclatures

!!! abstract "En bref"
    - CICADA embarque ou télécharge seul ses référentiels : nomenclatures, TaxRef (taxons), HabRef (habitats), INPG (géologie), protocoles standardisés (CAMPanule, MhéO, RNF) et découpage administratif.
    - Ils se chargent **au démarrage** de l'application et sautent ce qui est déjà en place : à l'installation comme à la mise à jour, rien n'est à lancer.
    - Le premier démarrage **télécharge TaxRef et HabRef** depuis `geonature.fr` (HTTPS sortant) : comptez plusieurs minutes et environ 500 Mo dans la base.
    - Une **nouvelle version** d'un référentiel des plans (Gestref, PressRef, TaxRef, HabRef) ne s'applique jamais seule : c'est le super admin qui la décide, dans *Administration › Référentiels* ([§ 6.10](../admin-instance/referentiels.md)).
    - Une liste vide (espèces, habitats) : voir [Dépannage](#dépannage).

Les commandes de cette page se lancent sur le serveur de l'instance. `cicada_compose` est la fonction définie dans [Modifier la configuration](installation.md#8-modifier-la-configuration).

---

## Vue d'ensemble des référentiels

| Référentiel | Schéma PostgreSQL | Source | Au démarrage | Place en base |
|---|---|---|---|---|
| **Nomenclatures** (listes de valeurs : types de sites, statuts, types d'action…) | `ref_nomenclatures` | fichiers embarqués | chargées, complétées s'il en manque | < 1 Mo |
| **TaxRef** (taxons) | `taxonomie` | **téléchargé** depuis `geonature.fr` (INPN) | chargé si la version attendue n'est pas installée | ~400 Mo |
| **HabRef** (habitats) | `ref_habitats` | **téléchargé** depuis `geonature.fr` (INPN) | chargé s'il est absent | ~30 Mo |
| **INPG** (sites géologiques, diffusion publique) | `ref_inpg` | fichier embarqué | chargé s'il est absent | ~30 Mo |
| **Protocoles standardisés** : catalogue CAMPanule (INPN / PatriNat), protocoles MhéO et RNF | `ref_campanule` | fichiers embarqués | chargés s'ils sont absents ; MhéO et RNF ajoutés ou mis à jour dès qu'un protocole manque ou que sa fiche a changé | quelques Mo |
| **Découpage administratif** (régions, départements) | `ref_geo` | contours embarqués (découpage IGN) | chargé s'il est absent, puis rattachement des sites | quelques Mo |

Les schémas portent les noms de ceux de GeoNature, mais CICADA a **sa propre base** : il ne lit jamais les référentiels d'une base GeoNature voisine.

Seuls TaxRef et HabRef demandent un accès à Internet. Le reste est dans l'image de l'application : une instance sans accès sortant a tout, sauf les espèces et les habitats (voir [Dépannage](#taxref--import-échoue-au-téléchargement)).

---

## Ce qui se charge seul, ce qui ne se charge jamais seul

### Au démarrage du conteneur `web`

À chaque démarrage, avant de servir les pages, le conteneur `web` enchaîne :

1. les migrations de la base ;
2. `import_nomenclatures`, `import_habref`, `import_taxref`, `import_inpg`, `import_campanule`, `import_ref_geo` ;
3. la reconstruction de l'index de l'exploration des données, s'il est périmé ;
4. la collecte des fichiers statiques et la vérification de Django.

Chaque import **saute ce qui est déjà installé** : un redémarrage ordinaire ne prend que quelques secondes. Un import qui échoue **ne bloque pas** le démarrage : le journal porte une ligne `WARN: import_… a échoué (non bloquant)` et l'application démarre avec ce qu'elle a.

### Premier démarrage

Le premier démarrage (fin de l'installation) charge tout. TaxRef est le plus long : téléchargement d'une archive d'environ 60 Mo, puis chargement de quelque 700 000 noms et construction de l'index de recherche, **plusieurs minutes** au total. HabRef télécharge environ 20 Mo.

Prévoyez, en plus de l'application :

- environ **500 Mo** dans la base pour l'ensemble des référentiels (TaxRef en occupe l'essentiel) ;
- les archives TaxRef et HabRef, et leur version décompressée, dans le dossier temporaire du conteneur `web` (`/tmp/cicada_taxref_cache`, `/tmp/cicada_habref_cache`), jusqu'à ce que le conteneur soit recréé.

Pendant ce chargement, l'application n'est pas encore prête : c'est normal. Lors d'une mise à jour, CICADA attend qu'elle le soit, jusqu'à 30 minutes (`CICADA_MAJ_DELAI_DEMARRAGE`, défaut : 1800 s).

### Ce qui ne se charge jamais seul

- **Le passage des plans à une nouvelle version** de Gestref (types d'action), PressRef (types de pression), TaxRef ou HabRef : les éléments déjà saisis dans les plans ne changent que sur décision du super admin ([ci-dessous](#passer-à-une-nouvelle-version-dun-référentiel)).
- **Le rechargement complet d'un référentiel déjà installé** : il n'a lieu que si une nouvelle version de CICADA attend une autre version de TaxRef, ou par une commande lancée volontairement ([Recharger un référentiel](#recharger-un-référentiel)).

### TaxRef allégé (`TAXREF_IMPORT_OPTS`)

`TAXREF_IMPORT_OPTS=--lite` ne charge qu'environ 8 000 taxons représentatifs (noms valides, rangs espèce et supérieurs, nombre limité par groupe). Il sert au **développement, aux tests et aux instances de démonstration** : ajoutez la ligne au `.env` puis recréez les conteneurs (`cicada_compose up -d`). Sans elle, une instance charge **TaxRef complet** ; si une version allégée y avait été chargée, elle est remplacée par la version complète au démarrage suivant.

---

## Base PostgreSQL externe

Quand la base est sur un serveur PostgreSQL existant, le script de préparation `cicada-prepare-db` ([Installation, § 3.3](installation.md#33-base-de-données-postgresql)) fait tout ce dont les référentiels ont besoin :

| Besoin | Pourquoi | Fait par |
|---|---|---|
| Base appartenant au compte de l'application (`cicada_user`) | les imports créent leurs schémas et vident puis rechargent leurs tables | le script |
| Extension `postgis` | géométries des sites, INPG, découpage administratif ; seule extension qui exige un super-utilisateur | le script, en `postgres` |
| Extensions `pg_trgm`, `unaccent`, `uuid-ossp`, `fuzzystrmatch` et schémas de CICADA | recherche approchée dans les listes (espèces, habitats, protocoles) | le script, avec le compte de l'application |
| Compte de l'application **propriétaire de la fonction `unaccent`** | l'import TaxRef la déclare immuable pour construire l'index de recherche sans accents | le script |

Base préparée **sans** le script : sans la dernière ligne, TaxRef se charge quand même, mais sans l'index sans accents (une recherche « ecrevisse » ne trouve pas « écrevisse »). Sur le serveur de base :

```bash
sudo -u postgres psql -d cicada -c "ALTER FUNCTION public.unaccent(text) OWNER TO cicada_user;"
sudo docker exec cicada_prod_web python manage.py import_taxref --force   # sur le serveur CICADA
```

(Adaptez `cicada` et `cicada_user` si vous avez changé le nom de la base ou du compte.)

---

## Recharger un référentiel

À lancer **volontairement**, sur le serveur CICADA, quand un import a échoué ou qu'une liste est incomplète. Sans option, chaque commande ne fait rien si le référentiel est déjà en place ; `--force` vide et recharge.

```bash
sudo docker exec cicada_prod_web python manage.py import_nomenclatures
sudo docker exec cicada_prod_web python manage.py import_habref
sudo docker exec cicada_prod_web python manage.py import_taxref          # plusieurs minutes
sudo docker exec cicada_prod_web python manage.py import_inpg
sudo docker exec cicada_prod_web python manage.py import_campanule
sudo docker exec cicada_prod_web python manage.py import_ref_geo
```

| Commande | Options utiles |
|---|---|
| `import_nomenclatures` | `--force` : ajoute les valeurs manquantes et rétablit les libellés des fichiers livrés, sans toucher aux données qui les utilisent ; rétablit aussi la version en service de Gestref et de PressRef |
| `import_taxref` | `--force` : recharge la version attendue ; `--cache-dir <dossier>` : dossier où chercher ou déposer l'archive (défaut : `/tmp/cicada_taxref_cache`) |
| `refresh_taxref_views` | reconstruit la liste de recherche des espèces, sans rien télécharger |
| `import_habref` | `--force` : recharge la version attendue ; `--cache-dir <dossier>` (défaut : `/tmp/cicada_habref_cache`) |
| `import_inpg`, `import_campanule` | `--force` |
| `import_ref_geo` | `--force` : recharge les contours ; `--no-link` : sans recalculer le rattachement des sites |
| `refresh_site_areas` | recalcule le rattachement des sites aux départements et régions : tous, `--site <id>` (répétable), ou `--missing` (sites sans rattachement) |

Recharger un référentiel ne fait rien perdre aux plans : ils gardent le code et le nom de chaque taxon, habitat ou protocole choisi, sans dépendre de la table rechargée.

---

## Découpage administratif (`ref_geo`)

`ref_geo` contient les régions et départements français (métropole, outre-mer) et le **rattachement de chaque site** à ses départements et régions. Il sert au filtre « zone géographique » de l'exploration des données.

- Les contours sont dans l'image : aucun téléchargement.
- Le rattachement d'un site se calcule seul, à sa création et à chaque changement de sa géométrie. Un site au large (réserve marine) est rattaché au département le plus proche, à une centaine de kilomètres au plus. Un lien posé à la main n'est jamais écrasé.
- Un calcul qui échoue n'empêche pas d'enregistrer le site. Il se rattrape par `refresh_site_areas --missing` ([ci-dessus](#recharger-un-référentiel)).

---

## Passer à une nouvelle version d'un référentiel

Quatre référentiels portés par les plans évoluent : les types d'action (**Gestref**, qui succède à la codification Eden 62), les types de pression (**PressRef**), les taxons (**TaxRef**) et les habitats (**HabRef**). Une nouvelle version renomme, regroupe ou scinde des codes ; les éléments déjà saisis dans les plans doivent alors suivre.

**Mettre à jour CICADA ne change aucun de ces référentiels dans les plans.** Une version livrée avec l'application attend la décision du super admin, instance par instance.

### Depuis l'interface (recommandé)

*Administration › Référentiels* : simulation, application, suivi de la transition, annulation. Voir [§ 6.10 Changer de version d'un référentiel](../admin-instance/referentiels.md).

### En ligne de commande

Même déroulé, mêmes effets. Sans option, la commande **simule** : elle n'écrit rien et affiche, plan par plan, ce qui serait converti d'office et ce que les référents auront à choisir.

```bash
# Types d'action (Gestref)
sudo docker exec cicada_prod_web python manage.py passage_types_action gestref_v1              # simulation
sudo docker exec cicada_prod_web python manage.py passage_types_action gestref_v1 --appliquer  # applique, prévient les référents
sudo docker exec cicada_prod_web python manage.py passage_types_action gestref_v1 --annuler    # revient à la version de départ

# PressRef, TaxRef, HabRef
sudo docker exec cicada_prod_web python manage.py passage_referentiel <pressref|taxref|habref> <version>   # simulation
#   … --appliquer, ou --annuler
```

- `--sans-email` (avec `--appliquer`) : les référents sont prévenus dans l'application seulement.
- `<version>` est le nom du dossier de la version livrée. Pour voir ce qui est livré :

  ```bash
  sudo docker exec cicada_prod_web ls /app/nomenclatures_data/referentiels_types_action /app/nomenclatures_data/referentiels_versions/taxref
  ```

- Seul le dernier passage appliqué s'annule. Annuler défait aussi les choix déjà faits par les référents ; réappliquer le passage vers la même version les reprend ([§ 6.10.4](../admin-instance/referentiels.md#6104-annuler-un-passage)).
- Une instance « en retard de plusieurs versions » passe quand même, sans conversion automatique : la simulation l'annonce.

### Nouvelle version de TaxRef

| Étape | Qui | Ce qui se passe |
|---|---|---|
| 1. Installer la version de CICADA qui attend la nouvelle version de TaxRef | l'exploitant, par le bouton *Mettre à jour* | rien ne change encore dans les plans |
| 2. Charger TaxRef | l'instance, au démarrage qui suit | elle **télécharge** la nouvelle version depuis `geonature.fr` et remplace la table. Sans accès sortant, elle garde l'ancienne ([Dépannage](#taxref--import-échoue-au-téléchargement)) |
| 3. Faire suivre les plans | le super admin, *Administration › Référentiels* | les taxons des enjeux et des responsabilités de site sont convertis ; les cas ambigus sont confiés aux référents |

Tant que l'étape 3 n'est pas faite, les plans affichent le nom de l'ancienne version : rien n'est perdu. Chaque instance passe à son rythme ; l'exploration fédérée n'en souffre pas, le hub gardant toutes les versions.

HabRef n'est chargé qu'une fois, en version 5.0 : CICADA ne recharge pas seul une autre version.

### Types d'action : Gestref V1

Une instance encore en Eden 62 passe directement à Gestref V1. Une instance dont la version en service s'appelle « Gestref bêta (octobre 2026) » avait appliqué une version d'essai : passez à Gestref V1, qui reprend d'office ce que l'essai avait converti, à partir du type d'origine, et conserve les types choisis par les référents.

La catégorie d'action des réserves (les 9 domaines d'activité CT88) n'est jamais touchée par un passage. Une instance passée à Gestref avant que cette règle existe est réparée automatiquement, une seule fois, par la mise à jour. Pour voir ce que cette réparation a fait (sans rien écrire) : `sudo docker exec cicada_prod_web python manage.py reparer_categories_reserve`.

---

## Dépannage

Premier réflexe, les journaux du démarrage :

```bash
cicada_compose logs web | grep -E "=== Import|WARN"
```

### Un référentiel est vide

L'import a échoué au démarrage (ligne `WARN: import_… a échoué`). Corrigez la cause indiquée juste au-dessus dans le journal, puis relancez l'import concerné ([Recharger un référentiel](#recharger-un-référentiel)) ou redémarrez l'application (`cicada_compose restart web`). Voir aussi [Installation, § 9](installation.md#un-référentiel-est-vide).

### TaxRef : import échoue au téléchargement

La page *Administration › Référentiels* le signale : « Ce référentiel n'est pas chargé ». Le téléchargement est abandonné après 10 s sans connexion ou 60 s sans données, et l'application démarre sans le référentiel ; il est retenté au démarrage suivant. Une archive interrompue n'est jamais réutilisée : elle est retéléchargée.

Le serveur ne joint pas `geonature.fr` en HTTPS (pare-feu, proxy sortant). Vérifiez depuis le serveur :

```bash
curl -sI https://geonature.fr/data/inpn/taxonomie/TAXREF_v18_2025.zip | head -1
```

Sans accès possible, déposez l'archive à la main : téléchargez-la depuis un poste qui a accès à Internet, copiez-la sur le serveur, puis :

```bash
sudo docker exec cicada_prod_web mkdir -p /tmp/cicada_taxref_cache
sudo docker cp TAXREF_v18_2025.zip cicada_prod_web:/tmp/cicada_taxref_cache/TAXREF_v18.zip
sudo docker exec cicada_prod_web python manage.py import_taxref
```

Le nom attendu dans le dossier est `TAXREF_v<version>.zip` (la version attendue s'affiche en tête de l'import : `=== IMPORT TAXREF v18 ===`). Même principe pour HabRef : archive `https://geonature.fr/data/inpn/habitats/HABREF_50.zip`, déposée sous le nom `HABREF_50.zip` dans `/tmp/cicada_habref_cache`, puis `import_habref` (la version attendue s'affiche aussi en tête : `=== IMPORT HABREF v50 ===`).

L'archive disparaît quand le conteneur est recréé (mise à jour) ; elle n'est plus utile une fois le référentiel chargé.

### Recherche d'espèces lente ou insensible aux accents absente

Sur une base externe préparée à la main, voir [Base PostgreSQL externe](#base-postgresql-externe). Sinon, reconstruisez la liste de recherche :

```bash
sudo docker exec cicada_prod_web python manage.py refresh_taxref_views
```

### Une liste de valeurs est incomplète ou un libellé erroné

```bash
sudo docker exec cicada_prod_web python manage.py import_nomenclatures --force
```

Les valeurs déjà utilisées dans les plans sont conservées.

---

Pour les développeurs : tables, formats des fichiers de version, règles du passage et procédures de mise à jour des données embarquées sont décrits dans la fiche [Référentiels](https://github.com/RNF-SI/Cicada/blob/develop/docs/fonctionnalites/20-referentiels.md).
