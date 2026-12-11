# Politique de confidentialité CICADA

## Introduction

Cette politique de confidentialité décrit comment CICADA collecte, utilise et protège vos données personnelles conformément au Règlement Général sur la Protection des Données (RGPD).

## Responsable du traitement

**RNF (Réserves Naturelles de France)**
Contact : contact@rnf.fr

## Données collectées

### Données de suivi de l'instance (collectées sans consentement)

Les données suivantes sont collectées pour le suivi des instances :

- **Token d'instance** : Identifiant unique (UUID) généré automatiquement
- **Version de l'application** : Version installée de CICADA
- **Adresse IP** : Adresse IP publique de l'instance
- **Heartbeat** : Date et heure du dernier signal de vie
- **État technique des services** : santé de chaque conteneur de l'instance, âge du dernier battement des tâches de fond, résultat de la dernière sauvegarde (aucune donnée de l'application, aucune donnée personnelle)
- **Statut** : Indique si l'instance est active ou non
- **Nom de l'organisme** qui exploite l'instance, demandé à l'installation. C'est le nom d'une personne morale (association, conservatoire, collectivité…), pas celui d'une personne : le formulaire demande de ne pas y saisir le nom d'un individu

Ces données décrivent une instance et l'organisme qui l'exploite ; elles ne visent pas à identifier une personne physique. Elles sont collectées dans le cadre de l'intérêt légitime du responsable du traitement pour :
- Assurer le suivi technique des instances
- Détecter les problèmes techniques
- Informer les utilisateurs des mises à jour disponibles
- Savoir quels organismes utilisent CICADA

Le nom de l'organisme se corrige depuis *Administration › Mise à jour*, bloc « Faire connaître votre structure à RNF ».

### Personne à prévenir (collectée uniquement avec consentement)

Les données suivantes sont collectées **uniquement si vous donnez votre consentement**, lors de l'installation (case du formulaire, décochée par défaut) ou plus tard depuis *Administration › Mise à jour*, bloc « Faire connaître votre structure à RNF » :

- **Nom de la personne à prévenir**
- **Adresse e-mail de contact**

Ces données servent uniquement à joindre la structure au sujet de son instance, par exemple pour la prévenir d'une mise à jour de sécurité ou d'un incident. Elles ne servent à aucun autre usage.

## Base légale du traitement

- **Données de suivi de l'instance**, nom de l'organisme compris : Intérêt légitime (article 6.1.f du RGPD)
- **Personne à prévenir** : Consentement (article 6.1.a du RGPD)

## Durée de conservation

- **Données de suivi de l'instance** : Conservées tant que l'instance est active, puis supprimées après 1 an d'inactivité
- **Personne à prévenir** : Conservée tant que le consentement est donné, supprimée immédiatement en cas de retrait du consentement

## Vos droits

Conformément au RGPD, vous disposez des droits suivants :

### Droit d'accès (article 15)

Vous pouvez accéder à toutes les données collectées sur votre instance via l'API :

```bash
curl -H "X-Instance-Token: VOTRE_TOKEN" \
     https://tracking.cicada.reserves-naturelles.org/api/instances/me/
```

### Droit de rectification (article 16)

Vous pouvez modifier la personne à prévenir, comme le nom de l'organisme, depuis *Administration › Mise à jour*, bloc « Faire connaître votre structure à RNF » (« Enregistrer »), ou en contactant les mainteneurs.

### Droit à l'effacement (article 17)

Vous pouvez demander la suppression de vos données personnelles à tout moment :

1. Depuis *Administration › Mise à jour*, bloc « Faire connaître votre structure à RNF » : décochez la case « J'autorise RNF à conserver le nom et l'adresse e-mail d'une personne à prévenir », puis « Enregistrer »
2. Via l'API : `DELETE /api/instances/me/`, qui efface aussi le nom de l'organisme

**Note** : La suppression des données personnelles n'affecte pas les données de suivi de l'instance (token, version, heartbeat, nom de l'organisme) qui continuent d'être collectées. Le nom de l'organisme n'est pas une donnée personnelle ; pour le faire retirer, contactez les mainteneurs.

### Droit d'opposition (article 21)

Vous pouvez vous opposer au traitement des données de la personne à prévenir en retirant votre consentement à tout moment.

### Droit à la portabilité (article 20)

Vous pouvez demander une copie de vos données dans un format structuré.

### Droit de limitation (article 18)

Vous pouvez demander la limitation du traitement de vos données.

## Exercer vos droits

Pour exercer vos droits, contactez :

- **Email** : contact@rnf.fr
- **API** : Via les endpoints décrits ci-dessus
- **Interface** : Via *Administration › Mise à jour*, bloc « Faire connaître votre structure à RNF », dans votre instance CICADA

## Sécurité des données

Les données sont stockées sur des serveurs sécurisés avec :
- Chiffrement des connexions (HTTPS)
- Authentification par token unique par instance
- Accès restreint aux données
- Sauvegardes régulières

## Transfert de données

Les données sont stockées et traitées au sein de l'Union Européenne. Aucun transfert vers des pays tiers n'est effectué.

## Cookies et traceurs

L'API de suivi n'utilise pas de cookies. L'authentification se fait via un token unique transmis dans les en-têtes HTTP.

### Mesure d'audience (Matomo, optionnelle)

Chaque instance peut activer une mesure d'audience **Matomo** (Administration > Paramètres > Mesure d'audience). Elle est **désactivée par défaut** et les statistiques partent vers le serveur Matomo **choisi par la structure qui exploite l'instance**, qui en est alors responsable de traitement.

- **Sans cookie** : le traceur est configuré avec `disableCookies`, ce qui permet l'exemption de consentement prévue par la CNIL pour la mesure d'audience.
- **Ce qui est mesuré** : les pages consultées (leur adresse peut contenir le nom d'un plan de gestion) et les actions principales — création et changement de statut des plans, nouvelles versions, exports, validations, recherches dans l'exploration des données (mots-clés saisis).
- **Ce qui n'est jamais transmis** : identifiant, nom ou adresse email de l'utilisateur.
- **À la charge de la structure** : anonymiser les adresses IP dans son serveur Matomo et mentionner la mesure d'audience dans les mentions légales de son instance.

Détails de configuration : [Mesure d'audience](../../documentation/docs/administration/mesure-audience.md).

## Modifications de la politique

Cette politique peut être modifiée. La version actuelle est toujours disponible sur :
https://github.com/RNF-SI/Cicada/blob/main/docs/PRIVACY_POLICY.md

## Contact

Pour toute question concernant cette politique de confidentialité :

**RNF (Réserves Naturelles de France)**
Email : contact@rnf.fr

## Autorité de contrôle

Vous avez le droit d'introduire une réclamation auprès de la CNIL (Commission Nationale de l'Informatique et des Libertés) :

- Site web : https://www.cnil.fr
- Adresse : 3 Place de Fontenoy - TSA 80715, 75334 PARIS CEDEX 07
