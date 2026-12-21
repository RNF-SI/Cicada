# 3.3. L'en-tête : notification, menu et profil

En haut de chaque page, vous trouvez :

- **Le bouton de menu (à gauche)** : il ouvre le menu latéral (Accueil, Plans de gestion, Sites, Mes inventaires et suivis, Exploration des données, et Administration si vous y avez accès). Un module qui vous a été ouvert mais n'est pas encore disponible porte la mention « Prochainement ». Si votre instance a défini un logo, il s'affiche à côté du bouton.
- **Le bouton « Aide »** : il ouvre cette documentation dans un nouvel onglet.
- **Le bouton « Administration »** : réservé aux référents et aux administrateurs, il ouvre l'espace d'administration dans un nouvel onglet ([§ 5.1](../../admin-organisme/espace-administration.md)).
- **La cloche de notifications** ([§ 3.3.2](#332-les-notifications)).
- **Le menu utilisateur** (votre nom, en haut à droite). Il rappelle votre nom et votre adresse e-mail, et donne accès à :
    - « **Mon profil** » ([§ 3.3.1](#331-mon-profil)) ;
    - « **Mes demandes** » ([§ 3.3.4](#334-mes-demandes-daccès)) ;
    - « **Nouveautés** » : ce qu'apportent les dernières versions de CICADA installées sur votre instance ([§ 3.3.5](#335-les-nouveautés-de-cicada)) ;
    - « **Paramètres** », pour le seul administrateur de l'instance : les paramètres de l'instance ([§ 6.7](../../admin-instance/parametres.md)) ;
    - « **Validations** », pour les référents et les administrateurs : les demandes à traiter ([§ 5.6](../../admin-organisme/validations.md)) ;
    - « **Déconnexion** ».

<figure markdown="span">
![En-tête](../../assets/figures/fig06.webp){ loading=lazy }
<figcaption>Figure 6 : En-tête</figcaption>
</figure>

## 3.3.1. Mon profil

La page « **Mon profil** » (Figure 7) regroupe :

- **Vos informations personnelles** : nom, e-mail, rôle, identifiant, date d'inscription (« Membre depuis ») et dernière connexion. Si vous n'avez pas encore d'identifiant, le bouton « **Définir un identifiant** » permet d'en choisir un, puis « **Enregistrer** » : vous pourrez ensuite vous connecter avec cet identifiant en plus de votre e-mail ([§ 3.1](se-connecter.md)).
- **Votre organisme** (« Mon organisme ») : nom et coordonnées.
- **Votre mot de passe** (« Mot de passe ») : voir ci-dessous. La carte n'apparaît que si vous vous connectez avec un mot de passe CICADA, pas avec le compte d'une autre plateforme.
- **La gestion de votre compte** (« Gestion de mon compte ») : la demande de suppression de votre compte, conformément au RGPD.

<figure markdown="span" class="figure--medium">
![Page « Mon profil »](../../assets/figures/fig07.webp){ loading=lazy }
<figcaption>Figure 7 : Page « Mon profil »</figcaption>
</figure>

**Changer votre mot de passe :**

1. Dans la carte « Mot de passe », cliquez sur « **Changer mon mot de passe** » ;
2. Saisissez votre « Mot de passe actuel », puis le « Nouveau mot de passe » deux fois ;
3. Cliquez sur « **Enregistrer** ».

Le nouveau mot de passe suit les mêmes règles qu'à la réinitialisation ([§ 3.1.4](se-connecter.md#314-mot-de-passe-oublié)). Un message sous le champ concerné signale un mot de passe actuel incorrect ou un nouveau mot de passe refusé. Vous restez connecté sur cet ordinateur ; vos autres sessions ouvertes sont fermées.

**Demander la suppression de votre compte :**

1. Cliquez sur « **Demander la suppression de mon compte** ». La fenêtre « Supprimer mon compte » rappelle ce qui va se passer ;
2. Tapez votre adresse e-mail pour confirmer, puis cliquez sur « **Demander la suppression de mon compte** ».

La demande est transmise à l'administrateur de l'instance, qui la traite ([§ 6.6](../../admin-instance/rgpd.md)). Votre compte reste actif jusqu'au traitement, et vous êtes prévenu une fois la demande traitée. En attendant, l'encart « Demande de suppression en cours » remplace le bouton : « **Annuler la suppression** » retire votre demande.

!!! warning "Une fois la demande traitée, la suppression est définitive"
    Tant que l'administrateur n'a pas traité votre demande, vous pouvez l'annuler. Après, elle ne peut plus être annulée.

Le compte d'administrateur de l'instance ne propose pas cette demande.

## 3.3.2. Les notifications

CICADA vous informe des événements qui vous concernent (validation d'une demande, association à un site, etc.). Sur la cloche de l'en-tête, un compteur indique le nombre de notifications non lues.

Cliquez sur la cloche pour ouvrir vos dernières notifications. **Les ouvrir les marque comme lues** : le compteur revient à zéro. Un clic sur une notification ouvre la page concernée (le plan, le site, la demande…).

Si vous êtes référent ou administrateur et que des demandes de validation vous attendent, elles sont signalées à part : un encart « Validations en attente », en tête de la liste, donne leur nombre et ouvre la page des validations. Une pastille rouge sur la cloche les rappelle quand vous n'avez pas de notification non lue.

Le lien « **Voir toute l'activité** », en bas de la liste, ouvre la page « Activité » ([§ 3.3.3](#333-la-page-activité)), qui garde l'historique complet.

<figure markdown="span" class="figure--medium">
![Onglet notifications](../../assets/figures/fig08.webp){ loading=lazy }
<figcaption>Figure 8 : Onglet notifications</figcaption>
</figure>

## 3.3.3. La page Activité

La page « **Activité** », ouverte par le lien « Voir toute l'activité » de la cloche ([§ 3.3.2](#332-les-notifications)), retrace sous forme de fil chronologique ce qui s'est passé sur votre périmètre : notifications, gestion des droits, modifications des sites et des plans, etc. Des onglets vous permettent de filtrer :

- **Tout** : l'ensemble de l'activité visible ;
- **Mes sites** : ce qui concerne vos sites ;
- **Mes plans** : ce qui concerne vos plans ;
- **Mes droits** : l'historique de vos accès (ajouts, retraits, validations) ;
- **Notifications**.

Les administrateurs disposent d'onglets supplémentaires : « Validations », et pour l'administrateur de l'instance « Système » et « RGPD ».

Le fil est regroupé par période (« Aujourd'hui », « Hier », « Cette semaine », « Ce mois », « Plus ancien »). Chaque événement indique l'élément concerné, l'heure, ce qui s'est passé et qui l'a fait ; le lien « **Voir** » ouvre l'élément. Une barre de recherche et le filtre « **Type d'entité** » (site, plan, utilisateur…) affinent la liste.

<div class="figure-row" markdown>
<figure markdown="span">
![Onglet notifications - activités](../../assets/figures/fig09.webp){ loading=lazy }
<figcaption>Figure 9 : Onglet notifications - activités</figcaption>
</figure>
<figure markdown="span">
![Page activités](../../assets/figures/fig10.webp){ loading=lazy }
<figcaption>Figure 10 : Page activités</figcaption>
</figure>
</div>

## 3.3.4. Mes demandes d'accès

La page « **Mes demandes** » vous permet de suivre toutes vos demandes : accès à un site, à un plan, à un module, création d'un site ou inscription. En tête, des compteurs donnent le nombre de demandes en attente, approuvées et refusées. Dans l'« Historique des demandes », vous voyez pour chaque demande son type, sa cible, sa date, sa date de validation et son statut.

Tant qu'une demande est en attente, la colonne « Traité par » affiche le nom des personnes qui peuvent la valider (le survol d'un nom indique son rôle et son organisme). Une fois la demande traitée, elle affiche le nom de la personne qui l'a traitée. Si une demande a été refusée avec un commentaire, une icône d'information permet de le lire.

Une demande encore en attente peut être annulée : cliquez sur la croix « **Annuler la demande** », au bout de sa ligne.

!!! warning "Annuler la création d'un site"
    Un site que vous avez créé reste en attente tant qu'il n'est pas validé. Annuler cette demande **supprime définitivement le site** : une confirmation vous est demandée.

La rubrique « **Demander l'accès à d'autres modules** » liste les **modules** auxquels vous n'avez pas encore accès : un bouton « **Demander l'accès** » ouvre une fenêtre où vous justifiez votre demande (facultatif), puis « **Envoyer la demande** ». La demande apparaît ensuite « En attente », ou « Refusé » si elle a été refusée.

<div class="figure-row" markdown>
<figure markdown="span" class="figure--small">
![Onglet utilisateur - demandes](../../assets/figures/fig11.webp){ loading=lazy }
<figcaption>Figure 11 : Onglet utilisateur - demandes</figcaption>
</figure>
<figure markdown="span">
![Page Mes demandes](../../assets/figures/fig12.webp){ loading=lazy }
<figcaption>Figure 12 : Page Mes demandes</figcaption>
</figure>
</div>

## 3.3.5. Les nouveautés de CICADA

La page « **Nouveautés** », ouverte par le lien du même nom dans le menu utilisateur (votre nom, en haut à droite), résume en quelques lignes ce que chacune des dernières versions installées sur votre instance a changé pour vous, la plus récente en premier (« version en service »). Une version sans changement visible porte la mention « Corrections et améliorations de stabilité. ». Le lien « **Notes détaillées de la version** » ouvre, dans un nouvel onglet, les notes complètes publiées par RNF, plus techniques.

Après chaque mise à jour, le bandeau « **Quoi de neuf dans la version … ?** » s'affiche une fois en haut des pages, avec le bouton « **Voir les nouveautés** ». Il disparaît dès que vous ouvrez la page ou que vous le fermez par la croix, et ne revient qu'à la version suivante, sur tous vos appareils.

!!! tip "J'ai fermé le bandeau trop vite : où retrouver les nouveautés ?"
    Toujours dans la page « **Nouveautés** », par le menu utilisateur (votre nom, en haut à droite).
