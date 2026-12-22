# 13. Données de test (seeders)

## En bref

- La commande `seed_testdata` crée un jeu de données cohérent pour le développement, la recette et les tests E2E.
- Elle est **idempotente** : on la relance sans créer de doublon.
- Les années des cas sensibles au temps (prolongations, suivi, planification) sont ancrées sur l'année courante.
- Elle refuse les réglages de production (voir [Garde-fous](#garde-fous)).
- Cette page sert aussi de référence des comptes de test et des cas de recette. Pour lancer les tests : [TESTING.md](../guides/TESTING.md).

## Règles

### Commandes

```bash
docker compose exec web python manage.py seed_testdata                    # tout
docker compose exec web python manage.py seed_testdata --reset            # supprimer
docker compose exec web python manage.py seed_testdata --dry-run          # prévisualiser
docker compose exec web python manage.py seed_testdata --only=users,plans # sélectif
```

Les nomenclatures ne sont pas un seeder : elles sont importées au démarrage (`import_nomenclatures`). Le référentiel des types d'action, lui, l'est (`types_action`, ci-dessous). Les E2E relancent eux-mêmes `--reset` puis le seed, sauf avec `E2E_SEED_DATA=false` (voir [TESTING.md § 4](../guides/TESTING.md#4-e2e-playwright)).

### Comptes de test

Mot de passe commun : **`Test123!`** (`DEFAULT_PASSWORD`, `users_seeder.py`).

| Email | Rôle | Organisme | Sites | Particularité | Fixture E2E |
|---|---|---|---|---|---|
| `admin@test.fr` | Super admin | RNF | Référent Camargue, membre Aiguilles Rouges | | `superAdminPage` |
| `admin.rnf@test.fr` | Admin organisme | RNF | Référent Camargue, Aiguilles Rouges | | `adminRnfPage` |
| `admin.cen@test.fr` | Admin organisme | CEN Auvergne-Rhône-Alpes | Référent Grand-Voyeux, Vercors | Valide la demande du rédacteur externe | `adminCenPage` |
| `referent.camargue@test.fr` | Utilisateur | RNF | Référent Camargue | | `referentPage` |
| `referent.vercors@test.fr` | Utilisateur | CEN AURA | Référent Vercors | | |
| `user.rnf@test.fr` | Utilisateur | RNF | Membre Camargue, Aiguilles Rouges | Lit les plans de ses sites | `userRnfPage` |
| `user.cen@test.fr` | Utilisateur | CEN AURA | Membre Grand-Voyeux, Vercors | Lit les plans de ses sites | `userCenPage` |
| `test@example.com` | Utilisateur | RNF | Référent Camargue | Tests d'envoi d'e-mail ; **seul compte qui n'a pas accepté les CGU** (#746) ; jamais connecté (#771) | |
| `redacteur.principal@test.fr` | Rédacteur principal | RNF | — | Accès global aux plans | |
| `redacteur.externe@test.fr` | Rédacteur externe (#700) | Écotone Conseil (bureau d'études) | — | Voir [Rédacteur externe](#rédacteur-externe-718) | |
| `ancien.rnf@test.fr`, `ancien.cen@test.fr`, `stagiaire.dreal@test.fr` | Utilisateur / admin OG | RNF, CEN AURA, DREAL | — | Comptes **désactivés** | |
| `pending.rnf@test.fr`, `pending.cen@test.fr` | Utilisateur | RNF, CEN AURA | — | En attente de validation (`pending_validation`) | |
| `deletion.recent@test.fr`, `deletion.old@test.fr` | Utilisateur | RNF, CEN AURA | — | Suppression RGPD demandée il y a 5 et 25 jours | |

`pending_users` ajoute des demandes d'inscription (`PendingUser`, `nouveau.user1..3@test.fr`) : ce ne sont pas des comptes. La dernière activité des comptes varie (`DERNIERE_ACTIVITE_HEURES`, #771) : la liste des utilisateurs montre des comptes actifs, endormis et jamais connectés.

⚠ Les seeders désignent comptes et organismes **par leur index** : ajouter un compte ou un organisme **en fin de liste**.

### Organismes et sites

**Organismes** : les cinq historiques (RNF, CEN Auvergne-Rhône-Alpes, DREAL Nouvelle-Aquitaine, Parc national des Écrins, OFB), le **réseau des CEN** (#652, pour recetter les listes longues d'organismes gestionnaires) et le bureau d'études *Écotone Conseil*, sans site (#718).

| Site | Type | Gestionnaires |
|---|---|---|
| Camargue | RNN | RNF + OFB (deux gestionnaires : support des modes ventilés par organisme) |
| Aiguilles Rouges | RNN | RNF |
| Grand-Voyeux | RNR | CEN AURA |
| Vercors | PNR | CEN AURA + DREAL |
| Marais de Brouage | ENS | DREAL |
| Scandola | RNN | Parc des Écrins + OFB |
| Lac de Remoray | RNN | RNF |
| Forêt de Saou | ENSD, sans code INPN | CEN AURA |
| Vallon des Sources | RNR, **site archivé** (#961) | RNF |
| Val de Loire Bourbonnais (FR3600112) | RNN, site du plan conservé *PG test 4* (`plans_conserves`) | RNF |

### Cas de recette

#### Types d'action : Gestref V1 (`types_action`)

Une base neuve démarre sur la codification Eden 62, la nomenclature d'origine ; les instances sont sur Gestref. Le seeder `types_action` applique d'abord le passage vers la version livrée (le seul dossier de `nomenclatures_data/referentiels_types_action/`, aujourd'hui Gestref V1), comme la page *Administration › Référentiels*, sans e-mail : toutes les actions, suivis, types complémentaires et appariements du jeu d'essai portent des types Gestref V1, et rien n'est « à actualiser ». Rien n'est fait si la version est déjà en service ; `--reset` ne revient pas à Eden 62. Sur une base qui a déjà des actions (base de développement ancienne), le passage les convertit comme sur une instance : les actions « à arbitrer » restent alors à actualiser, `--reset` puis le seed repartent propres. Un seeder qui pose un type d'action le désigne par son code Gestref V1 (`CS.4.13`…).

#### Plans réalistes et cycle de vie (`plans`, `enjeux`, `minimal_plans`, `realisations`, `rh`)

| Cas | Ce qu'il permet de recetter |
|---|---|
| Chaînes de versions Camargue, Aiguilles Rouges, Vercors-Écrins | Plans archivés → plan actif → évaluation, via `plan_parent` ; statut `modifie` (#275) |
| *Grand-Voyeux 2022-2032* (brouillon, `validation_step=avis_csrpn`) et *Aiguilles Rouges 2027-2037 (workflow CSRPN)* (brouillon, `validation_step=comite_consultatif`) | Circuit CSRPN non-RNN et RNN, étape arrêté à venir (#277). L'étape CSRPN est un attribut du brouillon, pas un statut |
| Prolongations *Scandola*, *Grand-Voyeux (RNR)*, *Marais de Brouage (ENS)* | v1 archivée → v2 étendue `modifie` (#250) : en cours (+2 ans), échue et reconductible (+1 an), échue au maximum (+2 ans) ; badge par type de site (#281). Années : `periodes_extension()`, actions programmées jusqu'à l'échéance effective (#672). Verrou : `test_seed_chaines_prolongation.py` |
| *Vercors 2014-2024 (en cours de révision)* ↔ *Vercors 2026-2036 (rang suivant)* | `en_revision` + `next_rang_plan` (#278) |
| Six évaluations mi-parcours (Camargue 2005 et 2025, Vercors-Écrins 2026, Lac de Remoray 2022 en avis CSRPN, Vercors 2020 en comité, Aiguilles Rouges 2023 `modifie` + `is_mi_parcours`) | Toutes les variantes de #276 |
| *Plan complémentaire 2024-2034 - Littoral et zones humides*, *Lac de Remoray phase 2* | Plans sans membre direct, pour la demande d'accès : simple (Camargue + Scandola, validé) et combinée site + plan (Remoray, brouillon) |
| *Lacs et zones humides continentales* (brouillon), FCR *Intégration dans les politiques territoriales* | Un OO relié à la pression du FCR, l'autre (*Siéger à la commission locale de l'eau du SAGE*) à aucune → alerte de « Stratégie opérationnelle » (#731) |
| *Lacs et zones humides continentales* (brouillon), éléments partagés (#585) | Un facteur partagé entre deux enjeux, un résultat attendu entre deux objectifs (porteur : le premier objectif qui en porte un), un indicateur d'état entre deux niveaux d'exigence, un indicateur de pression entre deux résultats. Un niveau d'exigence entre deux objectifs à long terme de deux enjeux (#963). Sous le facteur partagé « Activités agricoles du bassin versant », la pression « Abreuvement direct du bétail dans les mares » n'apparaît que sous le premier enjeu (#953). Supprimer le porteur : l'enfant partagé reste sous son autre parent (#832) |
| Camargue, indicateur *Surface des habitats humides en bon état de conservation*, métrique *Ratio d'espèces typiques (niveaux non utilisés)* (`enjeux`) | Grille numérique dont « mauvais » et « bon » sont décochés : limites 0,3 (incluse dans « moyen ») et 0,4 (incluse dans « très bon »). 0,3 se range en « moyen », 0,4 en « très bon » (#917, #918) |
| Suivi autonome *Suivi des prairies humides* (`enjeux`) | Suivi sans plan, CS5, habitat EUNIS E3.4, deux protocoles : suivi partagé entre Inventaires et fiche action (#715) |

#### Plans « Ventilation — … » (`ventilation_plans`, #720, #735, #763)

Un plan **par mode de ventilation** (`Operation.ventilation_mode`) : *aucune ventilation*, *par organisme*, *par type de budget*, *par organisme et type de budget*, *par type de budget et type de poste*, *par organisme, type de budget et type de poste*. Site Camargue, années N−2 → N+2.

- **Même contenu partout** : un enjeu → OLT → NE → indicateur → métrique, trois actions CS1 / IP1 / PA1, cinq postes (dont bénévoles et prestataire). Seul l'endroit où la donnée est stockée change.
- **Valeurs attendues, identiques dans tous les plans** : **139 800 €** prévus ; **363 j** de temps de travail, dont **94 j** de bénévolat (269 j hors bénévolat). Toute différence entre deux plans est un bug de la vue. En *aucune ventilation*, les 363 j forment un seul « temps de travail total » par année (#759).
- **Réglages couverts** (#600) : coûts non détaillés dans *par type de budget* et *par organisme et type de budget* ; coût salarial **saisi** (`cout_salarial_auto=False`) dans le seul plan *par organisme, type de budget et type de poste*, à la valeur du calcul. Support de la reprise du paramétrage d'une action à l'autre (#641).
- L'action CS porte un suivi et deux protocoles, un standardisé et un libre (#642).
- Codes `CAM-VENT-…` : `RealisationsSeeder` les ignore, le seeder pose lui-même un suivi cohérent avec le mode.
- **Dépassement** (#916) : `CAM-SE01` (Camargue), année N−1, réalisé à 115 % du prévu — seul écart négatif (« − » rouge) des onglets Budget et RH du suivi des actions (`_DEPASSEMENT`).

| Cas | Ce qu'il permet de recetter |
|---|---|
| *Ventilation validée — …* (validés, `CAM-VENT-VAL-*`) | Passage fiche action → saisie du suivi, programmation figée. Suivi en cours : N−2 complète, N−1 sans PA1, N entamée sur CS1 seule. E2E : `suivi-saisie.spec.ts` (#720) |
| Planification ajustée de l'année N dans ces plans validés | CS1 revue (+10 % : 7 600 → 8 360 €), IP1 reportée en N+1, PA1 à revoir (#794). CS1 porte des réglages propres à l'année (`_REGLAGES_CS1_ANNEE`), totaux inchangés |
| *Ventilation globale — …* et *Ventilation globale validée — …* (mode le plus détaillé) | Programmation globale sur la période (#735), mêmes 139 800 € |
| *Ventilation composite — programmation* (brouillon, P1…P9) | Réglages mélangés dans un plan : modes, coûts détaillés ou non, salarial calculé ou saisi, programmation annuelle ou globale ; P9 sans déclinaison par poste (#773) |
| *Ventilation composite — suivi* (validé, S1…S4) | Réglages du suivi ≠ programmation : S1 temps réalisé par poste (#760), S2 coûts détaillés au seul suivi (#741), S3 salarial réalisé saisi (#722), S4 sans suivi, réglages proposés (#761) |
| Emprise réalisée et grille de scores | Carte prévu / réalisé de la fiche de suivi (`make_realised_geom()`) ; mesures 112 / 116 / 119 ha sur une grille « ≥ 120 ha = très bon » (#727) |

Les totaux des plans composites ne se comparent pas aux autres.

#### Suivi entre versions au même rang (`suivi_versions`, #803)

Deux chaînes construites depuis *Ventilation validée — par organisme, type de budget et type de poste* (codes `CAM-VENT-SVA-` / `CAM-VENT-SVB-`). Dans chaque v2 : PA1 supprimée (son suivi reste sur la v1), IP1 renommée (son suivi la suit), CS1 sans l'année N−2 (l'année suivie la suit sans prévu), une action ajoutée sans suivi.

- *Suivi entre versions — à valider* : v1 validée, v2 brouillon. Valider la v2 fait passer le suivi.
- *Suivi entre versions — déjà basculé* : v1 archivée (bandeau « Le suivi se poursuit… »), v2 `modifie` qui porte le suivi. L'année N−1 de CS1 ressaisie dans la v2 prime.

#### Pressions propres à certains enjeux (`pressions_par_enjeu`, #953)

Deux plans sans action ni suivi, construits avec les règles de l'écran (`facteur_variantes`). Un plan qui a déjà ses enjeux n'est pas reconstruit (les essais du testeur restent) ; `--reset` repart de zéro.

- *Pressions par enjeu — estives et tourbières* (brouillon) : « Activité pastorale » est lié à quatre enjeux. « Chargement instantané inadapté » est commune aux quatre, « Piétinement autour des points d'abreuvement » aux deux premiers, « Abandon du pâturage… » et « Écobuage non maîtrisé » propres à un seul. « Changement climatique », lié à trois enjeux, garde les mêmes pressions partout. Tous les gestes restent à faire : « Enjeux concernés », ajout d'une pression, suppression d'une pression commune (retrait d'ici ou partout, avec le rappel de l'arborescence), modification du facteur, « Lier à un autre enjeu ».
- *Pressions par enjeu — pelouses sèches et milieux aquatiques* (validé, lecture seule) : « Pastoralisme » n'a pas les mêmes pressions sous les pelouses et sous les mares ; « Fréquentation » a été dupliqué pour l'enjeu des mares (« Fréquentation des berges »), sa pression porte le badge « Élément lié ». Sert à l'export « Arborescence » et à l'affichage sans droit d'écriture.

#### Plans conservés (`plans_conserves`)

Des plans saisis sur une instance de recette, recopiés dans le jeu d'essai pour ne jamais les perdre. Chacun est rangé dans `seeders/plans_conserves/` sous la forme de ses deux classeurs réimportables (« Exporter le contenu de ce plan (Excel) » et « Exporter les actions (format réimportable, Excel) ») et rechargé par l'import de l'écran : le test d'aller-retour garantit qu'il revient à l'identique. Sa fiche (nom, années, statut, site) est décrite dans `PLANS` du seeder. Un plan qui a déjà ses enjeux n'est pas rechargé (les essais du testeur restent) ; `--reset` le supprime, le seed suivant le recharge, sous la même adresse.

- *PG test 4 Val de Loire Bourbonnais* (brouillon, 2026-2031), recopié de cicadamandine le 21/12/2026 : 8 enjeux et FCR, 120 indicateurs, 70 actions avec programmation, budgets, financements, suivis et protocoles ; aucun suivi saisi. Deux indicateurs homonymes (« Fermeture des milieux ») sous le même enjeu.

Ajouter un plan : vérifier qu'il n'a pas de suivi saisi (les classeurs ne le portent pas : colonnes « Réalisé » des exports de suivi budgétaire et RH vides), déposer ses deux classeurs sous `<nom>-arborescence.xlsx` et `<nom>-actions.xlsx`, ajouter sa fiche à `PLANS`. Un type d'action inconnu du référentiel en service (classeur venu d'une instance restée sur une autre version de Gestref) est laissé vide, avec un avertissement.

#### Site archivé (`sites`, `plans`, #961)

*Réserve Naturelle Régionale du Vallon des Sources* (RNF) est archivée depuis le 31 décembre d'il y a deux ans, motif « Classement arrivé à échéance, non renouvelé. ». Son plan terminé, *Plan de gestion - Vallon des Sources (site archivé)*, dont `admin.rnf@test.fr` est référent, reste consultable. À recetter avec `admin.rnf@test.fr` (admin de l'organisme gestionnaire) ou `admin@test.fr` : le site est absent de « Mes sites » tant que « Afficher les sites archivés » n'est pas coché, sa fiche porte la mention et le bouton « Annuler l'archivage », il ne se propose pas à la création d'un plan. Relancer le seed ré-archive le site.

#### Plans réalistes au niveau des derniers chantiers (`plans_complets`)

Sur les sept plans de `PLANS_REALISTES` (Camargue, Aiguilles Rouges, Vercors-Écrins, Lacs et zones humides, Scandola, Remoray, Brouage), sans toucher à leur programmation. Verrou : `test_seed_plans_complets.py`.

| Cas | Ce qu'il permet de recetter |
|---|---|
| Financeurs (#790) | Montant prévu par financeur, réalisé annuel. *AR-PR01* : 80 % du budget → alerte `ecart_budget` ; mécénat à catégorie libre (CAM-SE02, REM-TU06, VER-CC01) ; financeur non prévu au suivi N−1 (CAM-IP02) ; Brouage sans montants |
| Types complémentaires (#792) | Une partie des actions hors CS (`COMPLEMENTAIRES`) |
| Planification ajustée de l'année N (#794) | Camargue : revue identique, revue à −15 %, non prévue, report total (dernière année abandonnée), à revoir ; Aiguilles Rouges : revue à −15 % avec un financeur que le plan ne prévoyait pas (`FINANCEUR_AJUSTE_SEUL`, #915), report partiel ; Vercors-Écrins : report total (`SCENARIOS_PLANIFICATION`) |
| Appariements (#770) | Référentiel propre de RNF et du CEN AURA vers Gestref, proposé à l'import des actions |

#### Référentiels à actualiser (`referentiels`, #835)

Aucune version de TaxRef n'est livrée : ce seeder pose un passage TaxRef **déjà appliqué** vers une version de recette (`TAXREF_V18_RECETTE`, qui devient la version en service de l'instance de test). Il laisse deux taxons « à actualiser » dans le brouillon *Lacs et zones humides continentales* : *Pandion haliaetus* (deux propositions) et *Drosera rotundifolia* (une). Rien n'est remappé. Cas recettés : bandeau et page « Référentiels à actualiser », actualisation, enjeu réenregistré sans perdre l'élément (#835), taxon retiré qui sort du bandeau.

#### Demandes, notifications et journaux

`validation_requests` couvre chaque type de demande (accès site / plan, lien plan-site, organisme-site, référent, module…), dont une **demande d'accès en saisie** (`request_as_referent`) du rédacteur externe. La demande de **création de site** en attente de `user.cen@test.fr` porte son site inactif *Tourbière du Mont Bar* (sans organisme ni référent, comme après « Créer un site ») : son créateur le voit dans ses demandes de création et peut le modifier (#440, #594). Comptes **désactivés** à réactiver : `ancien.rnf@test.fr`, `ancien.cen@test.fr`, `stagiaire.dreal@test.fr` (#908). `notifications` et `activity_logs` couvrent les notifications récentes (`plan_csrpn_transition`, `user_first_login`, `referentiel_actions`…) et le journal de l'instance (`entity_type='instance'`). `error_logs` alimente *Administration › Logs d'erreur*.

#### Rédacteur externe (#718)

`redacteur.externe@test.fr` est le seul référent du brouillon *Plan de gestion 2027-2037 - Lac de Remoray (rédaction externalisée)* : son bureau y est organisme rédacteur **secondaire**, sous le gestionnaire du site (#714, #739), et les Suivis lui sont masqués. Il a une demande d'accès **en saisie** en attente sur *Grand-Voyeux 2022-2032*, à valider par `admin.cen@test.fr`. Verrou : `test_seed_redacteur_externe.py`.

### Architecture

| Composant | Rôle |
|---|---|
| `BaseSeeder` | Classe abstraite : `name`, `dependencies`, `seed()`, `reset()`, `get_dry_run_summary()` |
| `SeederContext` | Partage de données entre seeders : `set()`, `get()`, `require()` |
| `signals_disabled()` | Coupe les signaux Django pendant le seed (notifications, journal d'activité, index de recherche) |
| `SEEDER_CLASSES` | Liste ordonnée par dépendances ; `validate_dependencies()` vérifie l'ordre |

#### Graphe de dépendances

```
types_action
modules, groups, organismes
    ├── sites (organismes)
    ├── users (organismes, sites, groups)
    ├── pending_users (organismes)
    ├── plans_conserves (users, types_action)
    ├── plans (users, sites, types_action)
    │     ├── enjeux (plans)
    │     │     ├── minimal_plans (enjeux)
    │     │     └── realisations (enjeux)
    │     │           └── rh (minimal_plans, realisations)
    │     │                 └── plans_complets (realisations, rh, minimal_plans)
    │     ├── ventilation_plans (plans)
    │     │     └── suivi_versions (ventilation_plans)
    │     └── pressions_par_enjeu (plans)
    ├── validation_requests (users, sites, plans, organismes)
    ├── notifications (… validation_requests)
    ├── error_logs (users)
    └── activity_logs (users, sites, plans, organismes, validation_requests)
```

`--only` résout les dépendances : `--only=users,plans` exécute aussi `organismes`, `groups` et `sites`, dans l'ordre.

### Garde-fous

- **Production** : la commande refuse les réglages de production (`est_production()`), sauf `--instance-de-production` pour une instance de démonstration.
- **Base neuve** (CI) : les signaux étant coupés, le seed reconstruit lui-même l'index de recherche dès que `plans` a tourné (`rebuild_search_index`), sinon l'exploration ne trouve rien. Il crée la configuration de l'instance **avant** de dater l'acceptation des CGU, sinon la fenêtre d'acceptation couvrirait chaque page E2E. Verrou : `test_seed_cgu.py`.
- **Cohérence** : `tests/apps/core/test_seed_coherence_ventilation.py` relance le seed complet deux fois (idempotence) et vérifie chaque action contre les règles de programmation et de suivi en vigueur (#759, #760, #773, #735, #715, #803…). Les seeders d'actions génériques s'appuient sur `_coherence.py` (`couts_detailles()`, `MONTANTS_VIDES`, `aligner_suivis_sur_actions()`).

### Ajouter un seeder

1. Créer `seeders/mon_seeder.py`, classe héritant de `BaseSeeder`.
2. Définir `name` (identifiant de `--only`) et `dependencies`.
3. Implémenter `seed()`, `reset()` et `get_dry_run_summary()`. `seed()` doit rester idempotent (`update_or_create`, `get_or_create`).
4. Ajouter la classe à `SEEDER_CLASSES` (`__init__.py`), après ses dépendances.
5. Un seeder qui crée des actions doit passer `test_seed_coherence_ventilation.py`. S'il pose lui-même un suivi, ses codes doivent l'écarter de `RealisationsSeeder` (préfixe `CAM-VENT-`).
6. Ajouter son cas de recette à la section [Cas de recette](#cas-de-recette).


## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/core/management/commands/seed_testdata.py` | Orchestrateur : options, garde-fou de production, reconstruction de l'index de recherche |
| `seeders/__init__.py` | `SEEDER_CLASSES`, `SEEDER_REGISTRY`, `validate_dependencies()` |
| `seeders/base.py`, `context.py`, `signals.py` | `BaseSeeder`, `SeederContext`, `signals_disabled()` |
| `seeders/_coherence.py`, `_geo_helpers.py` | Règles communes aux seeders d'actions, emprises |
| `seeders/<nom>_seeder.py` | Un seeder par domaine (dates d'acceptation des CGU : `users_seeder.py`) |
| `frontend/e2e/fixtures/auth.fixture.ts` | Sessions E2E par compte de test |

## Tests

- `tests/apps/core/test_seed_coherence_ventilation.py` : idempotence et cohérence de chaque action avec les règles en vigueur
- `tests/apps/core/test_seed_plans_complets.py`, `test_seed_chaines_prolongation.py`, `test_seed_redacteur_externe.py`, `test_seed_cgu.py`
- `tests/apps/core/test_seed_types_action.py` : Gestref V1 mis en service une seule fois, gardé après `--reset`
- `tests/apps/core/test_seed_plans_conserves.py` : plans conservés rechargés de leurs classeurs, idempotence, retour après `--reset`

## Page d'aide liée

Aucune : le jeu d'essai ne sert qu'au développement et à la recette.

---

← [Exploration des données](12-exploration.md) | [Index](../FONCTIONNALITES.md) | [Plans de gestion](14-plans.md) →
