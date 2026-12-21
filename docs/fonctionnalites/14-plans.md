# 14. Plans de gestion

Cycle de vie, versions et rangs, verrouillage, lecture et création d'un plan de gestion. Les droits sont décrits une seule fois, dans [23. Rôles et droits](23-droits.md) ; le contenu du plan dans [16. Arborescence](16-arborescence.md) ; le suivi dans [18. Suivi](18-suivi.md).

## En bref

- Un plan de gestion couvre **au moins un site** (`CorSitePg`, le premier par `rang` est le site principal, `get_principal_site()`).
- Il a un **rang** (1er, 2e… plan de gestion du site) et une **version** dans ce rang. Les versions d'un même plan sont reliées par `plan_parent`.
- **Seul le brouillon (`draft`) se modifie** (#248). Pour changer un plan validé : le repasser en brouillon (s'il n'a pas de version ultérieure) ou en créer une nouvelle version.
- Une nouvelle version **copie tout** le plan (métadonnées et contenu, #377), en une transaction (#830). Au même rang, le suivi passe d'une version à l'autre à la validation (#803).
- Voir le plan, c'est voir tout son contenu (#610). Un plan validé s'ouvre aussi, sans données sensibles, à tout utilisateur connecté depuis l'exploration (#683).

## Statuts et attributs

Le statut (`PlanGestion.statut`) prend **quatre valeurs** :

| Statut | Libellé | Sens |
|--------|---------|------|
| `draft` | Brouillon | Seul statut modifiable |
| `valide` | Validé | Première version validée d'un rang |
| `modifie` | Modifié | Version validée qui succède à une version validée **du même rang** (#275) |
| `archive` | Terminé | Inactif, gardé pour l'historique |

Constantes du modèle : `VALIDATED_STATUSES` (`valide`, `modifie`, `archive` : le plan a été validé), `EXTENDABLE_STATUSES` (`valide`, `modifie` : prolongation, révision), `DRAFTABLE_PARENT_STATUSES` (`valide`, `modifie`, `archive` : peut recevoir un brouillon enfant).

Des **attributs** s'ajoutent au statut. Aucun ne le change, aucun ne débloque l'édition :

| Attribut | Sens | Helper |
|----------|------|--------|
| `annees_extension` (0, 1, 2) | Plan prolongé (#250). Fin effective : `annee_fin_effective` | `is_extended()` |
| `en_revision` + `next_rang_plan` | Le plan du rang suivant est en préparation (#278), avant ou après `annee_fin` | `is_in_revision()` |
| `is_mi_parcours` | Cette version est l'évaluation à mi-parcours. **Une seule par chaîne** (#276) | `is_mid_term()`, `chain_has_mi_parcours()` |
| Dates `date_avis_csrpn`, `date_validation_comite`, `date_arrete_pref`, `numero_arrete_pref` | Validations administratives (#347), voir plus bas | — |
| `suivi_poursuivi_dans` | Le suivi de cette version se poursuit dans une version plus récente du même rang (#803) | — |

Le libellé de l'extension dépend du type de site principal : « Prolongé » (RNN, RNR), « En renouvellement » (PNR), « Étendu » (ENS) — `getExtensionBadgeKey()` (`shared/utils/plan-status.utils.ts`, #281).

### Transitions (`POST …/change-status/`)

| De | Vers | Règle |
|----|------|-------|
| `draft` | `valide` | Routé vers `modifie` si `is_modification()` (parent validé **et** de même rang). Refusé si un plan plus ancien de la chaîne est encore en brouillon : pas de validation en cascade |
| `valide`, `modifie` | `draft` | Seulement sur la **feuille** de la chaîne (aucune version enfant) |
| `valide`, `modifie` | `archive` | — |
| `archive` | `valide` | Réactivation |

- `is_mi_parcours` n'est accepté qu'à la validation d'un brouillon enfant d'un plan validé ; refusé (400) si la chaîne a déjà sa mi-parcours.
- À la validation (`draft → valide/modifie`), `transferer_suivi()` déplace le suivi des versions antérieures du même rang ; la réponse le résume dans `suivi_repris`.
- Les validations administratives ne sont ni effacées ni exigées par un changement de statut.
- Chaque geste du cycle de vie est journalisé (#837).

### À l'écran (`plan-detail`)

Les boutons du cycle de vie sont dans la barre d'actions de la page du plan, affichés si `canManageLifecycle()` (= `peut_gerer` renvoyé par le serveur, règle `user_can_manage_plan`) :

| Statut | Boutons |
|--------|---------|
| Brouillon | Valider |
| Validé / modifié | Remettre en brouillon (sans version enfant), Lancer l'évaluation à mi-parcours, Lancer / arrêter la révision, Prolonger (`peut_etre_etendu`), Retirer la prolongation, Archiver |
| Archivé | Réactiver |

- **Remettre en brouillon** ouvre d'abord `ToDraftChoiceDialogComponent` (#436), qui recommande de créer une nouvelle version plutôt que de rouvrir la version validée.
- **Valider** un brouillon enfant d'un plan validé : `MiParcoursPromptDialogComponent` demande s'il s'agit de la mi-parcours, sauf si le brouillon l'est déjà, est une version prolongée, ou si la chaîne a déjà sa mi-parcours (`shouldPromptMiParcours()`).
- **Après la validation**, `ArchivePreviousPlanDialogComponent` (#246) propose d'archiver la version précédente : `findPreviousValidatedPlan()` retient, dans `version_chain`, le plan au statut `valide` le plus récent **avant** le plan courant (rang puis version, #395). Un plan `modifie` n'est pas proposé.
- La colonne latérale montre la chaîne (`PlanVersionTimelineComponent`) : un accordéon par rang, du plus récent au plus ancien, le rang du plan consulté ouvert. Masquée tant que la chaîne n'a qu'un plan.

## Versions et rangs

### Principes

- **Rang** = un plan de gestion distinct (1er, 2e…). **Version** = itération d'un même plan au sein d'un rang. La version est un entier qui **repart à 1 à chaque rang** : `get_next_version()` = max des versions du même rang + 1 ; `get_first_version_for_next_rang()` = `'1'` (#279).
- `id_type_document` (nomenclature) : `PLAN_INITIAL`, `EVAL_MI_PARCOURS`, `PLAN_REVISE`.
- `version_chain` (détail du plan, `get_version_chain()`) : toute la chaîne depuis la racine, triée par rang puis version.
- **Un seul brouillon enfant par plan** (`has_draft_child()`), seulement sur un plan déjà validé, et seulement sur la **dernière version de son rang** (`est_remplacee()`, #939 : partir d'une version remplacée dédoublait la chaîne et laissait le suivi sur la version intermédiaire) — le tout dans `can_have_new_draft_child()`, exposé en `can_create_modification`. Ces deux règles s'appliquent aux gestes ci-dessous ; le rattachement manuel à la création (`plan_parent_id`) ne les vérifie pas. Le contrôle du brouillon enfant est refait **sous verrou du plan parent** dans la transaction de création (`PlanDuplicationService.verrouiller_parent()`, #838) ; celui du mi-parcours unique, sous verrou de la tête de chaîne (`change_status`). Un seul organisme rédacteur principal par plan : contrainte `redacteur_principal_unique`.

### Créer une version

| Geste | Endpoint | Ce qui est créé |
|-------|----------|-----------------|
| Nouvelle version | `POST …/duplicate/` | Brouillon enfant, même rang, nom « [En cours d'élaboration] … ». Options : sites, référents, fichiers (non par défaut), enjeux, sous-éléments (`PlanDuplicateOptionsSerializer`) |
| Évaluation à mi-parcours | `POST …/create-evaluation/` | Brouillon `EVAL_MI_PARCOURS`, même rang, **marqué mi-parcours dès sa création** si la chaîne n'en a pas (#349) |
| Prolongation | `POST …/extend-duration/` (`years` 1 ou 2) | Brouillon de version étendue, même rang, `annees_extension` cumulé (2 ans au plus, #250) |
| Rang suivant | `POST …/create-next-rang/` | Brouillon `PLAN_REVISE`, rang + 1, version 1, période par défaut `annee_fin + 1 → annee_fin + 10` |

Conditions communes : plan source dans `DRAFTABLE_PARENT_STATUSES` (`EXTENDABLE_STATUSES` pour la prolongation), sans brouillon enfant, et non remplacé au même rang (`est_remplacee()`, 400 `MESSAGE_VERSION_REMPLACEE`, #939 ; un enfant de rang suivant ne remplace pas). La prolongation demande aussi `annee_fin` renseignée et l'année courante dans `[échéance effective − 1, échéance effective + 2]` ; `peut_etre_etendu` reflète ces règles. Une prolongation d'un an se reconduit d'un an depuis la version étendue validée.

L'écran « Lancer l'évaluation à mi-parcours » (`StartMiParcoursDialogComponent`) crée le brouillon ou ouvre un brouillon existant ; le bouton n'apparaît que sur un plan `valide` / `modifie` sans mi-parcours dans la chaîne ni brouillon enfant, et qui n'est pas remplacé (`canStartMiParcours`, qui lit `can_create_modification`).

`remove-extension` (ancien geste) remet `annees_extension` à 0 sur le plan lui-même. `start-revision` (`next_rang_plan_id` facultatif, plan que l'on peut écrire) et `end-revision` posent ou retirent `en_revision` sans toucher au statut.

### Ce que la copie emporte (#377)

- **Toutes les métadonnées** du plan, validations administratives comprises (`build_version_plan()`). Ne sont pas repris : le statut (→ `draft`), `uuid_plan` (nouveau tirage, #645), les champs additionnels « non repris » (#126), la géométrie (recalculée), `is_mi_parcours`, `en_revision`, `next_rang_plan`, `annees_extension` (sauf surcharge par le geste).
- **Tout le contenu** : enjeux et leurs liens, hiérarchie complète, indicateurs, métriques et blocs de score, postes, suivis / inventaires, actions re-reliées aux copies (`copy_content()`).
- **Jamais** les données empiriques : mesures, réalisations. Au même rang, elles suivent le plan à la validation (ci-dessous).
- Chaque action, indicateur, métrique et poste copié pointe sur son original (`origine`). Le clone générique `_dup()` remet `origine` et `suivi_poursuivi_dans` à `None` : seule la copie d'une version pose `origine`. Une action copiée dans le même plan (`ElementCopyService`) part donc sans lien.
- Les **partages #585** suivent la copie (#942) : un résultat attendu sous plusieurs OO, un indicateur sous plusieurs niveaux d'exigence ou résultats attendus restent partagés entre les copies, avec l'ordre propre à chaque parent (`_copy_enjeux()` repose `CorRaOo`, `CorIndicateurNe`, `CorIndicateurRa` ; l'enregistrement n'a créé que le lien au porteur). Comme les liens facteur ↔ enjeu et OO ↔ pression (#552).
- Même règle pour la **série** d'un indicateur ou d'une métrique (`uuid_serie`) : reprise par la copie d'une version ou d'un rang, nouvelle pour une copie dans le plan. Rôle : [18. Suivi › Évolutions prévues](18-suivi.md#évolutions-prévues). Un suivi copié tire son propre `uuid_suivi`.
- Le créateur de la version en devient référent, sauf super admin et rédacteur principal (#736).

Deux chemins dans `PlanDuplicationService` (`apps/plans/services.py`), tous deux atomiques :
- `creer_version()` — prolongation, rang suivant, évaluation : plan, sites, référents, **membres** et contenu en **tout ou rien** (#830) ;
- `duplicate_plan()` — « Nouvelle version », avec ses options ; copie les référents, pas les autres membres.

### Le suivi suit la version au même rang (#803)

Une nouvelle version au même rang est le même plan qui continue : son suivi ne vit qu'à un endroit.

- Pendant la rédaction du brouillon, le suivi reste sur la version en vigueur et s'y saisit. Le détail du brouillon la désigne (`suivi_en_vigueur_dans`, `porteur_pendant_le_brouillon()`) ; le serveur refuse toute saisie de suivi sur le brouillon (`assert_suivi_access()`). Ses pages Suivis affichent en lecture seule le suivi de la version en vigueur, avec ses actions et ses indicateurs (`chargerPlansDuSuivi()`, `frontend/…/suivis/suivi-en-vigueur.ts`), sous `SuiviPoursuiviBannerComponent` en mode `brouillon`. Sans cela, elles montraient les actions copiées, vides, comme si le suivi avait été perdu.
- À la validation, `transferer_suivi()` **déplace** (sans copier) le suivi des versions antérieures du même rang ; elles sont marquées `suivi_poursuivi_dans` (toujours la version qui porte le suivi). Leur suivi n'est plus saisissable, même par un super admin, et leurs pages Suivis affichent `SuiviPoursuiviBannerComponent`.
- Correspondance par `origine`. Une action supprimée garde son suivi sur l'ancienne version ; une action ajoutée part vide ; une année déjà saisie sur la nouvelle version prime. Un poste supprimé dans la nouvelle version y est recréé (`_poste_cible()`, comme `_financeur_cible()`) : son temps réalisé garde un coût (#834).
- Une version qui porte du suivi sans aucun objet apparié n'est pas marquée `suivi_poursuivi_dans` (`porte_du_suivi()`, #834) : son suivi reste saisissable.
- Supprimer une version : `rendre_suivi()` (appelé par `destroy` et `delete-version`) rattache d'abord les copies de ses objets à leurs originaux (`reporter_origines()`, `origine` étant en `SET_NULL`), puis rend le suivi qu'elle porte à la précédente.
- Une version repassée en brouillon rend le suivi qu'elle porte à la version précédente du rang (`rendre_suivi(…, suppression=False)`, appelé par `change-status`) : un brouillon ne porte jamais le suivi de son rang. La migration `plans.0174` a rendu celui des brouillons qui le gardaient.
- Un nouveau rang ne reprend rien.

Règles dans `apps/plans/suivi_version.py` (paramétrable par modèles, pour la migration de rattrapage `plans.0153` qui apparie les anciennes versions par code et libellé). Ce que le suivi contient : [18. Suivi](18-suivi.md).

### Supprimer une version (`POST …/delete-version/`, #348)

- Depuis la page « Paramètres du plan de gestion » (`/plans/:slug/parametres`, `PlanSettingsComponent`, sous-entrée de « Vue d'ensemble » visible des gestionnaires). On ne supprime que la version affichée ; la page sert aussi aux imports ([19. Exports et imports](19-exports-imports.md)).
- **Seul un brouillon se supprime** ; une version validée ou archivée s'archive. Exception : le super admin (409 `version_non_brouillon` sinon). Même règle à l'écran (`canDeleteVersion`). Les actions du plan partent avec lui (#941) : une action tient au plan par ses métriques (plusieurs-à-plusieurs), la cascade n'emporterait que la liaison ; le signal `supprimer_les_actions_du_plan` (`signals.py`, `pre_delete`) les supprime d'abord, sauf celles qu'un autre plan porte encore (`actions_propres_au_plan()`).
- Efface le plan et tout son contenu (cascade), pas les sites, comptes ni organismes liés. Les enfants sont rattachés au parent du plan supprimé, puis les versions sont renumérotées par rang (`renumber_versions_per_rang()`). Les acteurs du plan sont notifiés.
- `DELETE /api/plans/plans/{id}/` suit la règle de verrou commune : brouillon seulement, pour tous.

## Validations administratives (CSRPN)

Les anciens statuts `avis_csrpn`, `comite_consultatif` et `arrete_pref` **n'existent plus** : le circuit est devenu un attribut (`validation_step`, #277), puis des validations **indépendantes** (#347).

- `POST …/admin-validation/` : `key` (`avis_csrpn`, `comite_consultatif`, `arrete_pref`), `date` (`null` efface), `numero_arrete_pref` pour l'arrêté. Dans n'importe quel ordre, **quel que soit le statut** du plan.
- Réservé aux réserves naturelles (RNN, RNR, RNC, `is_reserve_naturelle()`, #406) ; l'arrêté préfectoral aux seules RNN (`is_rnn()`). Effacer reste toujours permis.
- `validation_step` est tenu à jour pour compatibilité (étape la plus avancée renseignée) et ne pilote plus l'écran.
- À l'écran : panneau des validations administratives de `plan-detail` (`adminValidations`, `openAdminValidationDialog()`), saisie par `CsrpnStepDialogComponent`.
- `POST …/csrpn-step/` (circuit ordonné) existe encore mais est **déprécié** et n'est plus appelé par l'interface. C'est le seul geste qui notifie les référents (`notify_csrpn_transition`).

## Verrouillage et suppressions

### Verrou hors brouillon (#248)

`CanModifyOnlyDraftPlan` (`apps/plans/permissions.py`) refuse toute écriture (403) quand le plan visé n'est pas en `draft`, quel que soit le rôle (`EDITABLE_STATUSES = {"draft"}`).

- **Objet modifié** : le plan est retrouvé par `get_plan_de_gestion()`, méthode que porte chaque modèle de contenu.
- **Création** : le ViewSet expose `get_plan_for_payload(data)` ; à défaut, `DraftPlanRequiredMixin` contrôle dans `perform_create/update/destroy`.
- **Plan d'arrivée** : chaque plan désigné par les clés reçues (`id_pg`, `id_olt`, `pression_ids`…, `plans_vises()` d'`apps/plans/ecriture.py`) doit aussi être un brouillon.
- **Actions exemptées** : `EXEMPT_ACTIONS` — cycle de vie et versions, associations sites et utilisateurs, exports en POST, `actualiser_type` (#751), consultations `by_*`.
- Une `@action` qui déclare ses propres `permission_classes` remplace celles du ViewSet et n'a donc plus le verrou : c'est voulu pour les gestes du cycle de vie (`change-status`, `delete-version`…), à reposer pour toute autre écriture.

Verrouillés : `PlanGestionViewSet`, enjeux, facteurs, pressions, OLT, NE, OO, RA, indicateurs, métriques, actions, suivis / inventaires, documents d'un enjeu (`CorEnjeuFichierViewSet`). **Non verrouillés**, parce qu'ils se saisissent pendant la vie du plan : documents du plan (`CorPgFichierViewSet`, #713), mesures (`MesureViewSet`), réalisations et autres données de suivi ; responsabilités (rattachées à un site).

À l'écran : `canEditPlan()` (dans `plan-detail` et `enjeux-list`) exige `isPlanDraft()` ; `canManageLifecycle()` ne l'exige pas. Les deux partent de `peut_gerer`, jamais du rôle seul. `enjeux/by-plan/` renvoie `plan_statut`. Bannière `.lock-banner` hors brouillon (`plans.lifecycle.lockedBanner.*`, style dans `_components.scss`).

### Suppression qui emporterait du suivi (#829)

Un plan repassé en brouillon redevient modifiable alors qu'il porte le suivi. `SuppressionSansPerteDeSuiviMixin` (`apps/plans/suivi_porte.py`) refuse donc, en **409 `porte_du_suivi`**, la suppression d'un élément de l'arborescence dont la cascade emporterait du suivi réalisé (réalisations, niveau global forcé, mesures, scores ou évaluation forcés d'un indicateur). Ce qui partirait est lu par le `Collector` de Django ; la réponse liste les éléments (`elements` : `type`, `libelle`, `suivi`, `ou`) et donne `statut_plan`. Sur un brouillon (#901), le suivi ne s'efface pas depuis l'écran : `ou` est vide et `detail` propose une nouvelle version du plan au lieu de « effacez d'abord ». Le prévu (programmation, ajustements annuels) part avec l'action.

- Appliqué aux ViewSets enjeu, facteur, pression, OLT, NE, OO, RA, indicateur, métrique, action, et aux `unlink` qui suppriment le dernier rattachement (`refuser_si_suivi()`).
- **Le refus se confirme (#919)** : sur un brouillon, la réponse porte `confirmation` (`effacer_suivi`) ; renvoyée avec `?effacer_suivi=1`, la suppression part avec son suivi, tracée au journal du plan. Détail : [16. Arborescence › Supprimer](16-arborescence.md#supprimer).
- À l'écran : `suiviEmporteInterceptor` demande la confirmation et rejoue la requête ; `ouvrirSiSuppressionRefusee(dialog, err)` (`shared/components/modals/suppression-refusee-dialog/`) affiche un refus qui ne se confirme pas.
- La suppression du plan lui-même n'y passe pas : elle relève du verrou brouillon et de `rendre_suivi()`. Ce que `rendre_suivi()` n'a rendu à aucune version (suivi saisi sur un brouillon, version détachée de sa chaîne) refuse la suppression en 409 `porte_du_suivi` tant qu'elle n'est pas confirmée (`?effacer_suivi=1`, #940 : `refuser_suppression_plan_si_suivi()`, appelé par `destroy` et `delete-version` dans la transaction, après `rendre_suivi()`).

### Changer les dates d'un plan qui a des actions (#954)

La programmation est rangée par année (`OperationAnnee`) : changer `annee_debut` / `annee_fin` ne la touchait pas, et l'ancienne première année restait dans la fiche action. Règles (`apps/plans/dates_plan.py`), contrôlées dans `perform_update` avant l'enregistrement et appliquées dans la même transaction :

- **Choix** `programmation_dates` dans le corps de la modification : `decaler` (toute la programmation annuelle suit le décalage de la **première** année ; années ajoutées en fin laissées vides ; `annee_min` / `annee_max` de l'action décalés) ou `conserver`. Exigé (400) seulement si la première année change et qu'une action porte une programmation **saisie** (`programmation_saisie()` : une case laissée vide par la fiche action n'en est pas une) ; sinon `conserver`.
- Dans les deux cas, une année de programmation qui tombe hors des nouvelles dates (prolongation comprise) est effacée, avec ses lignes par organisme et par poste. Le serveur ne redemande pas : l'écran l'a dit avant. La ligne de programmation globale (#735) n'est jamais touchée.
- **Le suivi ne se déplace pas.** Celui des années touchées est effacé, seulement avec `?effacer_suivi=1` (sinon 409 `dates_effacent_suivi`, liste `elements` au format #829, sans clé `confirmation` : l'intercepteur #919 ne s'en mêle pas). Avec décalage : réalisé et planification annuelle de toutes les actions, mesures et scores d'indicateurs des anciennes années du plan. Sans décalage : réalisé des années effacées, planification annuelle dont l'année (ou le report) sort du plan, mesures et scores des années qui sortent. Une mesure prise hors des anciennes dates (état initial) reste. Qui ne peut pas saisir le suivi du plan (rédacteur externe) ne peut pas l'effacer ainsi (409, liste vide).
- Journal du plan : dates avant / après, choix, programmation et suivi effacés.
- **Aperçu** : `GET …/plans/{id}/apercu-dates/?debut=&fin=` rend `choix_requis` et, par choix, `decalage`, `programmation_perdue`, `suivi` (vide et `suivi_masque` pour qui ne lit pas le suivi). Paramètres `debut` / `fin`, pas `annee_debut` / `annee_fin` : filtres de la liste, que `get_object()` appliquerait.
- À l'écran : le formulaire du plan (`plan-form-modal`) demande l'aperçu quand les dates changent ; s'il y a un choix ou une perte, `plan-dates-dialog` (rien de coché d'avance ; suivi effacé : case « Je comprends… » puis « Êtes-vous sûr ? »).

### Fichiers des documents (#833)

`apps/plans/fichiers_documents.py` est seul à toucher aux fichiers de `CorPgFichier` / `CorEnjeuFichier` : chemin relatif à `MEDIA_ROOT` ou absolu (anciennes lignes, jeu d'essai) résolu par `chemin_absolu()`. La duplication « avec les fichiers » copie par le stockage (`copier()`, nom unique : deux homonymes restent distincts). Supprimer un document, un enjeu ou un plan supprime ses fichiers **après le commit** (signal `post_delete`, `supprimer_apres_commit()`), sauf un fichier encore désigné par une autre ligne ou hors de `MEDIA_ROOT`. La tâche nocturne `plans.ramasser_fichiers_orphelins` (0 h 15, avant la sauvegarde) supprime les fichiers sans ligne de plus d'un jour : dépôt ou copie d'une transaction annulée, fichiers antérieurs. Les tests écrivent leurs médias dans un dossier temporaire (`medias_de_test`, `conftest.py`).

## Lecture

Le détail des droits est dans [23. Rôles et droits](23-droits.md). Côté plan :

- **Périmètre** : `plan_scope_q()`, `scope_by_plan()`, `user_can_access_plan()` (`apps/plans/access.py`). Tous les `get_queryset()` de l'arborescence y passent. `PlanGestionViewSet._q_lecture()` en est le pendant pour le plan lui-même ; super admin et rédacteur principal sortent **avant** (accès global).
- **Lecture seule pour tout utilisateur lié** (#610) : membre `CorRolePlan`, rattaché à un site du plan, membre d'un organisme gestionnaire — pas d'un organisme rédacteur (#714). `IsReferentOrReadOnly` ouvre les lectures, l'écriture passe par `user_can_write_plan()`. L'ancien filtre `Q(id_pg__statut='valide')`, qui ouvrait tout plan validé à n'importe quel compte, a été retiré.
- **Lecture d'exploration** (#683) : un plan de `VALIDATED_STATUSES` s'ouvre à tout connecté, sur les seules actions listées dans `actions_exploration` (pour le plan : `retrieve`, `by_slug`, `mindmap`, `mindmap_inverse`, `geojson`), réponse élaguée des clés sensibles et marquée `acces_exploration`. À l'écran, `accesExploration` coupe tous les droits (`canManageLifecycle()` faux). Mécanisme : `apps/plans/exploration.py`, voir [12. Exploration](12-exploration.md).
- **Suivis** (#740) : consultables par les utilisateurs liés, saisissables par les référents et gestionnaires (`suivi_scope_q(user, lecture=…)`), jamais par le rédacteur externe. Le détail du plan expose `peut_voir_suivis`, `peut_saisir_suivis`, `peut_exporter`.

## Création

### Règles serveur

- `POST /api/plans/plans/` : `CanCreatePlan` (admin organisme et au-dessus sur tout site ; un utilisateur rattaché à un site, sur ses seuls sites ; jamais le rédacteur externe). Au moins un site (`sites_ids`), nom unique.
- `perform_create` est atomique. Le créateur devient référent, sauf super admin et rédacteur principal (#736).
- **Rattachement au rang précédent** : `plan_parent_id` facultatif, posé seulement si `_is_valid_rang_parent()` (rang strictement inférieur, au moins un site en commun) et si le créateur peut écrire dans ce parent. Le statut du parent n'est pas contraint : un parent en brouillon est accepté, pour éviter les doublons. Sinon le lien est ignoré.
- En modification, `plan_parent_id` établit ou remplace le lien (mêmes contrôles, plus `_would_create_cycle()`), `null` le retire (#506). Absent : inchangé.

### À l'écran (`/plans/nouveau`, `PlanCreateComponent`)

- À chaque sélection de sites, `GET /api/plans/plans/for-sites/?site_ids=…` charge les plans de ces sites, **tous statuts**, groupés par site et triés par rang, dans les limites du périmètre de l'utilisateur (`existingPlansBySite`).
- Bloc dépliable : les plans existants par site et par rang.
- Avertissement non bloquant si un plan du rang saisi existe déjà (`sameRangConflicts()`).
- Case « Rattacher ce plan à la suite de … », cochée par défaut (`linkToParentEnabled`) : parent proposé par `suggestedParent()` — rang le plus élevé sous le rang saisi, plan validé préféré à un brouillon, puis version la plus haute.
- Un site créé depuis le formulaire peut être lié tout de suite, même en attente de validation (voir « Sites » ci-dessous).

## Sites, utilisateurs et rédacteurs

### Sites du plan

| Geste | Endpoint | Qui |
|-------|----------|-----|
| Ajouter un site | `POST /api/plans/plans/{id}/assign_site/` | Qui peut écrire dans le plan **et** gère le site (sinon 403 `lien_a_demander`) |
| Retirer un site | `DELETE …/remove_site/` | Qui peut écrire dans le plan |
| Remplacer un site | `POST …/replace_site/` (`old_site_id`, `new_site_id`) | Qui peut écrire dans le plan **et** gère le nouveau site |
| Demander un lien | `POST /api/validations/request_plan_site_link/` | Référent ou membre du plan ou du site, admin organisme |

La demande est approuvée d'office pour le super admin, le rédacteur principal, l'admin organisme dans son périmètre, ou qui est à la fois référent du plan et gestionnaire du site ; sinon elle part en validation. Circuit et validateurs : [03. Validations](03-validations.md). Les demandes en attente s'affichent sous la liste des sites (« Sites en attente de validation »).

Un site rejeté par un administrateur déclenche `notify_plans_need_reassignment()` (admins de l'organisme, référents des plans concernés, super admins) : le plan doit être rattaché à un autre site.

### Membres et référents

- `CorRolePlan` (`general.cor_role_plan`) lie un utilisateur au plan, `referent` vrai ou faux. `PlanGestion.referents` et `CorRolePlan(referent=True)` sont tenus ensemble par signaux (#789) : retirer le rôle garde la ligne membre, supprimer la ligne retire le rôle.
- Gestes : `assign_referent`, `remove_referent`, `assign_member`, `remove_member`, `assign-redacteur-externe` (#714), `redacteurs-externes` (#737), `utilisateurs-gestionnaires` (#900 : comptes actifs des organismes gestionnaires des sites du plan, pour qu'un référent non administrateur trouve ses collègues ; organisme et rôle affichés sous chaque proposition). Modale `LinkPlanReferentModalComponent`.
- Un nouveau membre est signalé aux référents du plan (`notify_plan_referents_new_member`) ; un nouveau référent reçoit `user_associated_plan`.

### Rédacteurs et relecteurs

- `redacteurs` / `relecteurs` : liste JSON mêlant comptes (`type: user`, `user_id`) et noms libres (`type: text`), saisie par puces avec autocomplétion.
- Organismes rédacteurs : `organismes_redacteurs_ids` + `organisme_redacteur_principal_id` (#739) ; rattacher un rédacteur externe ajoute son organisme en secondaire (`apps/plans/redacteurs.py`). Être organisme rédacteur n'ouvre aucun droit (#714).

## Liste des plans (`/plans`)

- `PlansListComponent` : « Mes plans », plans en attente d'accès, plans à demander. Le sélecteur de périmètre (`ViewScopeToggleComponent` : mes plans, mon organisme, tous) dépend du rôle.
- Statut d'accès de chaque plan : `granted`, `pending`, `rejected`, `none`. Un plan de l'organisme sans lien s'ouvre en lecture seule (#712).
- Depuis la page d'un site : « Lier un plan » (`LinkPlanToSiteDialogComponent`, passe par `request_plan_site_link`) et « Demander l'accès à un plan » (`AccessRequestDialogComponent`).

## Où dans le code

| Sujet | Backend (`backend/apps/plans/`) | Frontend (`frontend/src/app/`) |
|-------|---------------------------------|--------------------------------|
| Modèle, statuts, chaîne | `models.py` (`PlanGestion`, `get_version_chain()`, `is_modification()`, `get_next_version()`) | `core/models/admin.model.ts` (`PlanVersionChainItem`) |
| Cycle de vie | `views.py` : `change_status`, `admin_validation`, `csrpn_step`, `extend_duration`, `remove_extension`, `start_revision`, `end_revision`, `duplicate`, `create_evaluation`, `create_next_rang`, `delete_version` | `features/plans/plan-detail.component.*`, `core/services/admin.service.ts` |
| Copie de version | `services.py` (`PlanDuplicationService`) | `features/plans/plan-duplicate.component.*`, `shared/components/modals/duplicate-plan-dialog/` |
| Suivi entre versions | `suivi_version.py` | `features/plans/suivis/suivi-poursuivi-banner/` |
| Verrou, création | `permissions.py` (`CanModifyOnlyDraftPlan`, `CanCreatePlan`, `IsReferentOrReadOnly`, `PeutEcrireLePlan`), `ecriture.py` | `canEditPlan()`, `.lock-banner` |
| Suppressions | `suivi_porte.py` | `shared/components/modals/suppression-refusee-dialog/` |
| Changement de dates (#954) | `dates_plan.py`, `views.py` (`perform_update`, `apercu_dates`) | `shared/components/modals/plan-dates-dialog/`, `plan-form-modal` |
| Lecture | `access.py`, `exploration.py` | `accesExploration` |
| Création | `views.py` (`perform_create`, `_is_valid_rang_parent`, `for_sites`) | `features/plans/plan-create.component.*` |
| Paramètres | — | `features/plans/plan-settings.component.*` |
| Modales du cycle de vie | — | `shared/components/modals/` : `to-draft-choice-dialog`, `mi-parcours-prompt-dialog`, `start-mi-parcours-dialog`, `extend-duration-dialog`, `start-revision-dialog`, `csrpn-step-dialog`, `archive-previous-plan-dialog`, `status-change-dialog` ; `shared/components/plan-version-timeline/` |

Traductions : `modals.planDates.*` (#954), `plans.lifecycle.*`, `plans.adminValidations.*`, `plans.settings.*`, `plans.duplicate.*`, `modals.planForm.versionChain.*`.

## Tests

- Cycle de vie : `backend/tests/apps/plans/test_views.py` (`TestPlanGestionChangeStatus`, `TestPlanGestionExtendDuration`, `TestPlanGestionCreateEvaluation`), `test_historique_cycle_de_vie.py` (#837), `tests/integration/test_plan_prolongation_annees.py`.
- Copie : `tests/apps/plans/test_duplication.py`, `tests/integrite/test_creation_version.py` (#830).
- Suivi entre versions : `tests/integrite/test_suivi_version.py`.
- Suppressions : `tests/integrite/test_suppressions.py` (version validée), `test_suppression_suivi.py` (#829).
- Changement de dates : `tests/apps/plans/test_dates_plan_954.py`, `plan-dates-dialog.component.spec.ts`, `plan-form-modal.component.spec.ts` (#954).
- Droits et lecture : `tests/integrite/test_droits_ecriture.py`, `tests/integration/test_api_plan_read_access.py`, `tests/apps/plans/test_lecture_exploration.py`.
- Création et rangs : `tests/integration/test_api_plans.py` (`TestPlansForSitesEndpoint`, `TestPlansAutoLinkParent`, `TestPlansUpdateParentLink`), `plan-create.component.spec.ts`.
- E2E : `frontend/e2e/tests/features/plan-edit-lock.spec.ts`, `plan-archive-prompt.spec.ts`, `plan-create.spec.ts`, `plan-views.spec.ts`, `plans-list.spec.ts`.

## Pages d'aide liées

Notice référent : [§ 4.4 Cycle de vie](../../documentation/docs/referent/cycle-de-vie.md), [Créer un plan](../../documentation/docs/referent/creer-plan.md), [Paramétrage](../../documentation/docs/referent/parametrage.md).

---

← [Données de test (Seeders)](13-seeders.md) | [Index](../FONCTIONNALITES.md) | [Import en masse de sites](15-import-masse.md) →
