# 4.1. Créer un nouveau plan de gestion

Ouvrez le module « **Mes plans de gestion** » depuis la page d'accueil de l'outil et cliquez sur « **Créer un plan de gestion** ».

Deux options de création sont proposées (Figure 25) :

- « **À partir d'une base vierge** » (créer un plan vide) ;
- « **Sur la base d'un PG existant** » : vous partez de la copie d'un plan validé, qui devient une nouvelle version de ce plan ([§ 4.1.1](#411-partir-dun-plan-existant)).

<figure markdown="span">
![Volet de création d'un nouveau plan de gestion sur la page d'accueil du module « Mes plan de gestion »](../assets/figures/fig25.webp){ loading=lazy }
<figcaption>Figure 25 : Volet de création d'un nouveau plan de gestion sur la page d'accueil du module « Mes plan de gestion »</figcaption>
</figure>

**Le formulaire « Saisie des informations générales » vous demande :**

- Le nom du plan, ses années de début et de fin, son rang (n-ième plan de gestion du site : 1er PG = rang 1… à ne pas confondre avec la version) et s'il a été rédigé selon la méthode CT88 ;
- Des informations facultatives : surface, date de l'avis du CSRPN, type et organisme rédacteur principal (un organisme absent peut être créé), noms des rédacteurs, relecteurs et autres contributeurs ;
- Les **champs propres à votre structure**, si l'administrateur de l'instance en a défini (identifiant du plan dans un autre outil, programme de financement…). Ils s'affichent après la date de l'avis du CSRPN et peuvent être obligatoires. Certains se renseignent aussi une fois le plan validé, par le lien « Renseigner » de l'en-tête du plan ([§ 6.8](../admin-instance/champs-additionnels.md)) ;
- **Les sites** couverts par le plan (vous pouvez en sélectionner plusieurs). Si votre site n'est pas dans la liste, il faut d'abord le créer ([§ 3.5, « Rejoindre ou créer un nouveau site »](../utilisateur/notice/rejoindre-creer-site.md)).

**Le fil entre les rangs :** Lorsque les sites choisis ont déjà des plans de gestion, un encadré s'affiche :

- Un avertissement (non bloquant) si un plan du même rang existe déjà sur le site ;
- La case « Rattacher ce plan à la suite de … », cochée par défaut : elle relie le nouveau plan au plan du rang précédent, pour conserver l'historique du site. Décochez-la pour créer un plan indépendant ;
- Le volet « Plans de gestion déjà associés à ce site », qui les liste par rang.

À l'enregistrement, le plan est créé en brouillon : il est alors entièrement modifiable. Vous en devenez automatiquement référent (sauf si vous êtes administrateur de l'instance ou rédacteur général : vous avez déjà tous les droits sur le plan). Tant que le plan est en brouillon, le bouton « Modifier les données de référence » permet de revenir sur ces informations générales (y compris le lien avec le plan du rang précédent) ; la fenêtre rappelle la place du plan dans sa chaîne de versions (rang, version, plan parent).

**Changer les dates d'un plan qui a déjà des actions :** la programmation des actions est saisie année par année. Si vous changez l'année de début, une fenêtre vous demande quoi en faire :

- **« Décaler la programmation »** : périodicité, temps de travail, budget… avancent (ou reculent) du même nombre d'années que le plan. Si la durée change aussi, les années ajoutées en fin restent vides ;
- **« Ne pas décaler la programmation »** : chaque action garde sa programmation sur les mêmes années.

Dans les deux cas, une année qui sort du plan est effacée des actions : la fenêtre liste avant d'enregistrer les actions et les années concernées. Si vous ne changez que l'année de fin, aucun choix n'est demandé ; seules les années qui sortent du plan sont effacées, et la fenêtre vous les montre.

Le suivi déjà saisi (réalisations, planification annuelle, mesures et scores des indicateurs) ne se déplace pas avec la programmation : celui des années touchées est **définitivement effacé**. La fenêtre le liste ; cochez « **Je comprends que ce suivi sera définitivement effacé** », cliquez sur « **Continuer** », puis confirmez par « **Oui, changer les dates et effacer le suivi** ». Le journal du plan garde la trace de ce qui a été effacé.

!!! tip "Pourquoi le suivi n'est-il pas décalé avec la programmation ?"
    Le suivi est daté : une action réalisée en 2025 l'a été en 2025, elle ne devient pas réalisée en 2026 parce que le plan commence un an plus tard. Plutôt que de placer ce suivi sur une année où rien n'a été fait, CICADA l'efface, après vous l'avoir montré.

**Organisme rédacteur d'un plan confié à un rédacteur externe :** quand un rédacteur externe (bureau d'étude…) est rattaché au plan ([§ 4.14.5](utilisateurs-plan.md#4145-rattacher-un-rédacteur-externe)), son organisme s'ajoute sous « Autres organismes rédacteurs ». L'organisme rédacteur principal ne change pas : c'est celui que vous avez choisi ou, à défaut, l'organisme gestionnaire du site. Dans « Modifier les données de référence », vous pouvez changer l'organisme principal et retirer un autre organisme. Retirer l'organisme du rédacteur externe ne lui retire pas son accès au plan.

<figure markdown="span">
![Formulaire de création d'un plan de gestion – saisie des informations générales](../assets/figures/fig26.webp){ loading=lazy }
<figcaption>Figure 26 : Formulaire de création d'un plan de gestion – saisie des informations générales</figcaption>
</figure>

<div class="figure-row" markdown>
<figure markdown="span">
![Création d'un plan de gestion – rang déjà existant](../assets/figures/fig27.webp){ loading=lazy }
<figcaption>Figure 27 : Création d'un plan de gestion – rang déjà existant</figcaption>
</figure>
<figure markdown="span">
![Création d'un plan de gestion – chaîne de version](../assets/figures/fig28.webp){ loading=lazy }
<figcaption>Figure 28 : Création d'un plan de gestion – chaîne de version</figcaption>
</figure>
</div>

## 4.1.1. Partir d'un plan existant

« **Sur la base d'un PG existant** » ouvre la page « Créer à partir d'un plan existant ». Elle liste les plans auxquels vous avez accès, dans leur dernière version (un administrateur d'organisme choisit entre « Mes plans de gestion » et « Plans de mon organisme ») ; « Voir les anciennes versions » affiche aussi les versions précédentes.

1. Cliquez sur « **Sélectionner** » en face du plan de départ ;
2. Dans la fenêtre « Créer sur la base de ce plan », cochez ce qui est copié :
    - « Sites associés », « Référents », « Enjeux et FCR » et « Sous-éléments (hiérarchie complète) » sont cochés d'office ;
    - « Fichiers joints » ne l'est pas ;
    - sans « Enjeux et FCR », les sous-éléments ne peuvent pas être copiés ;
3. Cliquez sur « **Appliquer** » : le nouveau plan s'ouvre.

**Conditions.**

- Le plan de départ est **validé, modifié ou terminé**. Un brouillon ne peut pas servir de base : son bouton « Sélectionner » est grisé, et une infobulle l'explique ;
- **un seul brouillon à la fois** : si le plan de départ a déjà un brouillon en cours, CICADA refuse d'en créer un second. Validez ou supprimez d'abord le brouillon existant ;
- **depuis la dernière version** : une version déjà remplacée par une version plus récente du même rang ne sert plus de point de départ (ni nouvelle version, ni prolongation, ni évaluation à mi-parcours, ni rang suivant). Ouvrez la dernière version : c'est elle qui porte le contenu à jour et le suivi ;
- vous devez pouvoir modifier le plan de départ : en être référent, ou administrateur de l'un de ses organismes gestionnaires, rédacteur général ou super administrateur.

**Ce qui est copié.** Avec « Enjeux et FCR » et « Sous-éléments », tout le contenu du plan est repris : enjeux et FCR avec leurs taxons, habitats et patrimoine géologique, facteurs d'influence, pressions, objectifs, indicateurs et métriques avec leurs grilles, actions avec leur programmation (années, budget, temps de travail, financeurs), postes, inventaires et suivis. Les informations générales du plan sont reprises aussi, validations administratives comprises. Le nouveau plan est un **brouillon**, nommé « [En cours d'élaboration] » suivi du nom du plan de départ, et vous en devenez référent (sauf si vous êtes super administrateur ou rédacteur général). Seuls les référents sont repris, pas les membres.

**Ce qui n'est pas copié** : le **suivi**, c'est-à-dire les mesures des indicateurs et la réalisation des actions. Au même rang, il n'est pas perdu : il passe à la nouvelle version quand elle est validée ([§ 4.9.5](suivi.md#495-le-suivi-dune-version-à-lautre)).

**Une nouvelle version, pas un modèle indépendant.** Le plan ainsi créé rejoint la chaîne de versions du plan de départ et y reste rattaché : il ne peut pas en être détaché ensuite. Par défaut, il reprend le même rang et la version suivante. C'est le même geste que « Créer une nouvelle version » depuis la page d'un plan validé ([§ 4.4](cycle-de-vie.md)) : seul le point de départ change. Si vous modifiez ensuite son rang (« Modifier les données de référence »), sa version est recalculée dans ce rang.

!!! tip "Je veux m'inspirer d'un plan sans le prolonger"

    Pour un plan indépendant qui reprend la structure d'un autre, créez-le « À partir d'une base vierge », puis importez-y le classeur « Contenu du plan » exporté du plan modèle ([§ 4.12](exports.md) et [§ 4.3.2](parametrage.md#432-importer-un-plan-depuis-un-fichier-excel)).
