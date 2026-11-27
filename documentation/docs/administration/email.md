# Envoi des emails

CICADA envoie des emails pour les inscriptions, les demandes de validation, les notifications et la réinitialisation du mot de passe. Il passe par **le serveur SMTP de votre structure** : CICADA n'envoie rien lui-même.

```
Application (web + worker Celery) ──SMTP──▶ serveur SMTP de la structure ──▶ boîte du destinataire
```

## 1. Configurer le serveur SMTP

Le formulaire d'installation propose une section « Serveur mail (SMTP) ». Pour la renseigner ou la modifier ensuite, éditez `/var/lib/cicada/.env` :

```bash
EMAIL_HOST=smtp.votre-domaine.org
EMAIL_PORT=587
EMAIL_USE_TLS=true
EMAIL_HOST_USER=noreply@votre-domaine.org      # vide si le serveur n'exige pas d'authentification
EMAIL_HOST_PASSWORD=…
DEFAULT_FROM_EMAIL=noreply@votre-domaine.org   # adresse d'expédition
SITE_URL=https://cicada.votre-domaine.org      # adresse publique : c'est elle que portent les liens des emails
```

Puis recréez les conteneurs ([Installation § 8](installation.md#8-modifier-la-configuration)) :

```bash
cicada_compose up -d
```

Les mêmes variables valent pour le conteneur `web` et pour le worker Celery, qui envoie réellement les emails : le paquet les transmet aux deux.

| Fournisseur | `EMAIL_HOST` | `EMAIL_PORT` | `EMAIL_USE_TLS` |
|---|---|---|---|
| Microsoft 365 | `smtp.office365.com` | 587 | `true` |
| OVH | `ssl0.ovh.net` | 587 | `true` |
| Gmail (mot de passe d'application) | `smtp.gmail.com` | 587 | `true` |

!!! warning "Sans `EMAIL_HOST`, aucun email ne part"
    L'application fonctionne, mais les inscriptions, les validations et « Mot de passe oublié » n'envoient rien : un utilisateur ne peut pas réinitialiser seul son mot de passe. C'est le cas d'une instance installée sans cocher « Serveur mail (SMTP) ». Chaque message non envoyé laisse une ligne dans les journaux, avec son objet mais sans son contenu :

    ```bash
    cicada_compose logs celery-worker | grep "non envoyé"
    ```

    Dès que `EMAIL_HOST` est renseigné et les conteneurs recréés, les emails partent par SMTP. Les messages restés sans envoi ne sont pas rattrapés.

## 2. Vérifier l'envoi

Envoyez un email de test depuis le serveur :

```bash
cicada_compose exec web python manage.py sendtestemail votre-adresse@votre-domaine.org
```

Sans erreur, l'email est parti vers le serveur SMTP. S'il n'arrive pas, voir § 4.

## 3. Ce que fait CICADA en cas de panne

Les emails partent **en arrière-plan**, par le worker Celery : une page de l'application n'attend jamais le serveur SMTP.

- **Après l'enregistrement seulement** : un email n'est mis en file qu'une fois enregistrée l'action qui le provoque. Une action annulée n'envoie rien ;
- **Serveur SMTP en panne** : l'envoi est retenté après 1, 5, 15 et 30 minutes, puis toutes les 50 minutes, 8 fois en tout. Une panne d'environ 4 heures ne perd aucun email. Au-delà, l'échec est consigné (`Failed to send email…`) ;
- **Serveur qui ne répond plus** : chaque appel SMTP est limité à 15 secondes (`EMAIL_TIMEOUT`), chaque envoi à 2 minutes. Le worker n'est jamais bloqué ;
- **Worker arrêté** : les emails attendent dans la file. La page *Administration › Mise à jour* signale un worker ou un planificateur arrêté.

## 4. Dépannage

| Symptôme | Où regarder |
|---|---|
| Aucun email n'arrive | `cicada_compose logs celery-worker | grep -i mail` : erreur d'authentification, connexion refusée, délai dépassé |
| `sendtestemail` échoue | La réponse nomme la cause : adresse ou port du serveur, TLS, identifiants. Vérifiez que le serveur CICADA peut joindre le port SMTP (pare-feu) |
| Les liens des emails pointent vers `localhost` | `SITE_URL` absent ou faux dans `/var/lib/cicada/.env` |
| Les emails arrivent dans les spams | Configurez SPF, DKIM et DMARC sur le domaine d'expédition ; utilisez une adresse `DEFAULT_FROM_EMAIL` du même domaine que le serveur SMTP |

## 5. Pour les développeurs : Mailpit

En développement, **Mailpit** capture tous les emails sans les envoyer : `docker compose up -d` le lance avec le reste, et http://localhost:8025 affiche ce qui a été envoyé.

```bash
# Tests d'intégration des emails (ils passent par Mailpit)
docker compose exec web pytest tests/apps/notifications/test_email_integration.py -m email_integration -v
```

Le compte de test `test@example.com` du jeu d'essai sert aux essais d'envoi. Les gabarits sont dans `backend/apps/notifications/templates/emails/` (`base.html`, `notification.html`, `password_reset.html`, `registration_*.html`). Toute mise en file d'un email passe par `mettre_en_file_apres_commit()` (`apps/notifications/tasks.py`), jamais par `.delay()` dans une transaction.
