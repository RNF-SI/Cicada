# Champs additionnels

Chaque instance peut ajouter ses propres champs au formulaire du plan de gestion, depuis *Administration › Paramètres › Champs additionnels*. L'usage est décrit dans la [notice de l'administrateur d'instance](../admin-instance/champs-additionnels.md) ; cette page dit ce que cela représente côté serveur : où c'est rangé, ce qu'une mise à jour en fait, et comment y accéder.

## En bref

| | |
|---|---|
| Qui définit les champs | le super administrateur de l'instance, depuis l'interface |
| Effet sur la base | aucune modification de structure : une ligne par champ, les valeurs dans une colonne JSON |
| Objets concernés | le plan de gestion (chaque version a ses valeurs) |
| Redémarrage | aucun |
| Sort de l'instance | uniquement par l'API publique des plans, champ par champ ; jamais vers l'exploration ni le hub |

## Où c'est rangé

### Les définitions : `ccd_commons.t_champs_additionnels`

Une ligne par champ.

| Colonne | Rôle |
|---------|------|
| `code` | nom technique, clé des valeurs et de l'API. Unique par formulaire, **non modifiable** après la création |
| `emplacement` | formulaire concerné. Seule valeur aujourd'hui : `plan` |
| `libelle`, `aide` | ce que voit l'utilisateur |
| `type_champ` | `texte`, `texte_long`, `nombre`, `date`, `booleen`, `liste`, `lien`. **Non modifiable** après la création |
| `choix` | pour une liste : `[{"code": "…", "libelle": "…"}]` |
| `obligatoire`, `ordre`, `actif` | comportement dans le formulaire |
| `repris_nouvelle_version` | la valeur est recopiée, ou non, dans une nouvelle version du plan |
| `modifiable_plan_valide` | le champ se renseigne aussi sur un plan validé |
| `api_publique` | le champ est servi par l'API publique des plans |

### Les valeurs : `general.t_plan_gestion.champs_additionnels`

Une colonne JSON sur la table des plans, indexée par le nom technique :

```json
{"id_docgestion_fcen": "DG-42", "programme": "life", "depot_prefecture": "2026-11-26"}
```

| Type du champ | Valeur enregistrée |
|---------------|--------------------|
| Texte, texte long, lien | une chaîne |
| Nombre | un nombre |
| Date | une chaîne `AAAA-MM-JJ` |
| Oui / non | `true` ou `false` |
| Liste de choix | le **code** du choix (pas son libellé) |

Un champ vide n'a pas de clé. Les valeurs d'un champ **désactivé** restent dans la colonne : elles ne sont plus ni affichées ni modifiables, et reviennent si le champ est réactivé.

Lire les valeurs en base :

```sql
SELECT nom, champs_additionnels->>'id_docgestion_fcen' AS id_fcen
FROM general.t_plan_gestion
WHERE champs_additionnels ? 'id_docgestion_fcen';
```

!!! warning "Ne pas modifier ces tables à la main"
    Les valeurs sont contrôlées par l'application (type, obligatoire, appartenance à la liste). Une valeur écrite directement en base peut ne plus s'enregistrer depuis le formulaire. Pour changer une définition ou une valeur, passez par l'interface ou par l'API.

## Ce qu'une mise à jour en fait

Jusqu'à cette version, l'« ID Doc'Gestion FCEN » était une colonne de la table des plans (`id_docgestion_fcen`), affichée selon une option des paramètres (`enable_docgestion_fcen`). La mise à jour le transforme en champ additionnel, **automatiquement et sans perte** :

| Instance avant la mise à jour | Après |
|-------------------------------|-------|
| Option activée | champ `id_docgestion_fcen` créé, actif, avec ses valeurs |
| Option désactivée, mais des plans renseignés | champ créé **désactivé**, valeurs conservées |
| Jamais utilisé | rien n'est créé |

Le champ repris garde ses réglages d'avant : texte, non repris dans une nouvelle version, servi par l'API publique, non modifiable sur un plan validé. L'ancienne colonne et l'ancienne option sont retirées. La date de modification des plans n'est pas touchée (elle sert de borne à une application qui lit l'API publique).

Il n'y a aucune commande à lancer : c'est une migration, appliquée par la mise à jour. Un retour à la version précédente par `cicada-restore … --avec-sa-version` restaure la base d'avant, donc l'ancienne colonne.

## Accès par l'API

| Qui | Endpoint | Ce qu'il donne |
|-----|----------|----------------|
| Application tierce, sans connexion | `GET /api/public/plans/` | `champs_additionnels` : `{code: valeur}` des seuls champs actifs « servis par l'API publique ». La clé `id_docgestion_fcen` est conservée à la racine de chaque plan. Voir [API publique des plans](../api/api-publique-plans.md) |
| Utilisateur qui a accès au plan | `GET /api/plans/plans/{id}/` | `champs_additionnels` (toutes les valeurs) et `champs_additionnels_affiches` (libellé du champ, valeur en clair) |
| Référent ou administrateur | `PATCH /api/plans/plans/{id}/champs-additionnels/` | saisie sur un plan validé, pour les seuls champs « modifiables sur un plan validé » |
| Utilisateur connecté | `GET /api/champs-additionnels/?emplacement=plan` | les champs actifs d'un formulaire |
| Super administrateur | `POST`, `PATCH`, `DELETE /api/champs-additionnels/…` | définition des champs |

L'API publique donne les valeurs, pas leur description : pour une liste, une application tierce reçoit le code du choix et doit connaître elle-même sa signification.

## Ce qui ne peut pas se perdre

- Un champ qui porte des valeurs ne se supprime pas (l'API répond 409) : il se désactive.
- Un choix de liste utilisé par au moins un plan ne se retire pas.
- Le nom technique et le type sont figés à la création.
- Les valeurs sont dans la base : elles sont donc couvertes par les sauvegardes de l'instance, au même titre que les plans.
