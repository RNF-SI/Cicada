# Rejoindre l'exploration nationale

L'exploration nationale permet de chercher, depuis n'importe quelle instance CICADA, dans les plans de gestion de toutes les structures qui y participent. Elle est servie par le **hub**, exploité par RNF : chaque instance participante y publie ses plans validés, et y lit ceux des autres.

Cette page s'adresse à l'**administrateur d'une instance** : le super administrateur qui décide dans l'interface, et l'exploitant qui tient le serveur. L'écran lui-même est décrit dans la notice : [§ 6.7.6. Le partage avec l'exploration nationale](../admin-instance/parametres.md#676-le-partage-avec-lexploration-nationale). L'exploitation du hub : [Exploiter le hub d'exploration fédérée](hub.md).

**En bref**

- Rejoindre, c'est **partager** la structure de ses plans validés ; budgets, ressources humaines, données de suivi et auteurs ne sortent jamais. En retour, on explore les plans des autres.
- Tout se fait dans *Administration › Paramètres › Exploration fédérée*, sans accès au serveur : renseigner l'identité de l'instance, demander l'adhésion, saisir le code envoyé par RNF.
- Les plans partent aussitôt, puis **chaque nuit**. L'exploration devient nationale dès que le hub les a reçus.
- Se retirer : décocher la case de partage. Les plans quittent le hub immédiatement.

## Ce que cela engage

Partager est une décision **de la structure**, pas un réglage technique. Elle vaut pour tous les plans validés de l'instance (validés, modifiés, archivés) ; les brouillons ne sortent jamais. La case de partage est décochée par défaut, et aucune mise à jour ne la coche.

| Partagé | Jamais partagé |
|---|---|
| La structure des plans : enjeux, facteurs d'influence, pressions, objectifs, indicateurs, actions avec leur période, suivis, protocoles, espèces et habitats ciblés | Budgets, financements, coûts |
| L'adresse des documents du plan et des enjeux, qui deviennent consultables **sans connexion** par ce lien (le fichier reste sur l'instance) | Ressources humaines : postes, fonctions, temps de travail |
| Le nom de la structure et l'adresse de l'instance, affichés comme provenance de chaque plan | Mesures d'indicateurs, réalisations annuelles, auteurs, dates de modification, champs additionnels |

**Réciprocité.** Le hub ne sert l'exploration nationale qu'aux instances qui y ont des plans publiés : une instance qui ne partage pas, ou qui n'a encore aucun plan validé, explore ses seuls plans. Cette règle est appliquée par le hub lui-même.

Le hub garde un **instantané** : un plan modifié sur l'instance y apparaît à jour après la publication suivante.

## Avant de commencer

- Un compte **super administrateur** de l'instance.
- Une instance installée par le paquet Debian : la demande d'adhésion est authentifiée par le jeton de l'instance auprès de l'API de suivi RNF (`/etc/cicada/instance_token`, créé à l'installation).
- Un accès HTTPS **sortant** vers le hub et vers l'API de suivi. C'est l'instance qui va vers le hub, jamais l'inverse : elle n'a pas besoin d'être joignable depuis Internet pour publier. Ses documents, en revanche, ne s'ouvrent chez les autres que si son adresse publique est joignable.
- Le worker Celery et beat en service (*Administration › Mise à jour* signale une alerte sinon) : ils portent la publication de nuit.

## Identité de l'instance

Le hub reconnaît chaque instance à son **identifiant**, et affiche son **nom** comme provenance de ses plans.

| Champ | Rôle |
|---|---|
| Identifiant | court, propre à la structure : minuscules sans accent, chiffres et tirets, 50 caractères au plus (`cen-exemple`). `local` est refusé |
| Nom de la structure | requis ; tel qu'il s'affiche chez les autres structures |
| Adresse publique de l'instance | l'adresse à laquelle vos utilisateurs ouvrent CICADA ; elle sert aux liens vers vos plans et vos documents |

Si la section « Exploration fédérée » de l'installeur a été remplie ([Installation § 3.6](installation.md#36-exploration-fédérée-optionnel)), l'identité est déjà dans `/var/lib/cicada/.env`. Sinon, l'instance se dit `local` et ne peut pas rejoindre le hub : le super administrateur la renseigne avec le bouton « **Renseigner l'identité de l'instance** ». Rien n'est à faire sur le serveur.

!!! warning "Choisissez l'identifiant avec soin"
    Il ne se modifie plus dès que la demande d'adhésion est envoyée (pour le changer ensuite, écrire à RNF). Il entre aussi dans la référence publique de vos plans (`cicada:<identifiant>:<uuid>`, [API des métadonnées des plans](../api/api-publique-plans.md)) : si une application tierce lit déjà cette référence, prévenez-la.

Champ par champ, une valeur présente dans `/var/lib/cicada/.env` prime sur l'écran : le champ s'affiche alors non modifiable. Le nom et l'adresse se changent à tout moment.

## Demander l'adhésion

C'est le chemin ordinaire. Les clés d'accès au hub (deux jetons, l'un pour publier, l'autre pour lire) sont fabriquées par l'instance elle-même et ne voyagent jamais : RNF n'en reçoit que l'empreinte.

1. **Demander l'adhésion** (« Demander l'adhésion à l'exploration nationale ») en indiquant la personne que RNF contactera. Envoyer la demande **coche la case de partage** : c'est la condition pour lire les plans des autres.
2. RNF prend contact avec cette personne, puis lui envoie un **code de confirmation** par e-mail : 8 caractères, valable 7 jours, invalidé après 5 saisies erronées. La page se met à jour seule ; le bouton « Contacter RNF » écrit à RNF à tout moment.
3. **Saisir le code** et « Valider le code ». L'adhésion est acceptée : les plans validés partent aussitôt, et l'exploration devient nationale à la première publication reçue par le hub. Si vous avez choisi l'exploration « Locale » dans *Raccordement manuel*, ce choix est respecté.

Le code se saisit dans « Code de confirmation », jamais dans « Jeton de dépôt » ou « Jeton de lecture » du raccordement manuel : ces champs le refusent, et le rappellent sous eux tant qu'une adhésion est en cours.

**Quand la réponse de RNF n'arrive pas.** Une demande peut parvenir à RNF sans que sa réponse revienne à temps (réseau lent, proxy). L'instance garde alors ses jetons et affiche « Réponse de RNF non reçue » : la page vérifie d'elle-même, à chaque ouverture et toutes les quelques secondes, si RNF a reçu la demande. Reçue, elle passe en « En attente de validation » ; non reçue, la page le dit (« La demande n'est pas arrivée chez RNF ») et propose de la refaire. Ne la refaites pas tout de suite : une nouvelle demande remplace la précédente, et un code déjà envoyé pour celle-ci ne vaudrait plus. De même, si la réponse à « Valider le code » n'arrive pas, la page relit l'état aussitôt : le code a peut-être été accepté. Ne le ressaisissez pas aussitôt, chaque saisie compte comme un essai.

L'adhésion n'est pas proposée quand des jetons du hub sont déjà fournis par `/var/lib/cicada/.env` ou saisis dans *Raccordement manuel* : retirez-les d'abord (« Effacer les jetons »).

## Raccordement manuel avec des jetons

Pour une instance que RNF enrôle directement sur le hub (commande `enroler_instance`), sans adhésion. RNF vous remet deux jetons, affichés une seule fois sur le hub.

1. Vérifiez que l'identifiant de l'instance est **exactement** celui que RNF a enrôlé.
2. Dans la section « **Raccordement manuel** » : adresse du hub (pré-remplie avec celle du hub national), jeton de dépôt, jeton de lecture, et « Exploration des données » sur « Nationale (relayée par le hub) ». Les jetons sont chiffrés en base et ne sont jamais réaffichés ; un jeton renouvelé se saisit à la place de l'ancien, sans redémarrage.
3. Cochez la case de partage : les plans validés partent aussitôt.

L'adresse du hub doit commencer par `https://`.

## La publication

Une fois la case cochée et l'instance raccordée, la publication est **automatique chaque nuit**, à une heure propre à l'instance entre 1 h et 5 h (toutes les instances à la même heure satureraient le hub). Elle envoie l'**état complet** des plans validés, pas les seules modifications : une nuit sautée ne perd rien. Les plans qui ne sont plus validés quittent le hub à la publication suivante.

Le bloc « État du raccordement au hub » liste les dernières publications (automatique, manuelle, relance automatique) et leur résultat. Quand le hub est saturé ou injoignable, la publication de nuit se relance d'elle-même, jusqu'à 6 fois. Au-delà de 48 h sans publication réussie, le diagnostic l'annonce.

Publier sans attendre la nuit, sur le serveur de l'instance :

```bash
sudo docker exec cicada_prod_web python manage.py push_federation --dry-run   # construit sans rien envoyer
sudo docker exec cicada_prod_web python manage.py push_federation
```

La commande ne publie rien si la case de partage est décochée. Si un dépôt échoue en cours de route, elle l'abandonne : la publication précédente reste en place, complète. Une instance dont les dépôts sont refusés pour leur taille peut envoyer des pages plus petites : `push_federation --page-size 5` (défaut : 10 plans par page).

## Vérifier que ça marche

1. Le diagnostic en tête du bloc « État du raccordement au hub » affiche « **Raccordement opérationnel** ».
2. « **Vérifier maintenant** » interroge le hub en direct : hub joignable, instance reconnue, instance active, dernière publication reçue, nombre de plans et de documents publiés.
3. La page *Exploration* annonce une portée nationale, et chaque résultat porte la pastille de la structure d'où il vient.

| Le message dit | Que faire |
|---|---|
| L'identifiant ou le nom n'est pas renseigné | « Renseigner l'identité de l'instance » |
| Jeton de suivi introuvable | l'instance n'a pas été installée par le paquet, ou `/etc/cicada/instance_token` a été perdu : le recopier depuis l'ancien serveur après une réinstallation ([Installation § 7](installation.md#serveur-perdu--repartir-dune-sauvegarde)), ou écrire à RNF |
| L'API de suivi est injoignable | vérifier l'accès sortant du serveur, puis réessayer |
| Réponse de RNF non reçue | rien : la page vérifie d'elle-même si la demande est arrivée |
| Ceci ressemble au code de confirmation | le code se saisit dans « Code de confirmation », pas à la place d'un jeton |
| Le hub a refusé le jeton | jeton révoqué ou mal recopié : demander un nouveau jeton à RNF (raccordement manuel) |
| Le partage est désactivé | cocher la case de partage |
| La dernière publication a échoué | lire le message de l'historique ; si le hub est injoignable depuis un conteneur alors qu'il répond depuis l'extérieur, voir le [DNS interne](hub.md#variante--derrière-un-reverse-proxy-qui-porte-le-https) |

Si l'exploration répond une erreur alors qu'elle est nationale, le hub est injoignable : elle ne se replie pas en silence sur les seuls plans de l'instance, qui passeraient pour l'ensemble des plans existants.

## Se retirer

**Décocher la case de partage** (fenêtre « Retirer vos plans de l'exploration nationale ? ») retire immédiatement les plans de l'instance du hub. L'exploration redevient locale, et les documents ne s'ouvrent plus sans connexion. Si le hub est injoignable à ce moment, la case reste décochée, le diagnostic affiche « retrait en attente », et le retrait est relancé chaque heure jusqu'au succès.

Recocher la case republie les plans en arrière-plan, sans attendre la nuit, et rouvre l'exploration nationale dès qu'ils sont reçus.

L'exploitant peut aussi retirer les plans du hub en ligne de commande, sans toucher à la case :

```bash
sudo docker exec cicada_prod_web python manage.py retrait_federation --confirmer
```

Si la case reste cochée, la publication suivante les republiera.

## Réglages du serveur

Tout se règle normalement à l'écran. Ces variables de `/var/lib/cicada/.env`, écrites par l'installeur, priment sur l'écran champ par champ ; après modification, `cicada_compose up -d` ([Installation § 8](installation.md#8-modifier-la-configuration)).

| Variable | Rôle |
|---|---|
| `CICADA_INSTANCE_ID` | identifiant de l'instance (défaut : `local`, qui ne peut pas rejoindre le hub). **Ne le changez plus une fois l'instance raccordée** |
| `CICADA_INSTANCE_LABEL` | nom de la structure |
| `CICADA_PUBLIC_URL` | adresse publique de l'instance |
| `CICADA_HUB_URL` | adresse du hub ; vide, celle reçue à l'adhésion ou saisie à l'écran |
| `CICADA_HUB_PUSH_TOKEN`, `CICADA_HUB_READ_TOKEN` | jetons de dépôt et de lecture. Présents, ils ferment l'adhésion et la saisie à l'écran |
| `CICADA_EXPLORATION_SOURCE` | `local` ou `hub` (défaut : `local`). Ici, c'est **l'écran qui prime** |
| `CICADA_HUB_PUSH_AUTO` | publication de nuit (défaut : `true`). `false` : on publie seulement à la main ou en recochant la case |

Pour rendre un champ modifiable à l'écran, videz la variable puis `cicada_compose up -d`.

## Pour les développeurs

Règles de la fédération (identité, consentement, publication, relais) : [21. Exploration fédérée](https://github.com/RNF-SI/Cicada/blob/develop/docs/fonctionnalites/21-federation.md).
