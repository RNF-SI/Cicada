# 21. Exploration fédérée et hub

## En bref

- CICADA tourne en **plusieurs instances** (RNF, un CEN, une DREAL…), chacune avec sa base. Le **hub** — projet Django distinct, dans [`hub/`](../../hub/README.md), API seule sans interface — agrège leurs index pour que l'exploration des données soit transverse (#636).
- L'instance **dépose l'état complet** de son index ; le hub purge ce qui n'y est plus. Le navigateur ne parle jamais au hub.
- Rien n'est identifiant entre instances : un plan se désigne par `instance:slug`, et chaque résultat dit de quelle structure il vient.
- Publier est un **engagement de la structure** (`federation_partage`, faux par défaut) ; qui ne partage plus ne lit plus.
- Budget, financement, RH, mesures, réalisations, auteurs et champs additionnels ne sortent jamais.

Cette page est la source des **règles** de la fédération. Ailleurs :

| Sujet | Où |
|---|---|
| API du hub, registre des instances, enrôlement | [hub/README.md](../../hub/README.md) |
| Banc d'essai local (2 instances + hub), `scripts/federation.sh`, tests de banc | [MULTI_INSTANCE_LOCAL.md](../guides/MULTI_INSTANCE_LOCAL.md) |
| Exploitation du hub (installation, Apache, enrôlement, recette) | [administration › Exploiter le hub](../../documentation/docs/administration/hub.md) |
| Raccorder une instance (identité, adhésion, jetons, retrait) | [administration › Rejoindre l'exploration nationale](../../documentation/docs/administration/rejoindre-exploration-nationale.md) |
| Index de recherche, filtres, fiche publique | [RECHERCHE.md](../guides/RECHERCHE.md), [12. Exploration](12-exploration.md) |

## Règles

### Le principe

```mermaid
flowchart LR
    RNF[CICADA RNF] -- "① dépôt de l'état complet" --> HUB[(Hub — API seule)]
    CEN[CICADA CEN] -- "①" --> HUB
    HUB -- "② recherche + fiche" --> RNF
    HUB -- "②" --> CEN
    NAV[Navigateur] -- "exploration" --> RNF
```

- **L'instance va vers le hub**, jamais l'inverse : une instance derrière un pare-feu ou sans adresse publique peut publier, pas être interrogée.
- **Le navigateur ne parle jamais au hub** : l'exploration appelle le backend de son instance, qui relaie (`apps/search/relay.py`). Le jeton reste côté serveur, pas de CORS, la bascule est invisible pour le frontend.
- Le hub ne connaît **aucun modèle métier** : deux tables (plans publiés, objets explorables) et la fiche rendue de chaque plan, rangée sans être lue. Détail : [hub/README.md](../../hub/README.md#ce-que-le-hub-connaît--et-ce-quil-ne-connaît-pas).

### Rien n'est identifiant entre instances

`id_pg`, `id_objet`, `id_site`, `id_organisme`, `id_area`, le `slug` d'un plan et même `uuid_organisme` sont tirés **localement**. Le plan n° 42 de RNF n'a aucun rapport avec le plan n° 42 du CEN.

| Facette | Clé stable ? | Traitement |
|---|---|---|
| Type d'aire protégée, statut | mnémonique / chaîne | transmis tels quels |
| Zone géographique | `area_code` (INSEE) | publiée en codes, re-résolue au hub |
| Sites | `id_inpn`, national mais *nullable* | publiés en codes INPN, stockés tels quels ; un site sans code n'apparaît pas |
| Organismes | aucune | nom seulement, pour l'affichage |

- `instance_id` entre dans **toutes** les clés d'unicité, des deux côtés.
- Un plan se désigne par **`instance:slug`** (la `reference`), jamais par son slug seul ni par un identifiant : deux instances produisent couramment le même slug pour des plans différents.
- Côté interface, `referencePlan()` (`core/models/exploration.model.ts`) rend la référence quand elle existe, le slug sinon. Les tuiles sont suivies (`track`) par elle et non par `id_pg` : Angular n'afficherait qu'un des deux plans n° 42.
- La colonne de filtrage par organisme reste **vide** au hub (`organisme_codes: []`, `hub/apps/index/federation.py`) : recopier un identifiant local ferait matcher le mauvais organisme en silence, un tableau vide produit une absence visible. Le jour où l'identité nationale des organismes sera tranchée, seule l'ingestion sera à toucher.

### Provenance : chaque résultat dit d'où il vient

Une liste qui mélange plusieurs structures se lit, faute d'indication, comme un résultat local : deux plans homonymes deviennent indiscernables. C'est la seule erreur de la fédération qui ne se voit pas.

- **Toute réponse de lecture** porte `instance_id` (trace) et `instance_libelle` (affichage). La fiche ajoute `url_instance` et `date_publication` : c'est un instantané déposé, son âge doit se voir.
- **En local comme en fédéré (#692)** : l'exploration locale renvoie la même provenance (`identite_locale()`, `apps/search/serializers.py`), avec `date_publication: null` (lecture en direct). L'utilisateur ne sait pas toujours dans quel mode il cherche, et une URL partagée s'ouvre d'une instance à l'autre.
- **Nom résolu en cascade** au hub (`hub/apps/index/identites.py`) : registre → nom déclaré à l'ouverture du dernier lot (`LotPublication.libelle_declare`) → identifiant. Jamais vide. Déclarer un nom **n'enrôle pas** : une ligne de registre créée à la publication ferait refuser le jeton d'environnement de l'instance.
- **Filtre par structure** : `?instances=rnf,cen`, sur les deux modes. L'index local l'honore aussi (`instance_exclue()`, `apps/search/filters.py`) : un lien partagé depuis l'exploration nationale ne doit pas rendre les plans d'ici sous un filtre qui en demandait d'autres.
- **`GET /api/exploration/instances/`** : structures présentes **dans l'index** (libellé, URL, volumes, dernière publication). Servi par le hub quand le relais est actif, par l'instance sinon (une seule structure) — même forme de réponse.
- **Interface** : pastille `app-provenance-tag` (`shared/components/provenance-tag/`) sur chaque tuile et chaque ligne de contenu ; bandeau de provenance et fil d'Ariane « Exploration › Structure › Plan » sur la fiche ; filtre « Structure d'origine » toujours affiché (en lecture seule avec une seule structure) ; bandeau de portée et état vide nomment les structures (`nomsStructures()`). Les champs de provenance sont obligatoires dans `exploration.model.ts` / `exploration-fiche.model.ts`.

### Plans distants dans les écrans réels (#683, #693)

Un plan reçu d'une autre instance s'ouvre dans les **mêmes écrans** qu'un plan local (page, arborescence, fiche action), sous `/plans/<instance:slug>/…`.

- **Émission** : avec son index, l'instance publie `ecrans`, les réponses d'API que ces écrans consomment, produites par les constructeurs des vues et élaguées par `elaguer()` (`apps/search/ecrans.py`).
- **Lecture** : `planDistantInterceptor` (`core/interceptors/plan-distant.interceptor.ts`) réécrit les appels `/api/plans/…` de ces pages en `/api/exploration/distant/<instance:slug>/…` ; `apps/search/distant.py` ressert l'instantané du hub (cache 10 min). Tout autre chemin répond 404.
- `acces_direct` sur chaque tuile dit si le plan est dans cette base ; c'est le relais qui le pose (`marquer_acces_direct()`), le hub ne sachant pas qui le lit.

### Ce qui sort, ce qui ne sort jamais

| Publié | Jamais publié |
|--------|---------------|
| Structure des plans **validés, modifiés ou archivés** : enjeux, facteurs, pressions, objectifs, indicateurs, actions avec période, suivis et protocoles | Budget, financement, RH (postes, fonctions, temps) |
| Adresse des documents du plan et des enjeux (#747) | Mesures et réalisations |
| | Auteurs, dates, brouillons, champs additionnels |

- La fiche publique est écrite à la main (`apps/search/serializers_fiche.py`), verrouillée par `TestFichePubliqueCloisonnement`. Les écrans distants sont élagués de `CLES_SENSIBLES` (`apps/plans/exploration.py`).
- Le hub élague **aussi** à l'ingestion (`CLES_DE_GESTION`, `hub/apps/index/federation.py`) : une clé oubliée par une instance (cas de `operation_annee_globale`, #735) ne doit jamais être servie aux autres.
- Le test « canari » (`backend/tests/integrite/test_canari.py`) sème des valeurs repères dans chaque champ sensible et vérifie qu'aucune ne sort.
- Documents : le hub ne copie pas les fichiers. `url` = `CICADA_PUBLIC_URL` + `/api/public/documents/<uuid_public>/`, servi sans connexion par l'instance d'origine tant que le partage est coché (`apps/search/documents.py`, détail dans [RECHERCHE.md](../guides/RECHERCHE.md#la-fiche-publique)).

### Consentement au partage

Publier le contenu de ses plans est un **engagement de la structure**, pas un réglage technique : `SiteConfiguration.federation_partage`, **faux par défaut** (une mise à jour ne décide jamais à la place de la structure), modifiable par un super admin dans `/administration/parametres`, sans redéploiement.

| Partage | Publication | Exploration |
|---|---|---|
| Activé | plans validés, chaque nuit | **nationale** |
| Refusé | rien ne sort | **locale** |
| Décoché après publication | plans **retirés du hub aussitôt** | **locale** — le hub refuse le jeton de lecture |
| Recoché | republication en arrière-plan (`publier_apres_consentement`) | nationale dès le dépôt reçu |

- **Réciprocité appliquée par le hub** (`PeutLire`) : le jeton de lecture d'une instance est refusé tant qu'elle n'a rien déposé. Une instance peut rallumer son relais ; seul le hub sait qui a versé. Effet assumé : une instance sans plan validé ne peut pas lire.
- Le relais n'est actif que si la source est `hub`, l'URL et le jeton de lecture connus **et** le partage coché (`relais_actif()`) : sans partage, l'instance explore en local au lieu d'afficher des 403.
- **Retrait** : service unique `raccordement.retirer_du_hub()` (lot vide ouvert puis basculé : le hub purge tout), appelé par la transition True → False (`SiteConfigurationView.patch` → `consentement_modifie()`) et par la commande d'exploitant `retrait_federation --confirmer`, qui ne touche pas au consentement. `push_federation` refuse toujours un lot vide : on distingue le retrait **voulu** de l'index vide **accidentel**. Consigné dans `PublicationHub` (résultat `retrait`).
- **Hub injoignable** au retrait (ou réponse inattendue : redirection, page de maintenance, JSON sans lot — #852) : la case reste décochée, `RaccordementHub.retrait_en_attente` est levé, la tâche `relancer_retrait_hub` (chaque heure) réessaie jusqu'au succès, le diagnostic affiche `retrait_en_attente`.
- **Recocher** : `publier_apres_consentement.delay()` après commit, même si `CICADA_HUB_PUSH_AUTO` est faux (suite d'une décision, pas une automatisation). Un retrait en attente devient sans objet.
- **Demander l'adhésion = consentir** : `demander_adhesion()` coche `federation_partage` ; le formulaire dit ce qui est et n'est jamais partagé. Circuit de l'adhésion (#696, code envoyé par RNF, jetons tirés par l'instance) : [administration › Exploiter le hub](../../documentation/docs/administration/hub.md#adhésion-validée-par-rnf-enrôlement-par-lapi-de-suivi) et [Rejoindre l'exploration nationale](../../documentation/docs/administration/rejoindre-exploration-nationale.md#demander-ladhésion).
- **Demande sans réponse (#923)** : `demander_adhesion()` enregistre les jetons chiffrés **avant** l'appel, en statut `envoi_incertain`. Réponse favorable → `en_attente` ; refus explicite (4xx) ou connexion jamais établie (`_requete_partie()` faux) → l'état d'avant revient ; délai dépassé, coupure en cours d'échange ou 5xx → l'état incertain reste. `actualiser_adhesion()` (page et tâche, `STATUTS_A_RELIRE`) le lève par les empreintes que renvoie `GET /instances/adhesion-hub/` : mêmes empreintes → statut distant ; 404 ou autres empreintes → jetons effacés, `erreur_suivi='demande_non_recue'` (API de suivi sans empreintes : la date de la demande décide, `TOLERANCE_HORLOGE`). Confirmation sans réponse → relecture aussitôt, sinon 504 `reponse_non_recue`. Une valeur à la forme d'un code de confirmation est refusée comme jeton (`code_au_mauvais_endroit`).
- **Portée annoncée avant la recherche** (`exploration.portee.*`) : sans elle, une exploration limitée à ses plans se lit comme une panne.

### Publication : l'état fait foi

Trois temps : `POST /api/federation/lots/` → `…/plans/` (N pages) → `…/bascule/` (API : [hub/README.md](../../hub/README.md#dépôt--jeton-propre-à-chaque-instance-x-federation-token)).

- À la bascule, le hub **purge les plans de l'instance absents du lot** : la dépublication est fiable sans message de retrait.
- Purger suppose d'avoir tout reçu : une coupure en cours d'envoi ne détruit rien, le lot expire. **En cas d'échec, `push_federation` abandonne le lot** : entre « incomplet » et « périmé », c'est périmé qui est récupérable.
- **L'instance émettrice est déduite du jeton**, jamais du corps, et **la purge est bornée à l'instance du lot** : sans ces deux bornes, un jeton valide suffirait à purger l'index d'un autre organisme.
- `push_federation` refuse de publier s'il ne trouve aucun document sous l'identité courante, en nommant celle qu'il a trouvée.

```bash
docker exec cicada_web python manage.py push_federation [--dry-run] [--sans-fiche] [--page-size N]
```

`--sans-fiche` n'envoie ni la fiche ni les écrans (plans distants alors limités au bandeau).

#### Publication de nuit (#701)

Tâche `apps.search.tasks.publier_vers_le_hub` (entrée `push-federation` de `CELERY_BEAT_SCHEDULE`), à une **heure propre à l'instance** entre 1h00 et 5h00 : `creneau_publication(graine_creneau(CICADA_INSTANCE_ID, SECRET_KEY))` (`backend/config/creneau.py`, SHA-256 stable). Toutes à la même heure, elles saturaient le hub.

- Le créneau est calculé par **beat** au chargement des réglages : `CICADA_INSTANCE_ID` doit être transmis au conteneur `celery-beat` (#847, vérifié par `packaging/tests/test_compose_paquet.py`).
- Une instance sans identité d'environnement (identité saisie à l'écran) se dit `local` dans ses réglages, qui ne lisent pas la base : son créneau dérive alors de sa `SECRET_KEY`.
- Planifiée sur **toutes** les instances, elle ne fait rien sans : hub et jeton de dépôt configurés, `CICADA_HUB_PUSH_AUTO` vrai, partage consenti.
- Un dépôt est l'état complet, pas un différentiel : une nuit sautée ne perd rien.

#### Régulation et relance (#701, #847)

- **Hub** : au-delà de `HUB_LOTS_CONCURRENTS_MAX` autres instances en cours de dépôt, l'ouverture d'un lot répond **429** + `Retry-After`. Une instance n'a qu'**un lot ouvert** : en ouvrir un clôt les autres (le dernier ouvert fait foi, #853), sans toucher aux plans déjà reçus ; leurs pages et leur bascule répondent 404. Un lot ouvert depuis plus de `HUB_LOT_DUREE_MAX_MINUTES` est tenu pour expiré.
- **Instance** : `push_federation` lève `HubIndisponible` sur un 429, un 5xx, une erreur réseau, une redirection ou une réponse illisible — jamais sur un refus 4xx, qui n'est pas relancé. La tâche se relance (`RELANCES_MAX`), après `Retry-After` sinon `delai_relance()` (de 5 min à 1 h).
- `delai_avant_relance()` plafonne le délai sous la visibilité du broker Redis (`DELAI_RELANCE_PLAFOND`) — sinon la tâche est redistribuée et s'exécute deux fois — et ajoute un aléa (`ALEA_RELANCE`) pour que les instances renvoyées par un même 429 ne reviennent pas ensemble.
- Chaque tentative est consignée en `PublicationHub` (origine `relance`).
- **Supervision** : diagnostic `publication_en_retard` (`raccordement._diagnostic`, au-delà de `RETARD_PUBLICATION_HEURES`) et `en_retard` dans `GET /api/federation/instances/` du hub.

### Identité de l'instance

**Toute lecture passe par `apps/search/identite.py`** (`actuelle()`, `instance_id()`, `libelle()`, `url_publique()`). Ne plus lire `settings.CICADA_INSTANCE_ID` / `CICADA_INSTANCE_LABEL` / `CICADA_PUBLIC_URL` ailleurs.

- **Saisie à l'écran** : une instance installée sans la section « Exploration fédérée » de l'installeur se dit `local` et ne peut pas rejoindre le hub. Identifiant, nom et adresse publique se saisissent dans *Administration › Paramètres › Exploration fédérée* (`IdentiteDialogComponent`, `PATCH /api/federation/raccordement/identite/`, `raccordement.definir_identite()`), gardés sur `RaccordementHub` (`instance_id`, `instance_libelle`, `url_publique`).
- **Précédence** : champ par champ, le `.env` prime (409 `valeur_environnement`).
- **Mémoire** : la valeur de la base est gardée `DUREE_MEMOIRE` secondes par processus ; ce qui écrit sous l'identité (index, publication) la relit avec `frais=True`.
- **Changer d'identifiant ré-estampille l'index** (`UPDATE` de `instance_id` dans la même transaction, ni purge ni reconstruction).
- **Verrouillage** : l'identifiant est figé dès qu'une adhésion est demandée (409 `identite_verrouillee`) ; un identifiant déjà enrôlé par une autre structure est refusé (409 `identifiant_pris`).
- L'identifiant entre dans la référence publique des plans (`cicada:<instance>:<uuid>`, #645) : le changer change cette référence.
- **Identité vide interdite** : elle s'écrirait dans chaque ligne d'index et plus aucune publication ne les retrouverait.
- **À l'acceptation de l'adhésion** : première publication aussitôt (`partage_accorde()`). L'exploration passe au hub **à la première publication réussie** (`RaccordementHub.relais_a_ouvrir` → `publication_reussie()`, appelé par `push_federation`) si personne n'a choisi la source à l'écran.

### Raccordement manuel (#695)

*Administration › Paramètres › Raccordement manuel* (super admin) pose l'URL du hub, les jetons délivrés par `enroler_instance` et la source de l'exploration — `PATCH /api/federation/raccordement/configuration/` (`raccordement.configurer()`).

- Jetons chiffrés en base (Fernet), jamais relus (`RaccordementHub.jetons_saisis`), lus à chaque appel : un jeton renouvelé vaut sans redémarrage, Celery compris.
- URL et jetons : le `.env` garde la main s'il est renseigné (champ verrouillé, 409 `valeur_environnement`) ; l'état expose l'origine de chaque valeur (`configuration.origines`).
- **Source de l'exploration : l'écran prime** sur `CICADA_EXPLORATION_SOURCE` (`raccordement.exploration_source()`), l'installeur écrivant toujours la variable.
- L'URL doit être en `https` (les jetons partent dans les en-têtes), sauf `DEBUG` ou `CICADA_HUB_HTTP_AUTORISE`. Une URL reçue du suivi à l'adhésion n'est retenue que valide (`url_hub_recue()`).

API de l'instance (super admin), sous `/api/federation/` : `raccordement/` (état, diagnostic), `…/verifier/`, `…/adhesion/`, `…/confirmation/`, `…/configuration/`, `…/identite/`, `…/contact/` (`apps/search/views_raccordement.py`).

### Bascule hub ↔ local (#703)

- Réglée en base, lue à chaque appel : aucune donnée de l'ancien mode n'est servie après la bascule. Basculer ne touche ni au consentement ni à la publication.
- **Pas de repli** sur l'index local si le hub est injoignable : **502 explicite** (`relay.py`). Servir les résultats d'une seule instance sous une interface qui promet une recherche transverse ferait conclure que les autres n'ont pas de plans.
- En local, une référence `instance:slug` ouvre le plan si l'instance est la sienne, sinon **404 `autre_structure`** — jamais l'homonyme local ; la fiche affiche `exploration.fiche.autreStructure`.
- Côté interface, la liste des structures (`ExplorationService.instances()`, en cache) est oubliée (`oublierInstances()`) dès que le raccordement ou le partage change.

### Réglages de l'instance

| Variable | Rôle |
|---|---|
| `CICADA_INSTANCE_ID` | identité ; `local` à défaut. Voir « Identité » ci-dessus |
| `CICADA_INSTANCE_LABEL` | nom affiché chez les autres structures |
| `CICADA_PUBLIC_URL` | URL publique, transmise avec chaque plan et base des adresses de documents |
| `CICADA_HUB_URL`, `CICADA_HUB_PUSH_TOKEN`, `CICADA_HUB_READ_TOKEN` | adresse du hub et jetons propres à l'instance (dépôt, lecture) |
| `CICADA_EXPLORATION_SOURCE` | `local` (défaut) ou `hub` ; le réglage de l'écran prime |
| `CICADA_HUB_PUSH_AUTO` | publication de nuit (défaut `true`). Distinct de l'URL : on peut lire l'exploration nationale sans publier autrement qu'à la main |
| `CICADA_HUB_HTTP_AUTORISE` | accepte une URL de hub en `http` (banc d'essai) |

Côté hub, le registre des instances (`enroler_instance`, jetons d'amorce `HUB_FEDERATION_TOKENS` / `HUB_READ_TOKENS`) : [hub/README.md](../../hub/README.md#le-registre-des-instances). Désactiver une instance **ne dépublie pas** : le retrait est une décision de l'instance.

### Deux implémentations à garder en parité

Trois modules existent **en deux exemplaires**, un par projet :

| CICADA | Hub | Garde-fou |
|---|---|---|
| `backend/apps/search/filters.py` | `hub/apps/index/filters.py` | parité du banc (`tests/federation/bench.py`) |
| `backend/apps/search/equivalences.py` (lit les fichiers) | `hub/apps/index/equivalences.py` (lit sa base) | même calcul (#780) |
| `backend/apps/search/surlignage.py` | `hub/apps/index/surlignage.py` | copies identiques |

Toute évolution de l'un se reporte dans l'autre. La forme des réponses aussi : la fiche se sert **à plat** des deux côtés.

### Questions ouvertes (#636)

- Authentification définitive : jetons propres à chaque instance aujourd'hui ; une bascule vers OAuth2 / OIDC dépend de #514.
- Identité nationale des organismes : décision de maîtrise d'ouvrage (SIRET ? annuaire RNF ?).
- Dédoublonnage inter-instances : deux instances peuvent porter le même site, voire le même plan ; les codes INPN stockés au hub permettront de les rapprocher.
- Gouvernance : qui consent à publier, et à quelle maille (instance, organisme, plan) ?

### Évolutions prévues : rechercher parmi les suivis

Aujourd'hui, les suivis et protocoles sortent dans la fiche et les écrans des plans publiés, et leurs libellés (protocole, espèce, habitat) nourrissent la recherche des **actions**. Le suivi n'est pas un type explorable ([RECHERCHE.md](../guides/RECHERCHE.md)).

**Ce qui est posé**
- `SuiviInventaire.uuid_suivi`, unique : la référence du suivi hors de l'instance (`instance:uuid`), comme `uuid_plan`.
- `prix_indicatif` (coût annuel) est dans `CLES_SENSIBLES` et dans `CLES_DE_GESTION` du hub, avec une valeur repère dans le canari.

Le reste n'a pas à être anticipé : l'index se reconstruit (`INDEX_VERSION`) et le hub reçoit l'état complet à chaque dépôt.

**À trancher le jour venu**
- **Un suivi partagé par plusieurs plans** : aujourd'hui une ligne d'index (et une ligne du hub, clé `(instance_id, type_contenu, id_objet)`) appartient à **un** plan, dont elle tire ses facettes. Il faudra choisir entre une ligne par plan qui porte le suivi (clé élargie au plan) et une ligne multi-plans.
- **Suivi sans plan publié** (module Inventaires seul) : il ne sort pas, le consentement porte sur des plans.
- **Facettes géographiques** : elles viennent du plan. Un suivi n'aura les siennes qu'avec son lien direct aux sites (#254).
- **Contenu publié** : la définition du suivi (protocole, cibles, fréquence, bancarisation), jamais ses mesures, ni `nb_etp_cycle`, ni `prix_indicatif`.
- Si les **indicateurs partagés** ([18. Suivi › Évolutions prévues](18-suivi.md#évolutions-prévues)) sortent un jour, ce sera par leur `uuid_serie`.

## Où dans le code

| Fichier | Rôle |
|---|---|
| `backend/apps/search/push.py`, `management/commands/push_federation.py` | Charge utile et dépôt |
| `backend/apps/search/raccordement.py`, `views_raccordement.py` | Raccordement, adhésion, retrait, diagnostic |
| `backend/apps/search/identite.py` | Identité de l'instance |
| `backend/apps/search/relay.py`, `distant.py`, `ecrans.py` | Relais vers le hub, écrans distants |
| `backend/apps/search/tasks.py`, `backend/config/creneau.py` | Publication de nuit, relances |
| `hub/apps/index/` | Dépôt, registre, lecture côté hub |
| `frontend/src/app/features/admin/admin-settings/federation-raccordement/` | Écran de raccordement |

## Tests

| Niveau | Où |
|---|---|
| Unitaires CICADA | `backend/tests/apps/search/` (`test_identite_instance.py`, `test_bascule_exploration.py`, `test_retrait_partage.py`, `test_publication_regulee.py`, `test_ecrans_distants.py`…) |
| Unitaires hub | `hub/tests/` |
| Banc (contrat, scénarios, parité, hors CI) | `tests/federation/bench.py` — voir [MULTI_INSTANCE_LOCAL.md](../guides/MULTI_INSTANCE_LOCAL.md#les-rejouer-automatiquement) |
| E2E | `frontend/e2e/tests/features/exploration-provenance.spec.ts` ; fédération : `frontend/e2e/tests/federation/` (`E2E_FEDERATION=1`) |

**Le banc reste local.** `tests/federation/bench.py` pilote les briques par `docker exec` sur des noms de conteneurs figés (`cicada_web`, `cicada_hub_api`) ; les variables `BENCH_*_API` ne déplacent que la partie HTTP. Il ne peut donc pas viser un hub déployé sur un autre hôte. C'est lui qui couvre le contrat et la parité des requêtes entre les deux `filters.py` : à lancer **avant de taguer**, pas après avoir déployé.

```bash
scripts/federation.sh test          # suites unitaires (hub + CICADA)
scripts/federation.sh test --bench  # contrat, scénarios, parité (3 stacks locaux)
```

Aucun de ces niveaux ne fait un `push_federation` à **volume réel** : c'est là que `LimitRequestBody`, `ProxyTimeout` (Apache) et `DATA_UPLOAD_MAX_MEMORY_SIZE` (hub) se révèlent. À rejouer sur un staging, avec une base restaurée depuis une instance réelle. La recette d'un hub déployé (traversée d'Apache) est dans [administration › Exploiter le hub](../../documentation/docs/administration/hub.md#recette-après-déploiement).

## Page d'aide liée

- Administration technique, [Rejoindre l'exploration nationale](../../documentation/docs/administration/rejoindre-exploration-nationale.md) et [Exploiter le hub](../../documentation/docs/administration/hub.md)
- Notice utilisateur, [Explorer les données des plans de gestion](../../documentation/docs/utilisateur/notice/exploration.md)

---

← [Référentiels](20-referentiels.md) | [Index](../FONCTIONNALITES.md) | [Mise à jour](22-mise-a-jour.md) →
