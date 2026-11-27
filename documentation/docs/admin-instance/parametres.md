# 6.7. Paramètres de l'instance et mise à jour

<p class="lead">Paramètres :</p>

La page s'ouvre depuis Administration > Paramètres, ou directement par « Paramètres » dans votre menu utilisateur (en haut à droite).


- Personnaliser l'image d'accueil de l'application et sa position (haut, centre, bas). « Rétablir l'image par défaut » (comme le retrait du logo) **supprime définitivement** l'image déposée : une confirmation est demandée ;
- Choisir la couleur du bandeau (couleurs proposées ou personnalisée, avec aperçu) et ajouter le logo de la structure, affiché en haut à gauche ;
- Choisir la couleur des exports Excel et Word (les couleurs des scores ne changent pas) ;
- Mesure d'audience et raccordement manuel au hub ;
- **Ajouter vos propres champs au formulaire du plan** (onglet « Champs additionnels ») : voir [§ 6.8](champs-additionnels.md) ;
- **Confier l'inscription à une plateforme externe** (onglet « Fonctionnalités ») : si votre structure gère les comptes ailleurs (annuaire, portail…), indiquez son adresse. Les boutons « Créer un compte » de l'accueil et de la page de connexion l'ouvrent alors dans un nouvel onglet, et le formulaire de demande de compte de CICADA est fermé. Laisser le champ vide pour garder l'inscription dans CICADA ;
- **Rédiger les conditions générales d'utilisation** (onglet « Fonctionnalités », section « Conditions générales d'utilisation ») : des CGU par défaut sont fournies, à adapter (format Markdown : `# Titre`, `## Sous-titre`, `- liste`, `**gras**`, `[lien](https://…)`). Chaque utilisateur doit les accepter à sa connexion. **Enregistrer un texte modifié publie une nouvelle version** (confirmation demandée) : tous les utilisateurs devront l'accepter de nouveau. La page publique `/cgu` affiche la version en vigueur ;
- **Fixer la taille maximale d'un document** (onglet « Fonctionnalités », section « Documents des plans de gestion ») : de 1 à 1024 Mo, 20 Mo par défaut. Elle vaut pour les fichiers joints au plan et aux enjeux ; un fichier plus lourd est refusé ;
- **Ouvrir l'API publique des métadonnées des plans** : permet à une application tierce de gestion documentaire de lire les métadonnées des plans (jamais leur contenu, leur budget ni les brouillons) ;
- **Brancher la connexion sur GeoNature / UsersHub** (onglet « Connexion ») : les utilisateurs se connectent alors avec leur compte GeoNature, et seuls ceux qui ont un profil sur l'application CICADA dans UsersHub entrent. Voir ci-dessous ;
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

<p class="lead">Mise à jour :</p>

Consulter la version installée et la dernière version disponible, et déclencher une mise à jour. L'application est indisponible quelques minutes : une sauvegarde de la base, des fichiers déposés et de la configuration est faite avant, et **si la mise à jour échoue, la version précédente est rétablie automatiquement**, avec les données d'avant. La page indique la date de la dernière sauvegarde (faite aussi chaque nuit), signale par une alerte une sauvegarde en échec ou plus de 48 h sans sauvegarde réussie, ainsi que des tâches de fond arrêtées (e-mails, imports et publication en attente), et, après un échec, ce qui s'est passé : mise à jour annulée sans changement, version précédente rétablie, ou application arrêtée avec la commande à lancer sur le serveur. Le détail, et ce que fait l'administrateur du serveur quand l'application ne répond plus : [Une mise à jour s'est mal passée](../administration/installation.md#maj-mal-passee).

<p class="lead">Référentiels :</p>

La page *Administration › Référentiels* est distincte de la mise à jour : installer une nouvelle version de CICADA ne change aucun référentiel. Pour chaque référentiel utilisé par les plans (types d'action Gestref, types de pression PressRef, taxons TaxRef, habitats HabRef), elle indique la version en service et les versions livrées avec l'application. Pour passer à une nouvelle version :

1. **Simuler** : le rapport donne, plan par plan, les changements sûrs et probables (posés automatiquement) et les éléments à arbitrer par les référents.
2. **Appliquer le passage**, après confirmation. Les référents concernés sont prévenus par une notification, et par un e-mail s'ils ont des choix à faire, sauf si la case « Notifications dans l'application seulement » est cochée.
3. **Suivre la transition** : la page indique combien d'éléments attendent encore un choix. Pendant ce temps, ces éléments gardent leur ancienne valeur et les deux versions cohabitent.

Seule la table de correspondance du **dernier passage** est livrée (par exemple Gestref V1 → V2). Une instance restée sur une version plus ancienne (encore en Eden 62 quand Gestref V2 sort) peut quand même passer, mais **sans aide** : la page l'annonce (« Cette instance est en retard de plusieurs versions »), aucun changement n'est posé automatiquement, et chaque élément dont le code n'existe plus est à actualiser à la main par les référents.

Un passage peut être annulé tant qu'aucune version suivante n'a été appliquée. Les choix déjà faits par les référents sont alors défaits.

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
