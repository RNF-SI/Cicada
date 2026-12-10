# 6.7. Paramètres de l'instance

<p class="lead">Où régler votre instance ?</p>

Ouvrez *Administration › Paramètres*, ou directement « **Paramètres** » dans votre menu utilisateur (en haut à droite). La page « **Paramètres** » se compose de six onglets : « Apparence », « Exports », « Fonctionnalités », « Exploration fédérée », « Champs additionnels » et « Connexion ». Chaque section s'enregistre séparément, par son bouton « **Enregistrer** » ou dès que vous cochez sa case, et vaut aussitôt, sans redémarrage.

La mise à jour de l'application ([§ 6.9](mise-a-jour.md)) et les versions des référentiels ([§ 6.10](referentiels.md)) ont chacune leur page.

<figure markdown="span">
![Paramètres de l'instance](../assets/figures/fig64.webp){ loading=lazy }
<figcaption>Figure 64 : Paramètres de l'instance</figcaption>
</figure>

## 6.7.1. L'apparence de l'instance

L'onglet « Apparence » distingue votre instance des autres :

- **L'image de la page d'accueil**, vue par les visiteurs non connectés : « **Changer l'image** », puis sa position verticale (haut, centre, bas). « **Restaurer l'image par défaut** » **supprime définitivement** l'image déposée : une confirmation est demandée ;
- **Les textes de la page d'accueil** : titre et sous-titre présentés aux visiteurs non connectés. Laissez un champ vide pour afficher le texte CICADA par défaut ;
- **La couleur du bandeau** de l'application : une couleur proposée ou une couleur personnalisée, avec un aperçu ;
- **Le logo de la structure** (PNG ou SVG, 5 Mo au plus) : il s'affiche en haut à gauche du bandeau, à côté du titre de la page d'accueil et sur la page de connexion. « **Retirer le logo** » le supprime définitivement, après confirmation.

## 6.7.2. La couleur des exports

L'onglet « Exports » fixe la couleur des bandeaux, titres et en-têtes des classeurs Excel et des documents Word exportés. Les couleurs des scores ne changent pas : elles font partie de la légende de la grille de lecture.

## 6.7.3. Les fonctionnalités

L'onglet « Fonctionnalités » regroupe :

- **L'inscription des utilisateurs.** Par défaut, un visiteur demande son compte dans CICADA et un administrateur valide la demande. Si votre structure gère les comptes ailleurs (annuaire, portail…), saisissez l'« Adresse de la plateforme d'inscription » : les boutons « Créer un compte » de l'accueil et de la page de connexion l'ouvrent alors dans un nouvel onglet, et le formulaire de demande de compte de CICADA est fermé. Laissez le champ vide pour garder l'inscription dans CICADA ;
- **Les conditions générales d'utilisation.** Un texte par défaut est fourni, à adapter. Il se rédige au format Markdown (`# Titre`, `## Sous-titre`, `- liste`, `**gras**`, `*italique*`, `[lien](https://…)`). Chaque utilisateur doit l'accepter à sa connexion. **Enregistrer un texte modifié publie une nouvelle version** (« Publier une nouvelle version des CGU ? ») : tous les utilisateurs devront l'accepter de nouveau. « Voir la page publique » affiche la version en vigueur ;
- **La taille maximale d'un document** (section « Documents des plans de gestion ») : de 1 à 1024 Mo, 20 Mo par défaut. Elle vaut pour les fichiers joints au plan et aux enjeux ; un fichier plus lourd est refusé. Ajustez-la selon la place disponible sur le serveur ;
- **La mesure d'audience** : renseignez l'adresse du serveur Matomo de votre structure et l'identifiant du site, puis cochez « **Activer la mesure d'audience** » et enregistrez. Les pages consultées et les actions principales sont mesurées, sans cookie ni identifiant d'utilisateur. Détails techniques : [Mesure d'audience Matomo](../administration/mesure-audience.md) ;
- **L'API publique des métadonnées des plans** : cochez « **Ouvrir l'API publique des métadonnées** » pour qu'une application tierce de gestion documentaire lise les métadonnées des plans (nom, rang, période, rédacteurs, statut, dates de validation, sites…). Leur contenu, leur budget, leur suivi et les plans en brouillon n'y figurent jamais. Décochez à tout moment pour refermer l'accès.

## 6.7.4. La connexion par un fournisseur d'identité

En tête de l'onglet « Connexion », l'encadré « **Comment on se connecte à cette instance aujourd'hui** » dit en une phrase comment on entre, d'après les réglages en vigueur : par le formulaire identifiant / mot de passe (comptes CICADA ou comptes GeoNature), par les boutons des fournisseurs d'identité, ou par les deux. Il se met à jour à chaque changement fait dans l'onglet.

Dans l'onglet « Connexion », la première section, « Fournisseurs d'identité (Keycloak, Microsoft Entra ID…) », ajoute à la page de connexion un bouton « Se connecter avec … » par fournisseur. La personne s'identifie chez le fournisseur (par exemple le Keycloak de votre structure), puis CICADA la reconnaît à son adresse email et ouvre **son** compte CICADA, avec ses droits : le fournisseur dit qui elle est, jamais ce qu'elle peut faire dans CICADA.

1. **Chez le fournisseur**, l'administrateur crée un client pour CICADA et y déclare les deux adresses que CICADA affiche (« Adresse de retour », « Adresse après déconnexion »). Il vous transmet l'adresse du fournisseur, l'identifiant et le secret du client ;
2. **« Ajouter un fournisseur »** : libellé du bouton, code, adresse, identifiant et secret (jamais réaffiché) ;
3. **« Rôle ou groupe exigé »** (facultatif) : seules les personnes qui ont ce rôle chez le fournisseur entrent. C'est chez le fournisseur que l'on donne ou retire l'accès : un retrait ferme aussi les sessions déjà ouvertes, dans la demi-heure ;
4. **« Créer le compte d'une personne inconnue de CICADA »** : décochée, seules les personnes qui ont déjà un compte CICADA (même adresse email) entrent ; cochée, les autres reçoivent un compte de simple utilisateur, sans organisme ni droit, à compléter dans *Administration › Utilisateurs* ([§ 6.2](utilisateurs.md)). Cochez-la quand l'accès est réservé par un rôle ;
5. **« Reprendre l'organisme transmis par le fournisseur »** (facultatif) : si le fournisseur transmet l'organisme de chaque personne, un compte sans organisme reçoit, une seule fois, l'organisme CICADA correspondant (même identifiant, à défaut même nom) ; un organisme déjà assigné dans CICADA n'est jamais modifié. « **Créer l'organisme inconnu de CICADA** » crée l'organisme quand CICADA ne le connaît pas ; décochée, le compte reste sans organisme et vous en êtes prévenu dans la cloche ;
6. **« Reprendre les sites transmis par le fournisseur »** (facultatif) : si le fournisseur transmet les sites de chaque personne (ses groupes, le plus souvent), le compte y est rattaché, une seule fois, en simple membre ou en référent selon ce que dit le fournisseur ; ensuite, les rattachements se gèrent dans CICADA. Un code de site que CICADA ne connaît pas vous est signalé dans la cloche. Les quatre réglages qui apparaissent sont décrits dans l'[administration technique](../administration/fournisseurs-identite.md#sites-du-fournisseur) ;
7. **« Tester »**, puis **« Activer »** : le bouton apparaît sur la page de connexion.

La connexion par mot de passe reste proposée à côté des boutons. Une fois le fournisseur éprouvé, vous pouvez la retirer (case « Proposer la connexion par identifiant et mot de passe ») : CICADA le refuse tant que vous ne vous êtes pas vous-même connecté une fois par le fournisseur, pour ne pas fermer la porte à tout le monde. Un compte désactivé dans CICADA n'entre plus, même par le fournisseur. Détails techniques et exemple Keycloak : [Connexion par un fournisseur d'identité](../administration/fournisseurs-identite.md).

## 6.7.5. La connexion par GeoNature / UsersHub

Dans l'onglet « Connexion », la section « Connexion par GeoNature / UsersHub », sous celle des fournisseurs d'identité, permet aux utilisateurs de se connecter avec leur compte GeoNature. Seuls ceux qui ont un profil sur l'application CICADA dans UsersHub entrent. Tant que ce mode n'est ni actif ni renseigné, la section est repliée : « **Configurer** » la déplie. « Connexion GeoNature : » indique si ce mode est « Active » ou « Inactive ». Le branchement se fait en quatre étapes, sans fichier à modifier ni redémarrage :

1. **Dans UsersHub** : créez l'application CICADA (son **code** compte, pas son nom), donnez un profil sur cette application aux comptes ou aux groupes qui doivent entrer, et vérifiez que chacun a la même adresse email que dans CICADA ;
2. **La base UsersHub** : renseignez le code de l'application, l'hôte, le nom de la base, le compte et le mot de passe de lecture, le chiffrement (exigé dès que la base est sur un autre serveur) et le nom affiché sur la page de connexion. Le mot de passe n'est jamais réaffiché. Un champ grisé est fixé par la configuration du serveur ;
3. **Créer le compte de lecture** : l'écran affiche la commande à copier, à faire lancer **une fois** sur le serveur de la base UsersHub par son administrateur (CICADA n'a pas le droit de créer ce compte lui-même). Elle affiche le mot de passe à reporter à l'étape 2 ;
4. **Tester puis activer** : « **Tester** » vérifie la connexion et indique combien de comptes pourront se connecter, combien seront refusés (et pourquoi), et si **votre** compte pourra se connecter. « **Activer la connexion GeoNature** » est refusé si le test échoue ou si votre propre compte ne pourrait pas entrer ; si des comptes seront refusés, une confirmation est demandée.

Une fois la connexion activée, la connexion par mot de passe CICADA, l'inscription et « Mot de passe oublié » sont fermées. « **Désactiver la connexion GeoNature** » les rouvre : les comptes créés par GeoNature passent alors par « Mot de passe oublié ». Si le formulaire de mot de passe est masqué (§ 6.7.4), on n'entre plus que par le fournisseur d'identité, et UsersHub n'est plus consulté. Passer de GeoNature à un fournisseur d'identité se fait dans un ordre précis : [Passer de GeoNature / UsersHub à un fournisseur d'identité](../administration/fournisseurs-identite.md#depuis-geonature). Ajouter ou retirer un groupe dans UsersHub vaut dès la connexion suivante. Détails techniques : [Connexion par un GeoNature / UsersHub](../administration/connexion-geonature.md).

## 6.7.6. Le partage avec l'exploration nationale

L'onglet « Exploration fédérée » règle la participation de votre instance à l'exploration nationale, qui rassemble les plans de gestion de plusieurs structures. **Partager est un engagement à l'échelle de l'instance** : il vaut pour tous ses plans validés.

Lorsque la case « **Partager mes plans de gestion avec l'exploration nationale** » est cochée :

- les plans validés de l'instance sont publiés chaque nuit vers l'exploration nationale : enjeux, facteurs d'influence, pressions, objectifs, indicateurs, actions avec leur période, suivis, protocoles et espèces ou habitats ciblés. Les brouillons ne sortent jamais de l'instance ;
- **les documents de ces plans** (documents du plan et des enjeux) deviennent consultables **sans connexion** par leur lien : l'exploration nationale n'en garde que l'adresse, le fichier reste sur votre instance. L'adresse repose sur un identifiant tiré au sort, impossible à deviner, mais quiconque la connaît peut ouvrir le document ;
- ne sont jamais partagés : les budgets, financements et coûts, les ressources humaines (postes, fonctions, temps de travail), les données de suivi (mesures d'indicateurs, réalisations annuelles), les auteurs et les dates de modification, ni les champs additionnels ;
- en contrepartie, les utilisateurs de l'instance explorent les plans de toutes les structures participantes.

Lorsque la case est décochée, l'exploration porte uniquement sur les plans de l'instance. Décocher la case retire immédiatement vos plans de l'exploration nationale (« Retirer vos plans de l'exploration nationale ? ») et coupe l'accès sans connexion à leurs documents : seuls les utilisateurs connectés de l'instance les ouvrent encore depuis l'exploration. Recocher republie les plans et rétablit l'accès aux autres structures.

**Rejoindre l'exploration nationale.** Sous la case, le bloc « État du raccordement au hub » indique où en est votre instance et ce qui reste à faire :

1. « **Renseigner l'identité de l'instance** » : un identifiant court, le nom de la structure tel qu'il s'affiche chez les autres, et l'adresse publique de l'instance. **Choisissez l'identifiant avec soin** : il ne se modifie plus une fois la demande d'adhésion envoyée ;
2. « **Demander l'adhésion à l'exploration nationale** » : indiquez la personne à contacter. Envoyer la demande **active le partage** de vos plans validés ;
3. RNF prend contact avec cette personne, puis envoie un code de confirmation par e-mail ;
4. saisissez ce code et cliquez sur « **Valider le code** » : l'adhésion est acceptée, vos plans validés sont publiés, et l'exploration nationale s'ouvre dès que le hub les a reçus.

Le même bloc liste les dernières publications et propose « **Vérifier maintenant** » pour interroger le hub en direct. La section « Raccordement manuel » sert aux instances enrôlées directement par RNF, qui y saisissent l'adresse du hub et les jetons reçus. Raccordement, publication, retrait et réglages du serveur : [Rejoindre l'exploration nationale](../administration/rejoindre-exploration-nationale.md).

## 6.7.7. Les champs additionnels

L'onglet « Champs additionnels » ajoute au formulaire du plan de gestion les informations propres à votre structure (identifiant du plan dans votre gestion documentaire, programme de financement…). Voir [§ 6.8](champs-additionnels.md).
