# 🌿 CICADA

**CICADA** est une application web open source pour **saisir, suivre et partager les plans de gestion des aires protégées** selon la méthodologie CT88. Elle est développée par **Réserves Naturelles de France (RNF)** et la **Fédération des Conservatoires d'espaces naturels (FCEN)**, dans le cadre du programme européen LIFE Biodiv'France.

<p align="center">
  <img src="documentation/docs/assets/figures/fig01.webp" alt="Page d'accueil de CICADA" width="780" />
</p>

> 📄 Présentation du projet (contexte, objectifs, périmètre) : [Présentation_projet_CICADA_VF.pdf](docs/Présentation_projet_CICADA_VF.pdf)

---

## Par où commencer ?

| Vous voulez… | Lisez |
|---|---|
| **Utiliser CICADA** : saisir un plan, suivre ses actions, administrer un organisme ou une instance | le **Guide utilisateur** du site d'aide, servi par chaque instance sous `/aide/` ([sources](documentation/docs/index.md)) |
| **Exploiter une instance** : installer, mettre à jour, sauvegarder, brancher les e-mails, la connexion, le hub | l'onglet **Administration technique** du site d'aide : [installation](documentation/docs/administration/installation.md), [infrastructure](documentation/docs/administration/infrastructure.md), [toutes les pages](documentation/docs/administration/index.md) |
| **Intégrer l'API** : brancher une application tierce | l'onglet **API** du site d'aide : [prise en main](documentation/docs/api/prise-en-main.md), [API publique des métadonnées](documentation/docs/api/api-publique-plans.md) |
| **Développer** : corriger, ajouter une fonctionnalité | [Lancer CICADA en local](#lancer-cicada-en-local), puis [CONTRIBUTING.md](CONTRIBUTING.md) et [docs/README.md](docs/README.md) |

Une faille de sécurité ? Ne publiez pas d'issue : voir [SECURITY.md](SECURITY.md).

---

## Ce que fait CICADA

| | |
|---|---|
| **Structurer un plan de gestion** | Enjeux et facteurs clés de réussite, objectifs à long terme et opérationnels, indicateurs avec grilles de scores, actions de gestion. |
| **Programmer les actions** | Calendrier, budget et temps de travail par année ou sur la période, ventilés par organisme, type de budget ou poste ; financeurs. |
| **Suivre la réalisation** | Saisie annuelle du réalisé, planification de l'année ajustée, tableau de bord et Bilan graphique. |
| **Produire les documents** | Fiche du plan (Word), fiches action (Excel / Word), budget et RH, fiches de suivi ; classeurs réimportables. |
| **Explorer** | Recherche dans le contenu des plans validés, sur son instance ou sur toutes les instances reliées au hub. |
| **Administrer** | Organismes, sites (avec cartographie), comptes et rôles, demandes d'accès, référentiels nationaux versionnés. |

<p align="center">
  <img src="docs/assets/readme/parcours.webp" alt="Parcours d'un plan de gestion dans CICADA : liste des plans, vue d'ensemble, arborescence, fiche action, suivi des actions, Bilan" width="780" />
  <br/><sub>Un plan de gestion, de sa rédaction à son suivi</sub>
</p>

<table>
<tr>
<td width="33%" valign="top"><img src="documentation/docs/assets/figures/fig20.webp" alt="Liste des plans de gestion" /><br/><sub><a href="documentation/docs/utilisateur/notice/consulter-plans.md">Les plans de gestion</a></sub></td>
<td width="33%" valign="top"><img src="docs/assets/readme/plan.webp" alt="Vue d'ensemble d'un plan de gestion" /><br/><sub><a href="documentation/docs/referent/fiche-plan.md">Vue d'ensemble d'un plan</a></sub></td>
<td width="33%" valign="top"><img src="docs/assets/readme/arborescence.webp" alt="Tableau d'arborescence d'un plan" /><br/><sub><a href="documentation/docs/referent/tableau-arborescence.md">Arborescence : de l'enjeu à l'action</a></sub></td>
</tr>
<tr>
<td width="33%" valign="top"><img src="documentation/docs/assets/figures/fig46.webp" alt="Formulaire de saisie d'une action de gestion" /><br/><sub><a href="documentation/docs/referent/actions.md">Saisie d'une action</a></sub></td>
<td width="33%" valign="top"><img src="docs/assets/readme/fiche-action.webp" alt="Fiche d'une action de gestion" /><br/><sub><a href="documentation/docs/referent/actions.md">Fiche action</a></sub></td>
<td width="33%" valign="top"><img src="documentation/docs/assets/figures/fig51.webp" alt="Suivi des actions" /><br/><sub><a href="documentation/docs/referent/suivi.md">Suivi des actions, année par année</a></sub></td>
</tr>
<tr>
<td width="33%" valign="top"><img src="documentation/docs/assets/figures/fig53.webp" alt="Bilan de la gestion" /><br/><sub><a href="documentation/docs/referent/suivi.md">Bilan de la gestion</a></sub></td>
<td width="33%" valign="top"><img src="docs/assets/readme/exports.webp" alt="Page des exports d'un plan" /><br/><sub><a href="documentation/docs/referent/exports.md">Exports Word et Excel</a></sub></td>
<td width="33%" valign="top"><img src="documentation/docs/assets/figures/fig24.webp" alt="Exploration des données" /><br/><sub><a href="documentation/docs/utilisateur/notice/exploration.md">Exploration des données</a></sub></td>
</tr>
</table>

<sub>Cliquez sur une image pour l'agrandir, sur sa légende pour ouvrir la page du site d'aide. Toutes les captures sont prises sur le jeu d'essai (`seed_testdata`).</sub>

### Un plan de gestion dans CICADA

```mermaid
flowchart TD
    PG[Plan de gestion] --> E[Enjeu]
    PG --> F[Facteur clé de réussite]
    E --> OLT[Objectif à long terme] --> NE[Niveau d'exigence] --> IE[Indicateur d'état]
    F --> P[Facteur d'influence / pression] --> OO[Objectif opérationnel] --> RA[Résultat attendu] --> IP[Indicateur de pression]
    IE --> A[Actions de gestion]
    IP --> A
    A --> S[Suivi annuel : réalisé, Bilan]
```

---

## Architecture

```mermaid
flowchart LR
    subgraph Structures["Une instance par structure, chacune avec sa base"]
        direction TB
        I1[Instance de RNF]
        I2[Instance d'un CEN]
        I3[Instance d'une DREAL…]
    end
    Structures -.->|plans validés, si la structure y consent| HUB[Hub d'exploration<br/>recherche dans les plans de toutes les instances]
    Structures -.->|version installée, chaque nuit| SUIVI[API de suivi<br/>annonce les versions disponibles]
    Structures -.->|installation, mise à jour par bouton| APT[(Paquet Debian : dépôt APT<br/>images Docker : GHCR)]
```

Plusieurs instances (RNF, un CEN, une DREAL…) gardent chacune leur base ; le **hub** rassemble leurs index pour une exploration nationale, et chaque structure décide de partager ou non ([fonctionnement](docs/fonctionnalites/21-federation.md)). Toutes les flèches partent de l'instance : aucun service commun n'a besoin de la joindre, elle peut rester derrière un pare-feu ([liens, ports, conséquence d'une coupure](documentation/docs/administration/infrastructure.md)).

### Dans une instance

```mermaid
flowchart LR
    subgraph Instance CICADA
        NAV[Navigateur] --> FRONT[Frontend Angular<br/>Apache]
        FRONT -->|/api| WEB[Backend Django REST]
        FRONT -->|/aide| DOCS[Site d'aide MkDocs]
        WEB --> DB[(PostgreSQL + PostGIS)]
        WEB --> REDIS[(Redis)]
        REDIS --> CELERY[Celery worker + beat<br/>e-mails, tâches planifiées]
    end
    WEB -.->|publication des plans validés, si la structure y consent| HUB[Hub d'exploration fédérée]
    WEB -.->|connexion, optionnelle| ID[(UsersHub / fournisseur OpenID Connect)]
```

| Couche | Technologies |
|--------|--------------|
| Backend | Django 5.2, Django REST Framework, Celery, JWT |
| Frontend | Angular 22, Angular Material, Leaflet, design system maison ([DESIGN_SYSTEM.md](docs/guides/DESIGN_SYSTEM.md)) |
| Données | PostgreSQL 17 / PostGIS 3.5, Redis ; référentiels INPN (TaxRef, HabRef, CAMPanule), GestRef, PressRef |
| Livraison | Images Docker (GHCR), paquet Debian avec installeur web et mise à jour par bouton |

---

## Lancer CICADA en local

**Prérequis** : Docker 20.10+ avec Docker Compose v2, Git.

```bash
git clone https://github.com/RNF-SI/Cicada.git
cd Cicada
docker compose up -d                                       # plusieurs minutes au premier lancement
docker compose exec web python manage.py seed_testdata     # jeu d'essai (facultatif)
```

| Service | Adresse |
|---------|---------|
| Application | http://localhost:4200 |
| API | http://localhost:8000/api/ — Swagger : http://localhost:8000/api/docs/ |
| Administration Django | http://localhost:8000/admin/ (`admin` / `admin`) |
| E-mails capturés (Mailpit) | http://localhost:8025 |
| Site d'aide | http://localhost:8001 (`docker compose up docs`) |

Comptes du jeu d'essai : `admin@test.fr`, `referent.camargue@test.fr`, `user.rnf@test.fr`… mot de passe `Test123!` ([liste complète](docs/fonctionnalites/13-seeders.md)). Le `.env` est facultatif en développement ; pour changer un port déjà pris, copiez `.env.example` en `.env`.

Commandes du quotidien et dépannage : [docs/GUIDE_DEVELOPPEUR.md](docs/GUIDE_DEVELOPPEUR.md).

> ⚠️ Les identifiants du dépôt (`docker-compose.yml`, `.env.example`) sont **réservés au développement**. En production, l'installeur génère une `SECRET_KEY` et des mots de passe propres à l'instance.

## Installer une instance en production

Paquet Debian et installeur web, sur Debian 12+ / Ubuntu 22.04+ :

```bash
curl -fsSL https://apt.cicada.reserves-naturelles.org/install.sh | sudo bash
# puis ouvrir http://votre-serveur:4567 et suivre le formulaire
```

Les mises à jour se font ensuite par un bouton dans *Administration › Mise à jour*, avec sauvegarde vérifiée et retour automatique en cas d'échec. Détail : [guide d'installation](documentation/docs/administration/installation.md).

<p align="center">
  <img src="docs/assets/readme/mise-a-jour.webp" alt="Page Administration › Mise à jour : version installée, dernière sauvegarde, mise à jour disponible" width="600" />
</p>

---

## Licence et contact

- Licence **GPL-3.0** — voir `LICENSE`.
- Issues : https://github.com/RNF-SI/Cicada/issues

---

## 🇪🇺 Financement

<p align="center">
  <img src="frontend/src/assets/images/bloc-marque-ue-life-biodiv.jpg" alt="Cofinancé par l'Union européenne — programme LIFE — BIODIV'FRANCE" width="600" />
</p>

> **Cofinancé par l’Union européenne. Les points de vue et les opinions exprimés sont toutefois ceux des auteurs et ne reflètent pas nécessairement ceux de l’Union européenne ou de CINEA. Ni l’Union européenne ni l’autorité chargée de l’octroi de la subvention ne peuvent en être tenues pour responsables.**
>
> Réalisé dans le cadre du projet LIFE BIODIV’FRANCE<br>
> Coordonné par l’Office Français de la Biodiversité, ce projet rassemble un consortium de 31 participants. Il accompagne la mise en œuvre de la stratégie nationale pour la biodiversité en travaillant sur 5 cibles : les territoires, aires protégées, filières, citoyens et acteurs de la formation.
