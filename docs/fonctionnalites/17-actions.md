# 17. Actions de gestion et programmation

## En bref

Une action (`Operation`) décrit ce que le gestionnaire fait pour atteindre un objectif : son type, son calendrier, son budget, le temps de travail et, pour une action de connaissance (CS), son suivi. Sa **programmation** (budget et temps prévus) se saisit plan en brouillon ; le réalisé, plan validé (voir [18. Suivi](18-suivi.md)).

| Bloc | Champs principaux |
|------|-------------------|
| Rattachement | `id_indicateur` et/ou métriques (`CorOperationMetrique`) |
| Classement | type d'action GestRef (`id_type_action`), types complémentaires (#792), catégorie d'action réserve CT88, priorité |
| Description | libellé, description, action de restauration, sites (`CorOperationSite`), emprise (GeoJSON, WGS 84) |
| Calendrier | années (`annee_min` → `annee_max`), mois programmés, fréquence |
| Programmation | budget et temps par année (`OperationAnnee`), ou pour toute la période (#735) |
| Acteurs | opérateurs, partenaires, financeurs avec montant (#790) |
| Suivi | pour une action CS : suivi / inventaire (`SuiviInventaire`) et protocoles |

## Type d'action

- **Type principal** (`id_type_action`) : un type du référentiel en service (versionné, voir [20. Référentiels](20-referentiels.md)). Il fait le code affiché, le Bilan, les totaux et les exports par catégorie (#792).
- **Catégorie d'action réserve** (CT88, 9 domaines) : hors du référentiel versionné (#788). Le formulaire la pré-remplit depuis le type quand l'équivalent est évident, sans écraser un choix manuel (`preremplirCategorieReserve()`).
- **Types complémentaires** (#792) : `Operation.types_action_complementaires`, liste ordonnée (`CorOperationTypeAction`, `op.complementaires()`).
  - Affichés sur la fiche, dans les fiches Excel / Word (`types_complementaires_txt()`), le classeur des actions et l'index de recherche.
  - Dès qu'il y en a un, le **libellé est obligatoire** (`OperationCreateSerializer.validate`, `libelleManquant()` côté écran).
  - API : lecture `types_action_complementaires`, écriture `types_action_complementaires_ids` (remplace la liste ; absent = inchangé).
  - Copiés avec l'action (`CorOperationTypeAction.copier()`).
- **Suivi** : une action porte un suivi dès qu'**un** de ses types est CS. Le suivi prend ce type (`Operation.type_de_suivi()` : le principal s'il est CS, sinon le premier complémentaire CS). Un suivi n'a qu'un type.

## Suivi partagé avec le module Inventaires (#715)

Un même `SuiviInventaire` se saisit dans la fiche d'une action CS et dans `/inventaires`. **La fiche action fait référence** : le module Inventaires reprend ses termes et ses obligations.

- Le suivi créé ou modifié par une action prend le type de l'action.
- Une action qui n'est plus CS se **détache** de son suivi.
- « Suivi existant ? » Oui → Non **crée un nouveau suivi** : on n'écrase pas un suivi partagé.
- La fiche action saisit **tous** les protocoles du suivi (#732) et renvoie la liste complète. Chaque protocole est fusionné avec l'existant de même `id_protocole`, pour garder les champs propres au module Inventaires (`protocolesDepuisAction()`, `shared/utils/suivi-protocoles.utils.ts`).
- Les deux écrans lisent et écrivent les habitats par `shared/utils/suivi-habitats.utils.ts`. Chaque champ est envoyé même vide, pour pouvoir l'effacer.

Règles serveur : `OperationCreateSerializer`.

## Ventilation du budget et du temps de travail

Le **mode de ventilation** (`Operation.ventilation_mode`) fixe la forme du tableau de programmation :

| Mode | Budget | Temps de travail (sans case « par poste ») |
|------|--------|------------------|
| `none` — aucune ventilation | un total par année | un seul temps total par année (#759) |
| `by_org` — par organisme | par organisme | par organisme |
| `by_type` — par type de budget | fonctionnement / investissement | un temps par année |
| `by_org_type` | organisme × type de budget | par organisme |
| `by_type_poste` | type de budget, coûts détaillés | par poste (forcé) |
| `by_org_type_poste` | organisme × type de budget, coûts détaillés | par poste (forcé) |

### Les trois réglages

- **Déclinaison par type de coût** (`declinaison_par_type_cout`, #600, ouverte à tous les modes depuis #735) : coût salarial, stage, prestataire, autres coûts. Décochée, le gestionnaire saisit des **enveloppes** qui contiennent déjà tout : y ajouter un coût salarial le doublerait.
- **Déclinaison par type de poste** (`declinaison_par_poste`, #773) : temps saisi par poste. Forcée dans les modes « + type de poste », au choix ailleurs. Les coûts détaillés ne l'imposent pas. Règle : `temps_par_poste()` (back), `tempsParPoste()` / `rhModeFor()` (front).
- **Saisie automatique du coût salarial** (`cout_salarial_auto`) : jours × coût jour du poste.
  - Proposée seulement si les coûts sont détaillés **et** le temps décliné par poste : sans poste, pas de coût jour à multiplier (`salaryOptionAvailable()`).
  - Coûts détaillés sans poste : coût salarial toujours **saisi** (`cout_salarial` / `cout_salarial_invest`).
  - Coûts non détaillés : la question ne se pose pas ; la valeur reste « calculé » pour ne pas basculer ces actions en « saisi » côté serveur (`salaryIsComputed()`, `regles_salaire_prevu()`).

### Règles qui en découlent

- **Sans type de budget** (`none`, `by_org`), ni le budget ni le temps ne distinguent fonctionnement et investissement : saisie, fiche, suivi, exports et Bilan (`has_type_budget()`, `hasTypeBudget()`, `showInvest()`). Le détail des coûts y est rangé côté fonctionnement (#735).
- **Temps total unique** (#759) : en `none` sans case « par poste », les lignes de temps sans cible d'une année fusionnent en une seule, au prévu comme au réalisé. Plus de distinction agent / bénévolat. Règle : `apps/plans/rh_total.py` (`est_temps_total_unique()`), `rhTotalUnique()` côté écran.
- Les modes « + type de poste » ne stockent pas `budget_fonctionnement` / `budget_investissement` : ils se dérivent des composants.
- Des actions anciennes ont `cout_salarial_auto=False` sans l'avoir choisi : la migration 0134 a figé ainsi celles dont le salarial était déjà saisi, pour qu'il ne bascule pas en calcul.

**Source de vérité des calculs** : `frontend/src/app/shared/utils/operation-budget.ts` côté écran, `backend/apps/plans/services_export_finance.py` (`build_action_finance()`) côté exports, Bilan et financeurs. Chaque fonction de l'un a son pendant dans l'autre (`temps_par_poste` / `tempsParPoste`, `regles_salaire_prevu` / `salaryIsComputed`…) : toute règle se corrige des deux côtés.

### Reprise du paramétrage (#641)

À la **création** d'une action, le formulaire reprend le mode et les trois réglages de la **dernière action dont la programmation a été enregistrée** (`GET /api/plans/operations/ventilation-defaults/{plan_id}/`, tri sur `Operation.date_maj_programmation`, #930), et dit sous le choix du mode de quelle action il les reprend. Cette date n'est posée que par une écriture qui porte la programmation (`CHAMPS_PROGRAMMATION`, `serializers_operations.py`) ou par l'import du classeur des actions : lier une action à un indicateur la modifie (`date_maj`) sans en faire la référence. Les actions antérieures à #930 n'ont pas cette date : elles passent après, départagées par `date_maj`. Plan sans action : le paramétrage de la version précédente (plan parent) ; sans rien à reprendre, les valeurs par défaut du modèle. Le choix « Par année » / « Globale sur la période » (`programmation_globale`, #735) est repris aussi (retour du 04/12), mais seulement sur un tableau encore vide : la bascule cumule ou vide des montants. Aucun appel en édition ni en lecture seule.

## Programmation annuelle ou globale (#735)

- **Annuelle** (par défaut) : une ligne `OperationAnnee` par année, avec ses organismes et lignes de temps.
- **Globale** (`Operation.programmation_globale`) : budget et temps saisis une fois pour la période, sur **une** ligne `OperationAnnee` sans année (contrainte `uniq_operation_annee_globale`, exposée en `operation_annee_globale`).
  - ⚠️ Le gestionnaire par défaut `OperationAnnee.objects` (donc `operation.operation_annees` et ses prefetch) **exclut** cette ligne. Pour la lire : `OperationAnnee.tous` ou `operation.annee_globale`. Une copie de plan ou d'action passe par `tous`.
  - Les années gardent leur programmation et leurs organismes, sans montant : le réalisé reste annuel et se compare au **total prévu**.
  - Écran : `prevAnnees(op)` rend les lignes qui portent le prévu ; le formulaire range la « Période » à l'index 0 (`budgetAnnees()`). Passer d'annuel à global cumule, de global à annuel vide : les deux demandent confirmation.
  - Exports : colonne « Période (global) » avant le total (`GLOBAL_YEAR`, `with_global_year()`, `year_label()`).

**La programmation se met à jour en place** (`OperationCreateSerializer._maj_operation_annees`) : ne jamais supprimer puis recréer les `OperationAnnee`, le suivi saisi partirait en cascade. Une suppression qui emporterait du suivi est refusée (409 `porte_du_suivi`, #829).

## Postes et RH

Postes (`Poste`) propres au plan : organisme, coût jour, fonctions, type de poste. Page « Postes / RH / Financeurs ». Un poste qui porte du suivi ou un ajustement annuel ne se supprime pas (409). Une fonction propre au plan portée par un poste ne se supprime pas non plus (409 `element_utilise`) ; elle part avec le plan.

Fonctions du socle en écriture inclusive (#973) : **affichage seul**, la base garde « Conservateur ». La table unique est `apps/plans/fonctions_inclusives.py`, lue par `Fonction.libelle_affiche`, d'où `Poste.libelle`, l'API, les exports et le classeur d'actions. Toute saisie (API, import) passe par `libelle_enregistre()` pour retrouver la fonction du socle. Une fonction propre au plan s'affiche telle que saisie.

## Financeurs (#790)

Montants **facultatifs**.

- `Financeur` : propre au plan, nom + catégorie (`CATEGORIE_FINANCE`) **ou** catégorie libre propre au plan. Même nom + même catégorie = un seul financeur (`Financeur.pour()`), casse comprise, garanti en base par `financeur_unique_plan_nom_categorie` (#838 ; doublons existants renommés « … (2) » par la migration `plans.0162`).
- **Prévu** : `FinanceOperation.id_financeur` + `montant`, **global** sur l'action. `libelle` / `id_categorie` restent une copie du financeur, lue par l'exploration et les exports.
- **Réalisé** : `RealisationFinanceur`, montant **annuel** au suivi ; un financeur non prévu est accepté. Envoyé dans l'upsert du suivi (`financeurs`), qui remplace toute la liste de l'année.
- **Bilan par financeur** : `apps/plans/financeurs.py` (`bilan_financeurs()`), source unique pour l'API (`financeurs_bilan` du détail de l'action) et les exports. Le budget comparé est celui des exports (`budget_prevu()` → `build_action_finance()`). Alerte `ecart_budget` si la somme diffère du budget prévu, jamais bloquante.
- Copie de plan ou d'action : rattachée aux financeurs du plan cible. Ni l'exploration (élagué) ni la fiche publique ne montrent budget et financement.
- API : `/api/plans/financeurs/` (+ `by-plan/{id}/`), mêmes droits que les postes.

## Enregistrer sans valider (#251)

« Enregistrer » sauve sans les contrôles d'obligation et reste sur le formulaire. En création, l'URL passe silencieusement sur `/operations/{id}/modifier` pour que la suite soit en `PATCH`. « Valider » applique toutes les règles puis quitte le formulaire (`saveDraft()`, `buildPayload()`, `submitToApi()`).

## Où dans le code

| Sujet | Fichier |
|-------|---------|
| Modèles | `apps/plans/models_operations.py` (`Operation`, `OperationAnnee`, `Financeur`…) |
| Écriture d'une action | `apps/plans/serializers_operations.py` (`OperationCreateSerializer`) |
| Calculs prévu / réalisé | `apps/plans/services_export_finance.py`, `shared/utils/operation-budget.ts` |
| Temps total unique | `apps/plans/rh_total.py` |
| Financeurs | `apps/plans/financeurs.py` |
| Formulaire | `features/plans/enjeux/operation-form/` |

## API

- `GET/POST /api/plans/operations/`, `PATCH /api/plans/operations/{id}/`
- `GET /api/plans/operations/ventilation-defaults/{plan_id}/`
- `POST /api/plans/operations/{id}/actualiser-type/` : voir [20. Référentiels](20-referentiels.md)
- Exports d'une action : voir [19. Exports et imports](19-exports-imports.md)

Référence complète : page API « Actions et suivi » du site de documentation.

## Tests

- `tests/apps/plans/test_programmation_globale.py`, `test_temps_total_unique.py`, `test_fiche_action_ventilation.py`
- `tests/integration/test_types_action_complementaires.py`, `test_suivi_inventaire_action_croise.py`, `test_api_financeurs.py`
- `tests/integrite/test_aller_retour.py` (aller-retour sans perte), `test_suppression_suivi.py`
- Cohérence du jeu d'essai avec ces règles : `tests/apps/core/test_seed_coherence_ventilation.py` (voir [13. Données de test](13-seeders.md))
- E2E : `e2e/tests/features/operations.spec.ts`, `suivi-inventaire-croise.spec.ts`

## Page d'aide liée

Notice référent, [§ 4.8 Les actions de gestion](../../documentation/docs/referent/actions.md) ; postes : [§ 4.3.1](../../documentation/docs/referent/parametrage.md#431-les-postes-ressources-humaines).

---

← [Arborescence d'un plan de gestion](16-arborescence.md) | [Index](../FONCTIONNALITES.md) | [Suivi des actions, Bilan et planification annuelle](18-suivi.md) →
