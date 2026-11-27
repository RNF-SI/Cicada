# 6.7. Paramètres de l'instance et mise à jour

<p class="lead">Paramètres :</p>

La page s'ouvre depuis Administration > Paramètres, ou directement par « Paramètres » dans votre menu utilisateur (en haut à droite).


- Personnaliser l'image d'accueil de l'application et sa position (haut, centre, bas). « Restaurer l'image par défaut » (comme le retrait du logo) **supprime définitivement** l'image déposée : une confirmation est demandée ;
- Choisir la couleur du bandeau (couleurs proposées ou personnalisée, avec aperçu) et ajouter le logo de la structure, affiché en haut à gauche ;
- Choisir la couleur des exports Excel et Word (les couleurs des scores ne changent pas) ;
- Mesure d'audience et raccordement manuel au hub ;
- **Ajouter vos propres champs au formulaire du plan** (onglet « Champs additionnels ») : voir [§ 6.8](champs-additionnels.md) ;
- **Confier l'inscription à une plateforme externe** (onglet « Fonctionnalités ») : si votre structure gère les comptes ailleurs (annuaire, portail…), indiquez son adresse. Les boutons « Créer un compte » de l'accueil et de la page de connexion l'ouvrent alors dans un nouvel onglet, et le formulaire de demande de compte de CICADA est fermé. Laisser le champ vide pour garder l'inscription dans CICADA ;
- **Rédiger les conditions générales d'utilisation** (onglet « Fonctionnalités », section « Conditions générales d'utilisation ») : des CGU par défaut sont fournies, à adapter (format Markdown : `# Titre`, `## Sous-titre`, `- liste`, `**gras**`, `[lien](https://…)`). Chaque utilisateur doit les accepter à sa connexion. **Enregistrer un texte modifié publie une nouvelle version** (confirmation demandée) : tous les utilisateurs devront l'accepter de nouveau. La page publique `/cgu` affiche la version en vigueur ;
- **Fixer la taille maximale d'un document** (onglet « Fonctionnalités », section « Documents des plans de gestion ») : de 1 à 1024 Mo, 20 Mo par défaut. Elle vaut pour les fichiers joints au plan et aux enjeux ; un fichier plus lourd est refusé ;
- **Ouvrir l'API publique des métadonnées des plans** : permet à une application tierce de gestion documentaire de lire les métadonnées des plans (jamais leur contenu, leur budget ni les brouillons) ;
- **Brancher la connexion sur GeoNature / UsersHub** (onglet « Connexion ») : les utilisateurs se connectent alors avec leur compte GeoNature, et seuls ceux qui ont un profil sur l'application CICADA dans UsersHub entrent. Voir ci-dessous ;
- **Proposer la connexion par un fournisseur d'identité** (Keycloak, Microsoft Entra ID…, onglet « Connexion ») : un bouton « Se connecter avec … » par fournisseur. Voir ci-dessous ;
- **Partager les plans avec l'exploration nationale** : voir ci-dessous.

<p class="lead">Champs additionnels :</p>

L'onglet « Champs additionnels » sert à ajouter au formulaire du plan de gestion les informations propres à votre structure (identifiant du plan dans votre gestion documentaire, programme de financement…). Sur l'instance de la FCEN, l'ancien champ « ID_Doc'Gestion FCEN » s'y règle désormais. Voir [§ 6.8, « Ajouter des champs au formulaire du plan »](champs-additionnels.md).

<p class="lead">Connexion par GeoNature / UsersHub :</p>

L'onglet « Connexion » guide le branchement en quatre étapes, sans fichier à modifier ni redémarrage :

1. **Dans UsersHub** : créer l'application CICADA (son **code** compte, pas son nom), donner un profil sur cette application aux comptes ou aux groupes qui doivent entrer, et vérifier que chacun a la même adresse email que dans CICADA ;
2. **Renseigner la base UsersHub** : code de l'application, hôte, nom de la base, compte et mot de passe de lecture, chiffrement (exigé dès que la base est sur un autre serveur), nom affiché sur la page de connexion. Le mot de passe n'est jamais réaffiché. Un champ grisé est fixé par la configuration du serveur ;
3. **Créer le compte de lecture** : l'écran affiche la commande à copier, à faire lancer **une fois** sur le serveur de la base UsersHub par son administrateur (CICADA n'a pas le droit de créer ce compte lui-même). Elle affiche le mot de passe à reporter à l'étape 2 ;
4. **Tester, puis activer** : « Tester » vérifie la connexion et indique combien de comptes pourront se connecter, combien seront refusés (et pourquoi), et si **votre** compte pourra se connecter. « Activer » est refusé si le test échoue ou si votre propre compte ne pourrait pas entrer ; si des comptes seront refusés, une confirmation est demandée.

Une fois activée, la connexion par mot de passe CICADA, l'inscription et « Mot de passe oublié » sont fermées. « Revenir aux comptes CICADA » les rouvre (les comptes créés par GeoNature passent alors par « Mot de passe oublié »). Ajouter ou retirer un groupe dans UsersHub vaut dès la connexion suivante. Détails techniques : [Connexion par un GeoNature / UsersHub](../administration/connexion-geonature.md).

<p class="lead">Connexion par un fournisseur d'identité (Keycloak…) :</p>

Dans l'onglet « Connexion », la section « Fournisseurs d'identité » ajoute à la page de connexion un bouton « Se connecter avec … » par fournisseur. La personne s'identifie chez le fournisseur (par exemple le Keycloak de votre structure), puis CICADA la reconnaît à son adresse email et ouvre **son** compte CICADA, avec ses droits : le fournisseur dit qui elle est, jamais ce qu'elle peut faire dans CICADA.

1. **Chez le fournisseur**, l'administrateur crée un client pour CICADA et y déclare les deux adresses que CICADA affiche (adresse de retour, adresse après déconnexion). Il vous transmet l'adresse du fournisseur, l'identifiant et le secret du client ;
2. **« Ajouter un fournisseur »** : libellé du bouton, code, adresse, identifiant et secret (jamais réaffiché) ;
3. **Rôle ou groupe exigé** (facultatif) : seules les personnes qui ont ce rôle chez le fournisseur entrent. C'est chez le fournisseur que l'on donne ou retire l'accès, et cela vaut dès la connexion suivante ;
4. **Créer le compte d'une personne inconnue** : décochée, seules les personnes qui ont déjà un compte CICADA (même adresse email) entrent ; cochée, les autres reçoivent un compte de simple utilisateur, sans organisme ni droit, à compléter dans *Administration › Utilisateurs*. À cocher quand l'accès est réservé par un rôle ;
5. **« Tester »**, puis **« Activer »** : le bouton apparaît sur la page de connexion.

La connexion par mot de passe reste proposée à côté des boutons. Une fois le fournisseur éprouvé, vous pouvez la retirer (case « Proposer la connexion par identifiant et mot de passe ») : CICADA le refuse tant que vous ne vous êtes pas vous-même connecté une fois par le fournisseur, pour ne pas fermer la porte à tout le monde. Un compte désactivé dans CICADA n'entre plus, même par le fournisseur. Détails techniques et exemple Keycloak : [Connexion par un fournisseur d'identité](../administration/fournisseurs-identite.md).

<p class="lead">Mise à jour :</p>

Consulter la version installée et la dernière version disponible, et déclencher une mise à jour. L'application est indisponible quelques minutes : une sauvegarde de la base, des fichiers déposés et de la configuration est faite avant, et **si la mise à jour échoue, la version précédente est rétablie automatiquement**, avec les données d'avant. La page indique la date de la dernière sauvegarde (faite aussi chaque nuit), signale par une alerte une sauvegarde en échec ou plus de 48 h sans sauvegarde réussie, ainsi que des tâches de fond arrêtées (e-mails, imports et publication en attente), et, après un échec, ce qui s'est passé : mise à jour annulée sans changement, version précédente rétablie, ou application arrêtée avec la commande à lancer sur le serveur. Le détail, et ce que fait l'administrateur du serveur quand l'application ne répond plus : [Une mise à jour s'est mal passée](../administration/installation.md#maj-mal-passee).

<p class="lead">Référentiels :</p>

Les plans s'appuient sur quatre référentiels : les types d'action (**Gestref**), les types de pression (**PressRef**), les taxons (**TaxRef**) et les habitats (**HabRef**). Ils évoluent : une nouvelle version renomme, regroupe ou scinde des codes.

!!! tip "C'est vous qui décidez, et rien ne change avant"
    **Mettre à jour CICADA ne modifie aucun référentiel.** Une nouvelle version d'un référentiel est livrée avec l'application, mais elle n'est jamais appliquée d'elle-même : tant que vous n'agissez pas, votre instance garde sa version en service. L'ordre est toujours : mise à jour de CICADA (rien ne change) → votre décision → propositions aux référents.

La page *Administration › Référentiels* indique, pour chaque référentiel, la version en service et la version livrée. Pour passer à une nouvelle version :

1. **Simuler** : un rapport dit, plan par plan, ce qui changerait. Rien n'est écrit, vous pouvez le relancer autant de fois que vous voulez.
2. **Appliquer le passage**, après confirmation. C'est seulement à ce moment que les plans changent :
    - correspondance **sûre** ou **probable** : le nouveau code est posé d'office. Le référent peut le corriger ensuite, même dans un plan validé ou archivé ;
    - correspondance **à arbitrer** (plusieurs équivalents possibles, ou aucun) : l'élément garde son ancien code, marqué « à actualiser », avec les équivalents proposés.
3. **Les référents choisissent** : ils sont prévenus par une notification, et par un e-mail s'ils ont des choix à faire (sauf si vous cochez « Notifications dans l'application seulement »). Un bandeau s'affiche sur toutes leurs pages, et la page « Référentiels : éléments à actualiser » liste ce qui attend ([§ 4.8.3](../referent/actions.md#483-les-types-daction-à-actualiser)). Quand il n'y a qu'un équivalent, ils peuvent accepter toutes les propositions d'un coup.
4. **Suivre la transition** : la page indique combien d'éléments attendent encore un choix. Pendant ce temps, ces éléments gardent leur ancienne valeur et les deux versions cohabitent.

Un passage peut être **annulé** tant qu'aucune version suivante n'a été appliquée : l'instance revient à la version de départ, et les choix déjà faits par les référents sont défaits.

**D'où part votre instance.** Toutes les instances ne sont pas dans la même version. La version livrée contient une table de correspondance pour chaque version de départ prévue, et la page indique celle qui s'applique à vous. Si votre version en service n'en a aucune, vous pouvez quand même passer, mais **sans aide** : la page l'annonce, aucun changement n'est posé d'office, et chaque élément dont le code n'existe plus est à actualiser à la main par les référents.

**Gestref V1 (types d'action).** C'est la version de référence depuis le 23 novembre 2026 :

- elle compte 211 types d'action sur trois niveaux. Le quatrième niveau du référentiel n'est pas proposé comme type : il sert à la **recherche**. Dans une fiche action, taper « fauche » propose « Interventions mécaniques sur la végétation » et indique « Comprend : Fauche » ;
- une instance en « Codification unique Eden 62 » passe directement à Gestref V1 ;
- la version diffusée en octobre 2026 sous le nom « Gestref V1 » était une version d'essai. Si votre instance l'avait appliquée, elle apparaît désormais sous le nom **« Gestref bêta (octobre 2026) »**. En passant à Gestref V1, les actions que cette version d'essai avait converties d'office sont **reclassées à partir de leur type d'origine** ; les types que vos référents avaient choisis eux-mêmes sont conservés et traduits.

**PressRef, TaxRef et HabRef.** Le passage fonctionne de la même façon, mais aucune nouvelle version n'est livrée à ce jour : il n'y a rien à faire pour ces trois référentiels.

**Le partage avec l'exploration nationale est un engagement à l'échelle de l'instance**. Lorsque la case est cochée :

- Les plans validés de l'instance sont publiés chaque nuit vers l'exploration nationale : enjeux, facteurs, pressions, objectifs, indicateurs, actions avec leur période, suivis et protocoles ;
- **Les documents de ces plans** (documents du plan et des enjeux) deviennent consultables **sans connexion** par leur lien : l'exploration nationale n'en garde que l'adresse, le fichier reste sur votre instance. L'adresse repose sur un identifiant tiré au sort, impossible à deviner, mais quiconque la connaît peut ouvrir le document ;
- Ne sont pas partagés pour le moment : budget et financements, ressources humaines, mesures et réalisations. Si les besoins en bancarisation évoluent, les administrateurs d'instance et d'organisme seront interrogés afin d'autoriser ou non le partage d'autres données ;
- En contrepartie, les utilisateurs de l'instance explorent les plans de toutes les structures participantes.

Lorsque la case est décochée, l'exploration porte uniquement sur les plans de l'instance. Décocher la case retire immédiatement vos plans de l'exploration nationale (une confirmation est demandée) et coupe l'accès sans connexion à leurs documents : seuls les utilisateurs connectés de l'instance les ouvrent encore depuis l'exploration. Vos utilisateurs n'explorent alors plus que les plans de l'instance. Recocher republie les plans.

<figure markdown="span">
![Paramètres de l'instance](../assets/figures/fig64.webp){ loading=lazy }
<figcaption>Figure 64 : Paramètres de l'instance</figcaption>
</figure>
