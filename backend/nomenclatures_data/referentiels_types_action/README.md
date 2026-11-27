# Référentiels des types d'action (#751)

Chaque dossier décrit **une version** du référentiel des types d'action et le
**passage** qui y mène depuis la version précédente. Ces fichiers ne sont **pas**
lus au démarrage : rien ne change sur une instance tant que la commande
`passage_types_action` n'y est pas lancée.

```
<version>/
├── version.json                     code, libellé, `depuis`, `tables`, catégories écartées
├── referentiel.csv                  code,libelle,mots_cles — « CS » = catégorie (titre de groupe),
│                                    « CS.1 » et « CS.1.1 » = types ; mots_cles = précisions de
│                                    recherche du type, séparées par « | »
├── correspondance.csv               table depuis la version `depuis`
└── correspondance_<VERSION>.csv     table depuis une autre version de départ
```

`version.json` de Gestref V1 :

```json
{
  "code": "GESTREF_V1", "libelle": "Gestref V1", "depuis": "EDEN62",
  "tables": {"EDEN62": "correspondance.csv", "GESTREF_BETA": "correspondance_GESTREF_BETA.csv"}
}
```

- **Une table par version de départ** (`tables`) : toutes les instances ne
  partent pas du même point. Sans `tables`, `correspondance.csv` est la table
  de `depuis`.
- **La table passe avant le code** : d'une version à l'autre, un même code
  peut désigner autre chose (de la bêta à la V1, « CS.1.2 » est passé de la
  qualité des eaux aux dynamiques hydrologiques). Un code n'est repris tel quel
  que si la table n'en dit rien ; sinon la version reçoit sa propre ligne pour
  ce code, et l'ancien type garde son libellé. Ne lister dans une table que les
  codes qui changent de sens, disparaissent ou sont scindés.
- **`mots_cles`** : le niveau 4 de Gestref n'est pas fait de types. Ses
  libellés font retrouver leur type de niveau 3 dans le sélecteur (définition
  « Comprend : … » de la nomenclature).

- `confiance` : `sure` / `probable` → l'action prend le nouveau type (le
  référent peut le corriger) ; `a_arbitrer` → l'action garde son ancien type
  (cohabitation) et ses référents choisissent. La catégorie d'action réserve
  (CT88) ne fait pas partie du référentiel : un passage n'y touche jamais (#788).
- `options` : équivalents possibles séparés par `|` (le `nouveau_code` en
  premier) quand l'ancienne ligne en a plusieurs ; le référent choisit.
- La version de départ des instances actuelles, `EDEN62`, n'a pas de dossier :
  elle est relevée en base (types actifs) au premier passage.

```bash
python manage.py passage_types_action gestref_v1              # simulation (aucune écriture)
python manage.py passage_types_action gestref_v1 --appliquer  # applique + notifie
python manage.py passage_types_action gestref_v1 --annuler    # restaure la version de départ
```

**Un seul dossier** : celui de la dernière version (#791). Quand une version
sort, son dossier remplace le précédent. Une instance dont la version en
service n'a pas de table passe sans aide : rien n'est posé automatiquement,
tout type absent de la nouvelle version est à actualiser à la main. Seul un
passage vers la version déjà en service est refusé.

**Gestref V1 (23/11/2026)** : la version livrée en octobre 2026 sous ce nom
était la bêta ; elle est renommée `GESTREF_BETA` sur les instances qui
l'avaient appliquée (migration `plans.0156`, et `nomenclatures.0004` côté hub).

- La table depuis Eden 62 vient **du seul fichier officiel** du 23/11/2026
  (`corresp-gestref_eden62_CICADA`). La table d'octobre (Eden 62 → bêta) était
  un essai : elle n'y entre pour rien.
- La bêta est déclarée **provisoire** (`"versions_provisoires":
  ["GESTREF_BETA"]`) : une action que son passage avait convertie d'office
  repart de son type Eden 62 et suit la table officielle. Seuls les types
  choisis à la main ou saisis dans la bêta passent par
  `correspondance_GESTREF_BETA.csv`, déduite de la comparaison des deux
  référentiels (pas de la table d'essai).

Voir `documentation/docs/administration/referentiels.md` (« Types d'action »).
