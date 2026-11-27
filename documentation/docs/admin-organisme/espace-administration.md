# 5.1. Accéder à l'espace administration

Le bouton « **Administration** » de l'en-tête (et du menu latéral sur mobile) ouvre l'espace d'administration dans un nouvel onglet. Il s'affiche pour les administrateurs d'organisme, les rédacteurs généraux, le super administrateur et tout utilisateur référent d'un site ou d'un plan. Le menu utilisateur (votre nom, en haut à droite) propose aussi un raccourci « **Validations** ».

<figure markdown="span">
![Accès espace administration](../assets/figures/fig57.webp){ loading=lazy }
<figcaption>Figure 57 : Accès espace administration</figcaption>
</figure>

## 5.1.1. Le menu de l'administration

Le menu de gauche n'affiche que les pages de votre rôle, rappelé sous le titre « Administration ». Le lien « Retour à l'accueil » vous ramène à l'application, et la version de CICADA est indiquée en bas du menu.

| Page | Référent d'un site ou d'un plan | Administrateur d'organisme | Super administrateur |
|------|:---:|:---:|:---:|
| « Tableau de bord » | | | Oui |
| « Validations » ([§ 5.6](validations.md)) | Oui | Oui | Oui |
| « Utilisateurs » ([§ 5.2](utilisateurs.md)) | | Oui | Oui |
| « Organismes » ([§ 5.5](organisme.md)) | | Oui | Oui |
| « Sites » ([§ 5.3](sites.md)) | Oui | Oui | Oui |
| « Plans de gestion » ([§ 5.8](plans.md)) | Oui | Oui | Oui |
| « Orphelins » ([§ 5.7](orphelins.md)) | | Oui | Oui |

Le rédacteur général voit les mêmes pages que l'administrateur d'organisme, sur toutes les structures. Le super administrateur dispose en plus des pages propres à l'instance (rédacteurs généraux, accès aux modules, journaux, RGPD, paramètres, référentiels, mise à jour) : voir la [Notice Administrateur d'une instance](../admin-instance/index.md).

À l'ouverture, l'espace affiche la page principale de votre rôle :

- « Validations » pour un référent ;
- « Utilisateurs » pour un administrateur d'organisme ou un rédacteur général ;
- « Tableau de bord » pour le super administrateur.

## 5.1.2. Les compteurs

Une pastille à côté de « **Orphelins** » indique le nombre de sites sans utilisateur de votre organisme ([§ 5.7](orphelins.md)). Elle se met à jour toute seule et disparaît quand il n'y a plus rien à corriger.

La page « Plans de gestion » ([§ 5.8](plans.md)) affiche aussi, en tête, le nombre de plans par statut.

<figure markdown="span">
![Espace administration](../assets/figures/fig58.webp){ loading=lazy }
<figcaption>Figure 58 : Espace administration</figcaption>
</figure>

!!! tip "Pourquoi l'administration s'ouvre-t-elle dans un nouvel onglet ?"

    Pour que vous gardiez sous la main la page de l'application sur laquelle vous travailliez. Fermez l'onglet, ou cliquez sur « Retour à l'accueil », pour revenir à l'application.
