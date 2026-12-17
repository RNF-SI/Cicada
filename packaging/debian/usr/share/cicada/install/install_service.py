#!/usr/bin/env python3
"""
Service d'installation pour CICADA
"""
import os
import re
import subprocess
import json
import secrets
import requests
from pathlib import Path
from datetime import datetime


def get_tracking_api_url():
    """URL de l'API de suivi : variable d'environnement TRACKING_API_URL
    (surcharge : tests, dev), sinon /etc/cicada/cicada.conf, sinon défaut."""
    import configparser

    if os.environ.get('TRACKING_API_URL'):
        return os.environ['TRACKING_API_URL']
    if os.path.exists('/etc/cicada/cicada.conf'):
        config = configparser.ConfigParser()
        config.read('/etc/cicada/cicada.conf')
        return config.get('CICADA', 'TRACKING_API_URL')
    return 'https://tracking.cicada.reserves-naturelles.org/api'


DEFAULT_HUB_URL = 'https://hub.cicada.reserves-naturelles.org'


def public_urls(data):
    """(adresse publique, adresse d'accès direct) de l'application.

    - Traefik : https://domaine, les deux sont identiques.
    - Apache/Nginx (`public_access`) : le serveur web publie le site sur les ports
      standard, donc sans le port du frontend — `https` (défaut, certificat
      certbot) ou `http`. `port` : pas de virtual host, on accède directement
      au port du frontend (essais).

    L'adresse publique devient SITE_URL : c'est elle que portent les liens des
    e-mails. Auparavant, le mode Apache écrivait toujours http://domaine:port,
    faux derrière un Apache en HTTPS.
    """
    domain = data['domain']
    if data.get('use_traefik') in (True, 'true', '1'):
        url = f"https://{domain}"
        return url, url
    try:
        port = int(data.get('frontend_port', 80))
    except (TypeError, ValueError):
        port = 80
    direct = f"http://{domain}" + (f":{port}" if port != 80 else "")
    access = data.get('public_access') or 'https'
    if access == 'port':
        return direct, direct
    return f"{'http' if access == 'http' else 'https'}://{domain}", direct


def default_modules_origin(data, site_url):
    """Origine dédiée proposée par défaut pour l'encadrement isolé des modules Docker.

    Exige un vrai nom de domaine DNS (ex. `cicada.exemple.org` -> `https://modules.cicada.exemple.org`).
    Pour une adresse IP brute ou `localhost`, laisse vide afin que l'administrateur
    renseigne explicitement un hôte distinct lorsqu'il active des modules externes.
    """
    explicit = str(data.get('modules_origin') or '').strip().rstrip('/')
    if explicit:
        return explicit
    domain = str(data.get('domain') or '').strip().lower()
    if not domain or '.' not in domain or re.fullmatch(r'[\d.]+', domain) or ':' in domain:
        return ''
    from urllib.parse import urlparse
    parsed = urlparse(site_url)
    scheme = parsed.scheme or 'https'
    port_suffix = f':{parsed.port}' if parsed.port else ''
    return f'{scheme}://modules.{domain}{port_suffix}'


def get_hub_url():
    """URL du hub d'exploration fédérée proposée par défaut dans le formulaire :
    variable d'environnement HUB_URL (surcharge : tests, dev), sinon
    /etc/cicada/cicada.conf, sinon défaut. Il n'y a qu'un hub, hébergé par RNF.

    cicada.conf est un conffile : une instance installée avant l'ajout de la
    clé garde son ancien fichier, d'où le repli plutôt qu'une erreur."""
    import configparser

    if os.environ.get('HUB_URL'):
        return os.environ['HUB_URL'].rstrip('/')
    if os.path.exists('/etc/cicada/cicada.conf'):
        config = configparser.ConfigParser()
        config.read('/etc/cicada/cicada.conf')
        return config.get('CICADA', 'HUB_URL', fallback=DEFAULT_HUB_URL).rstrip('/')
    return DEFAULT_HUB_URL



#: Création du super admin, dans le conteneur web. Les valeurs arrivent en JSON
#: sur l'entrée standard (jamais dans le code), le mot de passe passe les mêmes
#: validateurs que l'application.
SCRIPT_SUPER_ADMIN = """
import json, sys
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from apps.users.models import Role
d = json.loads(sys.stdin.read())
try:
    validate_password(d['password'])
except ValidationError as e:
    print('ERREUR mot de passe : ' + ' '.join(e.messages))
    raise SystemExit(1)
user = Role.objects.filter(email__iexact=d['email']).first()
if user is None:
    user = Role.objects.create_superuser(
        email=d['email'], password=d['password'],
        nom_role=d['nom'], prenom_role=d['prenom'], active=True)
else:
    user.set_password(d['password'])
    user.role_level = 'super_admin'
    user.is_superuser = user.is_staff = user.active = True
    user.nom_role, user.prenom_role = d['nom'], d['prenom']
    user.save()
print('Superuser créé avec succès: ' + user.email)
"""

class InstallService:
    def __init__(self):
        self.status_file = Path("/var/lib/cicada/install_status.json")
        self.lock_file = Path("/var/lib/cicada/.install_lock")

    def is_installed(self):
        return self.lock_file.exists()

    def get_status(self):
        if self.status_file.exists():
            return json.loads(self.status_file.read_text())
        return {'status': 'not_started', 'steps': []}

    def update_status(self, status, message="", step_name=None, step_status=None):
        """
        Met à jour le statut de l'installation.
        
        Args:
            status: 'not_started', 'in_progress', 'completed', 'failed'
            message: Message général
            step_name: Nom de l'étape (ex: 'db', 'redis', 'web', 'frontend')
            step_status: 'pending', 'running', 'completed', 'failed'
        """
        current_status = self.get_status()
        steps = current_status.get('steps', [])
        
        # Mettre à jour ou ajouter l'étape
        if step_name:
            step_index = next((i for i, s in enumerate(steps) if s['name'] == step_name), -1)
            if step_index >= 0:
                steps[step_index]['status'] = step_status
                steps[step_index]['message'] = message
            else:
                steps.append({
                    'name': step_name,
                    'status': step_status,
                    'message': message
                })
        
        self.status_file.write_text(json.dumps({
            'status': status,
            'message': message,
            'steps': steps,
            'timestamp': datetime.now().isoformat()
        }))

    def run_installation(self, data):
        try:
            self.update_status('in_progress', 'Validation des données...')

            # 1. Valider les données
            errors = self.validate_data(data)
            if errors:
                return {'success': False, 'errors': errors}

            # 1.5. Base existante : la vérifier AVANT de lancer quoi que ce soit.
            # Sinon l'échec n'apparaît qu'au démarrage de l'application, des
            # minutes plus tard, sous forme d'erreur de connexion dans ses logs.
            if data.get('db_type') == 'existing':
                self.update_status('in_progress', 'Vérification de la base PostgreSQL...', 'db', 'running')
                checks = self.test_database(data)
                blocking = [c for c in checks if c['status'] == 'error']
                if blocking:
                    self.update_status('failed', blocking[0]['label'], 'db', 'failed')
                    return {'success': False, 'error': self.format_db_errors(blocking)}

            # 1.6. Une base Docker existe déjà (installation antérieure dont le
            # .env a disparu) : la réinstaller tirerait un nouveau mot de passe,
            # qui ne correspond plus au volume, et une nouvelle SECRET_KEY, qui
            # rend illisibles les secrets chiffrés en base. Refus explicite.
            if data.get('db_type', 'docker') == 'docker' and self.base_docker_existante():
                message = (
                    "Une base CICADA existe déjà sur ce serveur (volume Docker « postgres_data »). "
                    "Réinstaller la rendrait inutilisable : restaurez plutôt /var/lib/cicada/.env "
                    "depuis sa sauvegarde (guide d'installation, « Restaurer »). Pour repartir "
                    "de zéro, supprimez d'abord ce volume, en connaissance de cause."
                )
                self.update_status('failed', message)
                return {'success': False, 'error': message}

            # 2. Générer les secrets
            self.update_status('in_progress', 'Génération des secrets...')
            secrets_data = self.generate_secrets(data)

            # 3. Créer le fichier .env
            self.update_status('in_progress', 'Configuration de l\'environnement...')
            self.create_env_file(data, secrets_data)
            
            # 3.5. Générer le docker-compose.yml adapté
            self.update_status('in_progress', 'Configuration de Docker Compose...')
            self.generate_docker_compose(data)

            # 4. Lancer Docker Compose
            self.update_status('in_progress', 'Démarrage des conteneurs Docker...')
            self.start_docker()

            # 5. Créer le superutilisateur
            self.update_status('in_progress', 'Création du compte administrateur...')
            self.create_superuser(data)

            # 6. Enregistrer l'instance (non bloquant - ne doit jamais bloquer l'installation)
            self.update_status('in_progress', 'Enregistrement de l\'instance (optionnel)...')
            try:
                self.register_instance(data)
            except Exception:
                # Ne jamais bloquer l'installation si l'API est indisponible
                # L'enregistrement pourra se faire plus tard via le heartbeat
                pass

            # 7. Finaliser
            self.update_status('completed', 'Installation terminée !')
            self.lock_file.touch()

            return {
                'success': True,
                'redirect_url': self._build_final_url(data)
            }

        except Exception as e:
            self.update_status('failed', str(e))
            return {'success': False, 'error': str(e)}

    def base_docker_existante(self):
        """Vrai si un volume de base CICADA (Compose, « postgres_data ») existe."""
        docker_cmd = self._find_docker_command()
        if not docker_cmd:
            return False
        try:
            sortie = subprocess.run(
                [docker_cmd, 'volume', 'ls', '-q',
                 '--filter', 'label=com.docker.compose.volume=postgres_data'],
                capture_output=True, text=True, timeout=30,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return sortie.returncode == 0 and bool(sortie.stdout.strip())

    def validate_data(self, data):
        errors = []
        required = ['admin_email', 'admin_password', 'admin_nom',
                    'admin_prenom', 'domain', 'db_password']
        for field in required:
            if not data.get(field):
                errors.append(f"Le champ {field} est requis")
        organisme = str(data.get('structure_name') or '').strip()
        if not organisme:
            errors.append("Indiquez le nom de votre organisme.")
        elif len(organisme) > 200:
            errors.append("Le nom de votre organisme ne peut pas dépasser 200 caractères.")
        if data.get('admin_password') and len(data['admin_password']) < 10:
            # Même règle que l'application (validateurs Django, 10 caractères).
            errors.append("Le mot de passe du super administrateur doit compter au moins 10 caractères.")
        if data.get('use_traefik'):
            if not data.get('acme_email'):
                errors.append("L'email Let's Encrypt (ACME) est requis lorsque Traefik est activé.")
        if data.get('smtp_enabled'):
            smtp_required = ['smtp_host', 'smtp_port', 'default_from_email']
            for field in smtp_required:
                if not data.get(field):
                    errors.append(f"Le champ {field} est requis lorsque SMTP est activé.")
            if data.get('smtp_use_auth'):
                if not data.get('smtp_user'):
                    errors.append("Le champ smtp_user est requis lorsque l'authentification SMTP est activée.")
                if not data.get('smtp_password'):
                    errors.append("Le champ smtp_password est requis lorsque l'authentification SMTP est activée.")
        if data.get('auth_provider') == 'geonature':
            for champ, libelle in (('usershub_db_host', "l'hôte de la base UsersHub"),
                                   ('usershub_db_name', 'le nom de la base UsersHub'),
                                   ('usershub_db_user', 'le compte de lecture UsersHub'),
                                   ('usershub_db_password', 'le mot de passe du compte de lecture UsersHub'),
                                   ('geonature_auth_code_application',
                                    "le code de l'application CICADA dans UsersHub")):
                if not str(data.get(champ) or '').strip():
                    errors.append(f"Indiquez {libelle}.")
            if re.search(r'[,\s]', (data.get('usershub_db_host') or '').strip()):
                errors.append("Hôte de la base UsersHub : une seule adresse.")
        if data.get('federation_enabled'):
            identifiant = (data.get('federation_instance_id') or '').strip()
            if not identifiant:
                errors.append(
                    "L'identifiant d'instance est requis pour rejoindre "
                    "l'exploration fédérée."
                )
            elif not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,49}', identifiant):
                # Cet identifiant apparaît dans la référence publique d'un plan
                # (« rnf:camargue ») et entre dans toutes les clés d'unicité de
                # l'index agrégé. Il est par ailleurs IMMUABLE : le valider ici
                # évite d'avoir à le corriger quand il est trop tard.
                errors.append(
                    "L'identifiant d'instance doit être en minuscules, sans "
                    "espaces ni accents (lettres, chiffres et tirets), et "
                    "commencer par une lettre ou un chiffre — par exemple "
                    "« rnf » ou « cen-aura »."
                )
            if not (data.get('federation_instance_label') or '').strip():
                errors.append(
                    "Le nom affiché de l'instance est requis pour rejoindre "
                    "l'exploration fédérée : c'est lui, et non l'identifiant, "
                    "qui apparaît chez les autres structures comme provenance "
                    "de vos plans."
                )
            if not data.get('federation_hub_url'):
                errors.append("L'URL du hub est requise pour rejoindre l'exploration fédérée.")
            # Les jetons sont FACULTATIFS (#696) : le cas courant est de les
            # laisser vides et de demander l'adhésion depuis Administration >
            # Paramètres, une fois l'installation terminée. L'instance tire
            # alors elle-même ses jetons et n'en envoie que les empreintes : le
            # jeton du hub ne voyage jamais. Ils ne se saisissent ici que si RNF
            # les a remis (raccordement manuel, banc d'essai).
            # Seule exigence : un jeton de dépôt saisi pour relayer l'exploration
            # sans jeton de lecture produirait un relais voué au refus du hub.
            if (data.get('federation_push_token') and data.get('federation_relay')
                    and not data.get('federation_read_token')):
                errors.append(
                    "Le jeton de lecture est requis pour que l'exploration soit "
                    "servie par le hub, dès lors qu'un jeton de dépôt est saisi."
                )
        return errors

    def generate_secrets(self, data):
        return {
            'secret_key': secrets.token_urlsafe(50),
            'db_password': data.get('db_password') or secrets.token_urlsafe(32),
            'redis_password': data.get('redis_password') or secrets.token_urlsafe(32),
            'module_agent_token': secrets.token_urlsafe(32),
        }

    def create_env_file(self, data, secrets_data):
        token = Path("/etc/cicada/instance_token").read_text().strip()
        tracking_api_url = get_tracking_api_url()
        
        # Utiliser les paramètres fournis par l'utilisateur
        db_name = data.get('db_name', 'cicada')
        db_user = data.get('db_user', 'cicada_user')
        db_password = secrets_data.get('db_password', secrets_data.get('db_password'))
        db_host = data.get('db_host', 'db')
        db_port = data.get('db_port', 5432)
        db_type = data.get('db_type', 'docker')
        if db_type == 'existing':
            db_host = self.container_db_host(db_host.strip())

        try:
            frontend_port = int(data.get('frontend_port', 80))
        except (TypeError, ValueError):
            frontend_port = 80
        use_traefik = data.get('use_traefik') in (True, 'true', '1')

        site_url, direct_url = public_urls(data)
        modules_origin = default_modules_origin(data, site_url)
        # L'accès direct par le port reste autorisé : c'est par lui que l'on
        # vérifie l'application avant d'avoir configuré le virtual host.
        cors_origins = ','.join(dict.fromkeys([site_url, direct_url]))
        cicada_version = self.get_version()
        smtp_enabled = data.get('smtp_enabled') in (True, 'true', '1')
        smtp_use_auth = data.get('smtp_use_auth') in (True, 'true', '1')
        smtp_use_tls = data.get('smtp_use_tls') in (True, 'true', '1')

        env_lines = [
            f"SECRET_KEY={secrets_data['secret_key']}",
            "DEBUG=False",
            f"ALLOWED_HOSTS={data['domain']},localhost,127.0.0.1,web",
            f"CORS_ALLOWED_ORIGINS={cors_origins}",
            f"CICADA_VERSION={cicada_version}",
            "",
            f"POSTGRES_DB={db_name}",
            f"POSTGRES_USER={db_user}",
            f"POSTGRES_PASSWORD={db_password}",
            f"POSTGRES_HOST={db_host}",
            f"POSTGRES_PORT={db_port}",
            f"POSTGRES_SSLMODE={self.db_sslmode(data, db_type)}",
            f"DB_TYPE={db_type}",
            "",
            # Redis est le conteneur `redis` du paquet (port 6379 interne) :
            # seul son mot de passe se règle (#903).
            f"REDIS_PASSWORD={secrets_data['redis_password']}",
            "",
            f"FRONTEND_PORT={frontend_port}",
            "",
            f"SITE_URL={site_url}",
            "",
            f"EMAIL_BACKEND={'django.core.mail.backends.smtp.EmailBackend' if smtp_enabled else 'django.core.mail.backends.console.EmailBackend'}",
            f"EMAIL_HOST={data.get('smtp_host', '').strip() if smtp_enabled else ''}",
            f"EMAIL_PORT={data.get('smtp_port', 587) if smtp_enabled else 587}",
            f"EMAIL_USE_TLS={'true' if smtp_enabled and smtp_use_tls else 'false'}",
            f"EMAIL_HOST_USER={data.get('smtp_user', '').strip() if smtp_enabled and smtp_use_auth else ''}",
            f"EMAIL_HOST_PASSWORD={data.get('smtp_password', '').strip() if smtp_enabled and smtp_use_auth else ''}",
            f"DEFAULT_FROM_EMAIL={data.get('default_from_email', 'noreply@cicada.fr').strip() if smtp_enabled else 'noreply@cicada.fr'}",
            "",
            f"INSTANCE_TOKEN={token}",
            f"TRACKING_API_URL={tracking_api_url}",
            "",
            f"CICADA_MODULE_AGENT_TOKEN={secrets_data['module_agent_token']}",
            f"CICADA_MODULES_ORIGIN={modules_origin}",
            "CICADA_ALLOW_SAME_ORIGIN_MODULES=false",
        ]
        # --- Exploration fédérée (#636) ---
        # Toujours écrites, vides si la fédération n'est pas configurée : une
        # ligne vide se complète après coup dans /var/lib/cicada/.env, une ligne
        # absente ne se devine pas.
        federation = data.get('federation_enabled') in (True, 'true', '1')
        relais = federation and data.get('federation_relay') in (True, 'true', '1')
        env_lines.extend([
            "",
            f"CICADA_INSTANCE_ID={(data.get('federation_instance_id') or '').strip() if federation else ''}",
            f"CICADA_INSTANCE_LABEL={(data.get('federation_instance_label') or '').strip() if federation else ''}",
            f"CICADA_PUBLIC_URL={site_url if federation else ''}",
            f"CICADA_HUB_URL={(data.get('federation_hub_url') or '').strip().rstrip('/') if federation else ''}",
            f"CICADA_HUB_PUSH_TOKEN={(data.get('federation_push_token') or '').strip() if federation else ''}",
            f"CICADA_HUB_READ_TOKEN={(data.get('federation_read_token') or '').strip() if federation else ''}",
            f"CICADA_EXPLORATION_SOURCE={'hub' if relais else 'local'}",
            "CICADA_HUB_PUSH_AUTO=true",
        ])

        # --- Mode de connexion (#689) : un seul à la fois ---
        # Variables GeoNature toujours écrites (vides en mode local) : une ligne
        # vide se complète après coup, une ligne absente ne se devine pas.
        geonature = data.get('auth_provider') == 'geonature'
        # #764 — comptes vérifiés dans la base UsersHub (droit sur l'application
        # CICADA).
        par_base = geonature
        usershub_host = (data.get('usershub_db_host') or '').strip() if par_base else ''
        env_lines.extend([
            "",
            f"AUTH_PROVIDER={'geonature' if geonature else 'local'}",
            f"GEONATURE_AUTH_LIBELLE={(data.get('geonature_auth_libelle') or 'GeoNature').strip() if geonature else 'GeoNature'}",
            f"GEONATURE_AUTH_ORGANISMES_EXCLUS={(data.get('geonature_auth_organismes_exclus') or '').replace(' ', '') if geonature else ''}",
            f"GEONATURE_AUTH_CODE_APPLICATION={(data.get('geonature_auth_code_application') or '').strip() if par_base else ''}",
            # Base sur ce serveur : joint par les conteneurs via host.docker.internal
            f"USERSHUB_DB_HOST={self.container_db_host(usershub_host) if usershub_host else ''}",
            f"USERSHUB_DB_PORT={str(data.get('usershub_db_port') or 5432).strip() if par_base else 5432}",
            f"USERSHUB_DB_NAME={(data.get('usershub_db_name') or '').strip() if par_base else ''}",
            f"USERSHUB_DB_USER={(data.get('usershub_db_user') or '').strip() if par_base else ''}",
            f"USERSHUB_DB_PASSWORD={data.get('usershub_db_password') or '' if par_base else ''}",
            f"USERSHUB_DB_SSLMODE={self.usershub_sslmode(data, usershub_host) if usershub_host else 'prefer'}",
            f"USERSHUB_DB_SSLROOTCERT={'/etc/cicada/usershub/ca.crt' if usershub_host and self.usershub_sslmode(data, usershub_host).startswith('verify') else ''}",
        ])

        if use_traefik:
            env_lines.extend([
                "",
                "TRAEFIK_ENABLED=true",
                f"CICADA_DOMAIN={data['domain']}",
                f"ACME_EMAIL={data.get('acme_email', '').strip()}",
            ])
            thp = data.get('traefik_http_port', '').strip()
            thsp = data.get('traefik_https_port', '').strip()
            if thp:
                env_lines.append(f"TRAEFIK_HTTP_PORT={thp}")
            if thsp:
                env_lines.append(f"TRAEFIK_HTTPS_PORT={thsp}")
            # Traefik envoie /api à Django ; derrière un Apache / Nginx
            # (ports déplacés), un proxy de plus.
            env_lines.append(f"NUM_PROXIES={2 if (thp or thsp) else 1}")
            env_lines.append("ENABLE_SSL=true")
        else:
            env_lines.append("")
            env_lines.append("TRAEFIK_ENABLED=false")
            # Proxys devant Django, dont il saute autant d'adresses dans
            # X-Forwarded-For pour lire celle du client (limite des essais de
            # connexion) : Apache / Nginx d'entrée + Apache du conteneur, ou,
            # en accès direct au port, l'Apache du conteneur seul. Un proxy de
            # trop, et c'est une adresse fournie par le client qui est lue.
            acces_direct = data.get('public_access') == 'port'
            env_lines.append(f"NUM_PROXIES={1 if acces_direct else 2}")
            # Cookies sécurisés et HSTS côté application quand le site est
            # publié en HTTPS (certificat sur l'Apache / Nginx d'entrée).
            https = (data.get('public_access') or 'https') == 'https'
            env_lines.append(f"ENABLE_SSL={'true' if https else 'false'}")

        env_path = Path("/var/lib/cicada/.env")
        env_path.touch(mode=0o600, exist_ok=True)
        env_path.chmod(0o600)  # secrets : root seul (le fichier pouvait préexister)
        env_path.write_text("\n".join(env_lines) + "\n")

    def generate_docker_compose(self, data):
        """
        Génère un docker-compose.yml adapté selon le type de base de données choisi.
        Si db_type=existing, on n'utilise pas le profile with-db pour ne pas démarrer le conteneur db.
        """
        db_type = data.get('db_type', 'docker')
        
        # Le docker-compose.yml de base utilise déjà des profiles
        # On n'a qu'à s'assurer d'utiliser le bon profile lors du démarrage
        # Pas besoin de modifier le fichier, on utilisera --profile avec-db ou non
        
        # Sauvegarder le type de DB pour le démarrage
        Path("/var/lib/cicada/db_type").write_text(db_type)

    def start_docker(self):
        # Vérifier que Docker est disponible
        docker_cmd = self._find_docker_command()
        if not docker_cmd:
            raise Exception("Docker n'est pas installé ou n'est pas dans le PATH. Veuillez installer Docker avant de continuer.")
        
        # Vérifier que docker compose est disponible
        try:
            result = subprocess.run(
                [docker_cmd, 'compose', 'version'],
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode != 0:
                raise Exception("Docker Compose n'est pas disponible. Veuillez installer docker-compose-plugin.")
        except FileNotFoundError:
            raise Exception("Docker Compose n'est pas disponible. Veuillez installer docker-compose-plugin.")
        
        # Lire le type de DB et Traefik depuis le fichier .env
        env_file = '/var/lib/cicada/.env'
        db_type = 'docker'
        traefik_enabled = False
        if Path(env_file).exists():
            env_content = Path(env_file).read_text()
            for line in env_content.splitlines():
                if line.startswith('DB_TYPE='):
                    db_type = line.split('=', 1)[1].strip()
                elif line.startswith('TRAEFIK_ENABLED='):
                    traefik_enabled = line.split('=', 1)[1].strip().lower() in ('true', '1', 'yes')

        # Initialiser les étapes selon le type de DB
        if db_type == 'docker':
            self.update_status('in_progress', 'Démarrage des conteneurs...', 'db', 'running')
        else:
            self.update_status('in_progress', 'Utilisation d\'une instance PostgreSQL existante', 'db', 'completed')
        self.update_status('in_progress', 'Démarrage des conteneurs...', 'redis', 'pending')
        self.update_status('in_progress', 'Démarrage des conteneurs...', 'web', 'pending')
        self.update_status('in_progress', 'Démarrage des conteneurs...', 'frontend', 'pending')

        # Vérifier que les fichiers compose sont présents
        compose_dir = '/usr/share/cicada'
        compose_base = f'{compose_dir}/docker-compose.yml'
        compose_db = f'{compose_dir}/docker-compose.db.yml'
        compose_traefik = f'{compose_dir}/docker-compose.traefik.yml'
        compose_frontend_ports = f'{compose_dir}/docker-compose.frontend-ports.yml'
        if not Path(compose_base).exists():
            raise Exception("Le fichier docker-compose.yml est absent. Vérifiez l'installation du package.")
        init_sql = Path(f"{compose_dir}/docker/postgres/init.sql")
        if db_type == 'docker' and not init_sql.exists():
            raise Exception("Le fichier docker/postgres/init.sql est absent. Vérifiez l'installation du package.")
        if db_type == 'docker' and not Path(compose_db).exists():
            raise Exception("Le fichier docker-compose.db.yml est absent. Vérifiez l'installation du package.")
        if traefik_enabled and not Path(compose_traefik).exists():
            raise Exception("Le fichier docker-compose.traefik.yml est absent. Vérifiez l'installation du package.")
        if not traefik_enabled and not Path(compose_frontend_ports).exists():
            raise Exception("Le fichier docker-compose.frontend-ports.yml est absent. Vérifiez l'installation du package.")

        # Liste des fichiers compose : base + db si docker + (traefik OU frontend-ports)
        # Sans Traefik, on charge frontend-ports pour exposer le port du frontend.
        # Avec Traefik, pas de frontend-ports (Traefik route vers le frontend en interne).
        compose_files = [compose_base]
        if db_type == 'docker':
            compose_files.append(compose_db)
        if traefik_enabled:
            compose_files.append(compose_traefik)
        else:
            compose_files.append(compose_frontend_ports)
        compose_f_args = []
        for f in compose_files:
            compose_f_args.extend(['-f', f])

        # Télécharger les images pré-buildées (GHCR)
        self.update_status('in_progress', 'Téléchargement des images Docker...', 'web', 'running')
        pull_cmd = [docker_cmd, 'compose'] + compose_f_args + ['--env-file', env_file, 'pull']
        pull_result = subprocess.run(
            pull_cmd,
            cwd=compose_dir,
            capture_output=True,
            text=True,
            timeout=600  # 10 minutes max pour le pull
        )
        if pull_result.returncode != 0:
            error_msg = pull_result.stderr or pull_result.stdout
            if 'timeout' in error_msg.lower() or 'failed to resolve' in error_msg.lower() or 'dial tcp' in error_msg.lower():
                self.update_status('in_progress', 'Erreur réseau lors du téléchargement des images. Vérifiez votre connexion Internet.', 'web', 'failed')
                raise Exception(
                    "Erreur réseau lors du téléchargement des images. Assurez-vous que Docker peut accéder à ghcr.io (GitHub Container Registry).\n" + error_msg
                )
            self.update_status('in_progress', f'Erreur lors du téléchargement: {error_msg}', 'web', 'failed')
            raise Exception(f"Erreur lors du téléchargement des images: {error_msg}")

        # Lancer docker compose (même liste de fichiers que pour pull)
        # Timeout court (2 min) : si dépassé, les conteneurs tournent déjà ; la boucle d'attente ci-dessous
        # prendra le relais et mettra à jour l'interface pendant qu'ils deviennent healthy.
        self.update_status('in_progress', 'Lancement de Docker Compose...')
        compose_cmd = [docker_cmd, 'compose'] + compose_f_args + ['--env-file', env_file, 'up', '-d']
        try:
            result = subprocess.run(
                compose_cmd,
                cwd=compose_dir,
                capture_output=True,
                text=True,
                timeout=120,
            )
            err = (result.stderr or "").strip() or (result.stdout or "").strip()
            if result.returncode != 0 and 'is unhealthy' in err:
                # Compose abandonne quand web ne devient pas healthy (frontend et
                # celery en dépendent). Les conteneurs existent : la boucle
                # d'attente ci-dessous produit un diagnostic lisible (logs web).
                pass
            elif result.returncode != 0:
                self.update_status('in_progress', f'Erreur Docker Compose: {err[:200]}', 'web', 'failed')
                msg = f"Échec du démarrage des conteneurs (code {result.returncode}).\n\nSortie:\n{result.stdout or '(vide)'}\n\nErreur:\n{result.stderr or '(vide)'}"
                if "address already in use" in err.lower() or ("bind" in err.lower() and "port" in err.lower()):
                    if traefik_enabled:
                        msg += "\n\n→ Les ports 80 et/ou 443 sont déjà utilisés (ex. par Apache/Nginx). Avec Traefik activé, indiquez des ports alternatifs dans le formulaire : « Port HTTP Traefik » (ex. 8080) et « Port HTTPS Traefik » (ex. 8443), puis relancez l'installation."
                    else:
                        msg += "\n\n→ Le port choisi (ex. frontend) est déjà utilisé. Choisissez un autre port dans le formulaire (ex. 8080, 4201) puis relancez l'installation."
                raise Exception(msg)
        except subprocess.TimeoutExpired:
            # up -d a dépassé 2 min (Compose attend les healthchecks). Les conteneurs tournent déjà.
            # On continue vers la boucle d'attente qui met à jour l'UI.
            pass

        # Attendre un peu pour que les conteneurs commencent à démarrer
        import time
        time.sleep(3)

        # Réutiliser la même liste -f pour ps/logs
        docker_compose_f_args = compose_f_args
        env_file = '/var/lib/cicada/.env'
        
        # Attendre que les conteneurs soient démarrés et healthy (db ~1 min, web ~1–2 min)
        max_wait = 600
        wait_interval = 5
        elapsed = 0
        db_running = False
        redis_running = False
        web_running = False
        frontend_running = False
        
        # Pour une base existante, rien à attendre côté conteneurs
        if db_type != 'docker':
            db_running = True

        web_failed = False
        while elapsed < max_wait:
            # État lu conteneur par conteneur. Ne pas chercher « healthy » dans la
            # sortie globale de `docker compose ps` : la ligne d'un autre
            # conteneur (redis) suffisait à croire web prêt alors qu'il ne
            # démarrait pas.
            if not db_running and self._container_state(docker_cmd, 'cicada_prod_db') == 'healthy':
                db_running = True
                self.update_status('in_progress', 'Base de données démarrée', 'db', 'completed')

            if not redis_running and self._container_state(docker_cmd, 'cicada_prod_redis') == 'healthy':
                redis_running = True
                self.update_status('in_progress', 'Redis démarré', 'redis', 'completed')

            if not web_running:
                web_state = self._container_state(docker_cmd, 'cicada_prod_web')
                if web_state == 'healthy':
                    web_running = True
                    self.update_status('in_progress', 'Conteneur web démarré', 'web', 'completed')
                elif web_state in ('unhealthy', 'exited', 'dead'):
                    # Inutile d'attendre la fin du délai : le diagnostic ci-dessous
                    # donne la cause (souvent la connexion à la base).
                    web_failed = True
                    break
                else:
                    self.update_status(
                        'in_progress',
                        'Démarrage du conteneur web (migrations, import des référentiels)...',
                        'web', 'running',
                    )

            if not frontend_running and self._container_state(docker_cmd, 'cicada_prod_frontend') in ('running', 'healthy'):
                frontend_running = True
                self.update_status('in_progress', 'Frontend démarré', 'frontend', 'completed')

            if db_running and redis_running and web_running:
                break

            time.sleep(wait_interval)
            elapsed += wait_interval
        
        if not web_running:
            # Récupérer les logs du conteneur web en priorité pour diagnostiquer
            web_logs_result = subprocess.run(
                [docker_cmd, 'compose'] + docker_compose_f_args + ['--env-file', env_file, 'logs', 'web', '--tail', '80'],
                capture_output=True,
                text=True,
                timeout=15
            )
            web_logs = (web_logs_result.stdout or "") + (web_logs_result.stderr or "")
            if not web_logs.strip():
                all_logs_result = subprocess.run(
                    [docker_cmd, 'compose'] + docker_compose_f_args + ['--env-file', env_file, 'logs', '--tail', '60'],
                    capture_output=True,
                    text=True,
                    timeout=15
                )
                web_logs = all_logs_result.stdout or "Impossible de récupérer les logs"
            # État des conteneurs
            ps_result = subprocess.run(
                [docker_cmd, 'compose'] + docker_compose_f_args + ['--env-file', env_file, 'ps', '-a'],
                capture_output=True,
                text=True,
                timeout=10
            )
            ps_output = ps_result.stdout if ps_result.returncode == 0 else "Impossible de récupérer l'état"
            if web_failed:
                headline = "L'application (conteneur 'web') n'a pas pu démarrer."
            else:
                headline = f"L'application (conteneur 'web') n'est pas prête après {elapsed} secondes."
            cause = self._probable_cause(web_logs)
            error_msg = (
                f"{headline}\n"
                + (f"Cause probable : {cause}\n" if cause else "")
                + (self._local_db_hint(env_file) if cause else "")
                + f"\nÉtat des conteneurs:\n{ps_output}\n\n"
                f"Logs du conteneur web (diagnostic):\n{web_logs[-6000:]}"
            )
            raise Exception(error_msg)

        self._start_dependent_services(docker_cmd, compose_f_args, env_file, compose_dir)

    # Services qui attendent que web soit healthy (depends_on: service_healthy)
    DEPENDENT_CONTAINERS = ('cicada_prod_frontend', 'cicada_prod_celery_worker', 'cicada_prod_celery_beat')

    def _start_dependent_services(self, docker_cmd, compose_f_args, env_file, compose_dir):
        """Démarre frontend et celery une fois web healthy, et vérifie qu'ils tournent.

        Le premier `up -d` est coupé au bout de 2 min alors que Compose attend
        encore que web soit healthy pour lancer ses dépendants : dès que le
        premier démarrage de web dépasse ce délai (import des référentiels), ils
        restaient à l'état « created » — jamais démarrés — et l'installation
        était pourtant déclarée réussie. `up -d` est idempotent : le relancer
        maintenant que web est healthy démarre ce qui manque.
        """
        import time
        self.update_status('in_progress', 'Démarrage du frontend et des tâches de fond...', 'frontend', 'running')
        result = subprocess.run(
            [docker_cmd, 'compose'] + compose_f_args + ['--env-file', env_file, 'up', '-d'],
            cwd=compose_dir, capture_output=True, text=True, timeout=300,
        )
        not_running = list(self.DEPENDENT_CONTAINERS)
        for _ in range(24):  # 2 min
            not_running = [c for c in self.DEPENDENT_CONTAINERS
                           if self._container_state(docker_cmd, c) not in ('running', 'healthy')]
            if not not_running:
                break
            time.sleep(5)
        if not_running:
            states = ', '.join(f"{c} : {self._container_state(docker_cmd, c) or 'absent'}" for c in not_running)
            raise Exception(
                f"Des services n'ont pas démarré ({states}).\n\n"
                f"Sortie de docker compose up:\n{(result.stderr or result.stdout or '')[-3000:]}"
            )
        self.update_status('in_progress', 'Frontend démarré', 'frontend', 'completed')

    # ------------------------------------------------------------------
    # Base PostgreSQL existante (autre serveur, conteneur ou VM)
    # ------------------------------------------------------------------
    APP_SCHEMAS = ('utilisateurs', 'referentiels', 'ref_nomenclatures', 'ref_geo', 'general',
                   'fichiers', 'ccd_commons', 'ccd_notifications', 'taxonomie',
                   'ref_habitats', 'ref_inpg', 'ref_campanule')
    LOCAL_NAMES = ('localhost', '127.0.0.1', '::1', 'localhost.localdomain')
    # Nom par lequel les conteneurs joignent ce serveur (extra_hosts:
    # host-gateway dans docker-compose.yml) : c'est lui qu'on écrit dans
    # POSTGRES_HOST quand PostgreSQL est installé sur ce serveur-ci. Vu d'un
    # conteneur, « localhost » désigne le conteneur.
    HOST_ALIAS = 'host.docker.internal'
    # Réseaux d'où se connectent les conteneurs (plages par défaut de Docker)
    DOCKER_NETWORKS = '172.16.0.0/12'

    def is_local_db(self, host):
        """PostgreSQL installé sur ce serveur (et non dans Docker ni ailleurs) ?"""
        host = (host or '').strip()
        return bool(host) and (host == self.HOST_ALIAS or self._is_this_machine(host))

    def docker_gateway(self):
        """Adresse de ce serveur sur le pont Docker : celle que désigne
        host.docker.internal pour les conteneurs (host-gateway)."""
        try:
            out = subprocess.run(['ip', '-4', '-o', 'addr', 'show', 'docker0'],
                                 capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            out = ''
        match = re.search(r'\binet (\d+\.\d+\.\d+\.\d+)/', out)
        return match.group(1) if match else '172.17.0.1'

    SSLMODES = ('prefer', 'require', 'verify-ca', 'verify-full')

    def db_sslmode(self, data, db_type):
        """Chiffrement de la connexion à la base de l'instance : exigé dès
        qu'elle est sur un autre serveur (les données des plans et l'empreinte
        du mot de passe passent sur le réseau), sauf choix explicite. Base
        Docker : aucun, la connexion ne quitte pas le réseau des conteneurs."""
        if db_type != 'existing':
            return ''
        choix = (data.get('db_sslmode') or '').strip().lower()
        if choix in self.SSLMODES:
            return choix
        return 'prefer' if self.is_local_db((data.get('db_host') or '').strip()) else 'require'

    def usershub_sslmode(self, data, host):
        """Chiffrement de la connexion à la base UsersHub : exigé dès qu'elle est
        sur un autre serveur (les empreintes des mots de passe passent sur le
        réseau), sauf choix explicite du formulaire."""
        choix = (data.get('usershub_db_sslmode') or '').strip().lower()
        if choix in self.SSLMODES:
            return choix
        return 'prefer' if self.is_local_db(host) else 'require'

    def container_db_host(self, host):
        """Hôte PostgreSQL tel que les conteneurs doivent le joindre."""
        return self.HOST_ALIAS if self.is_local_db(host) else host

    def client_ip_for(self, host):
        """Adresse avec laquelle cette machine (donc CICADA) joint `host` : c'est
        elle que le serveur de base doit autoriser dans pg_hba.conf."""
        import socket
        if self.is_local_db(host):
            return self.DOCKER_NETWORKS
        try:
            target = socket.gethostbyname(host)
            out = subprocess.run(['ip', '-4', 'route', 'get', target],
                                 capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        match = re.search(r'\bsrc (\S+)', out)
        return match.group(1) if match else None

    def _is_this_machine(self, host):
        import socket
        if host in self.LOCAL_NAMES:
            return True
        try:
            target = socket.gethostbyname(host)
            out = subprocess.run(['ip', '-4', '-o', 'addr', 'show'],
                                 capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return False
        return target.startswith('127.') or f' {target}/' in out

    def test_database(self, data):
        """Vérifie une base existante telle que CICADA la verra.

        Retourne une liste de {status: ok|warning|error, label, detail}.
        Le test part de cette machine : les conteneurs sortent avec la même
        adresse vers un serveur distant (NAT de Docker), donc pg_hba.conf
        les traite pareil — sauf si la base est sur CETTE machine.
        """
        host = (data.get('db_host') or '').strip()
        name = (data.get('db_name') or '').strip()
        user = (data.get('db_user') or '').strip()
        password = data.get('db_password') or ''
        try:
            port = int(data.get('db_port') or 5432)
        except (TypeError, ValueError):
            return [{'status': 'error', 'label': 'Port PostgreSQL invalide', 'detail': ''}]
        checks = []

        if not host:
            return [{'status': 'error', 'label': "Indiquez l'adresse du serveur PostgreSQL", 'detail': ''}]
        if re.search(r'[,\s]', host):
            # Les versions précédentes de cicada-prepare-db affichaient toutes les
            # adresses du serveur : la liste collée telle quelle passait le test
            # (psycopg accepte plusieurs hôtes), mais pas le démarrage de l'application.
            return [{'status': 'error', 'label': 'Indiquez une seule adresse',
                     'detail': ("Une seule adresse IP ou un seul nom d'hôte. Si PostgreSQL est installé "
                                "sur ce serveur-ci, indiquez « localhost ».")}]

        local = self.is_local_db(host)
        # PostgreSQL sur ce serveur : les conteneurs le joignent par le pont
        # Docker. Le test passe par la même adresse, donc par les mêmes
        # listen_addresses et pg_hba.conf (seul un pare-feu local filtrant les
        # interfaces Docker échappe au test).
        target = self.docker_gateway() if local else host

        try:
            import psycopg
        except ImportError:
            return [{'status': 'error', 'label': "Module psycopg absent de l'installateur",
                     'detail': 'Réinstallez le paquet : sudo apt install --reinstall cicada'}]

        client_ip = self.client_ip_for(host)
        try:
            conn = psycopg.connect(host=target, port=port, dbname=name, user=user,
                                   password=password, connect_timeout=8)
        except psycopg.OperationalError as e:
            msg = str(e).strip().splitlines()[-1] if str(e).strip() else str(e)
            low = msg.lower()
            if 'pg_hba.conf' in low and local:
                hint = ("PostgreSQL refuse les conteneurs Docker de ce serveur. "
                        "Lancez la commande ci-dessus (sudo cicada-prepare-db --docker-local).")
            elif 'pg_hba.conf' in low:
                hint = (f"Le serveur de base refuse cette machine ({client_ip or '?'}). "
                        "Lancez cicada-prepare-db avec --client sur le serveur de base (commande ci-dessus).")
            elif 'password authentication failed' in low:
                hint = "Mot de passe refusé : utilisez celui affiché par cicada-prepare-db."
            elif 'does not exist' in low:
                hint = "Base ou compte inexistant : lancez cicada-prepare-db sur le serveur de base."
            elif ('connection refused' in low or 'timeout' in low or 'timed out' in low) and local:
                hint = (f"PostgreSQL n'écoute pas sur l'interface Docker de ce serveur ({target}). "
                        "Mettez listen_addresses = '*' dans postgresql.conf, redémarrez PostgreSQL, "
                        "puis relancez sudo cicada-prepare-db --docker-local.")
            elif 'connection refused' in low or 'timeout' in low or 'timed out' in low:
                hint = ("Serveur injoignable sur ce port : vérifiez l'adresse, le pare-feu, et que "
                        "PostgreSQL écoute sur le réseau (listen_addresses).")
            else:
                hint = ''
            return [{'status': 'error', 'label': 'Connexion impossible', 'detail': f'{msg}\n{hint}'.strip()}]

        with conn:
            if local:
                checks.append({'status': 'ok', 'label': f'Connexion à {name} sur ce serveur (port {port}) réussie',
                               'detail': (f"PostgreSQL est installé sur ce serveur : CICADA le joindra par "
                                          f"{self.HOST_ALIAS} ({target}).")})
            else:
                checks.append({'status': 'ok', 'label': f'Connexion à {name} sur {host}:{port} réussie',
                               'detail': f'depuis {client_ip}' if client_ip else ''})
            version = conn.execute(
                "select extversion from pg_extension where extname = 'postgis'").fetchone()
            if version:
                checks.append({'status': 'ok', 'label': f'PostGIS {version[0]} activé', 'detail': ''})
            else:
                checks.append({'status': 'error', 'label': "PostGIS n'est pas activé dans cette base",
                               'detail': "Seul un super-utilisateur peut l'activer : lancez cicada-prepare-db sur le serveur de base."})
            owned = conn.execute(
                "select count(*) from pg_namespace where nspname = any(%s) "
                "and pg_get_userbyid(nspowner) = current_user", (list(self.APP_SCHEMAS),)).fetchone()[0]
            if owned == len(self.APP_SCHEMAS):
                checks.append({'status': 'ok', 'label': f'{owned} schémas CICADA prêts', 'detail': ''})
            else:
                checks.append({'status': 'error',
                               'label': f'Base non préparée ({owned}/{len(self.APP_SCHEMAS)} schémas appartenant à {user})',
                               'detail': 'Lancez cicada-prepare-db sur le serveur de base.'})
        return checks

    def test_usershub(self, data):
        """Vérifie la base UsersHub telle que CICADA la lira (#764) : connexion
        avec le compte de lecture, droits sur chaque colonne utile, existence de
        l'application. Retourne une liste de {status, label, detail}."""
        host = (data.get('usershub_db_host') or '').strip()
        code = (data.get('geonature_auth_code_application') or '').strip()
        try:
            port = int(data.get('usershub_db_port') or 5432)
        except (TypeError, ValueError):
            return [{'status': 'error', 'label': 'Port invalide', 'detail': ''}]
        if not host or re.search(r'[,\s]', host):
            return [{'status': 'error', 'label': "Indiquez une seule adresse pour la base UsersHub", 'detail': ''}]
        try:
            import psycopg
        except ImportError:
            return [{'status': 'error', 'label': "Module psycopg absent de l'installateur",
                     'detail': 'Réinstallez le paquet : sudo apt install --reinstall cicada'}]
        # Base sur ce serveur : tester par le pont Docker, comme les conteneurs.
        target = self.docker_gateway() if self.is_local_db(host) else host
        try:
            # Même chiffrement que CICADA (USERSHUB_DB_SSLMODE écrit dans le .env).
            sslmode = self.usershub_sslmode(data, host)
            conn = psycopg.connect(host=target, port=port, dbname=(data.get('usershub_db_name') or '').strip(),
                                   user=(data.get('usershub_db_user') or '').strip(),
                                   password=data.get('usershub_db_password') or '', connect_timeout=8,
                                   sslmode='require' if sslmode.startswith('verify') else sslmode)
        except psycopg.OperationalError as e:
            msg = str(e).strip().splitlines()[-1] if str(e).strip() else str(e)
            if 'pg_hba.conf' in msg.lower():
                hint = "Ce serveur n'est pas autorisé dans pg_hba.conf de la base UsersHub : lancez la commande cicada-usershub-lecture affichée ci-dessus."
            elif 'ssl' in msg.lower():
                hint = ("La base UsersHub n'accepte pas de connexion chiffrée : activez ssl = on dans postgresql.conf "
                        "(cicada-usershub-lecture le vérifie), ou choisissez « non exigé » si le réseau est sûr.")
            else:
                hint = "Vérifiez l'adresse, le port, le compte et son mot de passe (affichés par cicada-usershub-lecture)."
            return [{'status': 'error', 'label': 'Connexion à la base UsersHub impossible', 'detail': f'{msg}\n{hint}'}]
        checks = []
        if sslmode != 'prefer':
            chiffree = bool(conn.pgconn.ssl_in_use)
            checks.append({'status': 'ok' if chiffree else 'error',
                           'label': 'Connexion chiffrée (TLS)' if chiffree else 'Connexion non chiffrée',
                           'detail': '' if chiffree else "Activez ssl = on sur le serveur PostgreSQL de UsersHub."})
        lectures = (
            ('comptes', "SELECT id_role, groupe, identifiant, email, nom_role, prenom_role, id_organisme, "
                        "pass, pass_plus, active FROM utilisateurs.t_roles WHERE false"),
            ('groupes', "SELECT id_role_groupe, id_role_utilisateur FROM utilisateurs.cor_roles WHERE false"),
            ('droits', "SELECT id_role, id_application FROM utilisateurs.cor_role_app_profil WHERE false"),
            ('organismes', "SELECT id_organisme, uuid_organisme, nom_organisme, adresse_organisme, cp_organisme, "
                           "ville_organisme, tel_organisme, fax_organisme, email_organisme, url_organisme "
                           "FROM utilisateurs.bib_organismes WHERE false"),
        )
        with conn:
            checks.append({'status': 'ok', 'label': 'Connexion à la base UsersHub réussie', 'detail': ''})
            refus = []
            for nom, requete in lectures:
                try:
                    conn.execute(requete)
                except psycopg.Error as e:
                    conn.rollback()
                    refus.append(f"{nom} ({type(e).__name__})")
            if refus:
                checks.append({'status': 'error', 'label': 'Lecture refusée : ' + ', '.join(refus),
                               'detail': 'Relancez cicada-usershub-lecture sur le serveur de la base UsersHub.'})
            else:
                checks.append({'status': 'ok', 'label': 'Comptes, groupes, droits et organismes lisibles', 'detail': ''})
            try:
                app = conn.execute("SELECT id_application FROM utilisateurs.t_applications "
                                   "WHERE code_application = %s", (code,)).fetchone()
            except psycopg.Error as e:
                conn.rollback()
                checks.append({'status': 'error', 'label': f'Applications illisibles ({type(e).__name__})',
                               'detail': 'Relancez cicada-usershub-lecture sur le serveur de la base UsersHub.'})
            else:
                if app:
                    checks.append({'status': 'ok', 'label': f'Application « {code} » trouvée (n° {app[0]})', 'detail': ''})
                else:
                    checks.append({'status': 'error', 'label': f'Aucune application « {code} » dans UsersHub',
                                   'detail': "Créez-la dans UsersHub (Applications), puis donnez-lui un profil "
                                             "pour les groupes autorisés."})
        return checks

    @staticmethod
    def format_db_errors(blocking):
        lines = ["La base PostgreSQL n'est pas prête :"]
        for c in blocking:
            lines.append(f"• {c['label']}")
            if c.get('detail'):
                lines.append(f"  {c['detail']}")
        return '\n'.join(lines)

    def prepare_db_script(self):
        """cicada-prepare-db avec l'init.sql de CETTE version inclus, à lancer sur
        le serveur de base (curl … | sudo bash -s -- --client <ip>)."""
        script = Path('/usr/bin/cicada-prepare-db').read_text()
        init_sql = Path('/usr/share/cicada/docker/postgres/init.sql').read_text()
        marker = 'CICADA_INIT_SQL_EOF'
        if marker in init_sql:
            raise ValueError('init.sql contient le délimiteur du heredoc')
        shebang, _, rest = script.partition('\n')
        return (f"{shebang}\n# init.sql de CICADA {self.get_version()}, inclus par l'installateur\n"
                f"INIT_SQL_CONTENT=$(cat <<'{marker}'\n{init_sql.rstrip()}\n{marker}\n)\n{rest}")

    USERSHUB_LECTURE_SCRIPT = Path('/usr/bin/cicada-usershub-lecture')

    def usershub_lecture_script(self):
        """cicada-usershub-lecture tel quel : il porte lui-même son SQL."""
        return self.USERSHUB_LECTURE_SCRIPT.read_text()

    def _container_state(self, docker_cmd, name):
        """État d'un conteneur : santé s'il a un healthcheck (starting, healthy,
        unhealthy), sinon statut (created, running, exited…), '' s'il n'existe pas."""
        try:
            result = subprocess.run(
                [docker_cmd, 'inspect', '-f',
                 '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}',
                 name],
                capture_output=True, text=True, timeout=10,
            )
        except subprocess.TimeoutExpired:
            return ''
        return result.stdout.strip() if result.returncode == 0 else ''

    @staticmethod
    def _probable_cause(logs):
        """Dernière erreur de connexion à la base dans les logs web, lisible par
        l'opérateur (plutôt qu'une trace Python de 80 lignes)."""
        for line in reversed(logs.splitlines()):
            if 'OperationalError' in line or 'connection to server' in line:
                # Retirer le préfixe « conteneur | » ajouté par `docker compose logs`
                line = line.split(' | ', 1)[-1]
                return line.split('OperationalError:', 1)[-1].strip()[:400]
            if "PostgreSQL n'est pas encore disponible" in line:
                # Boucle d'attente de l'entrypoint : le port n'est même pas joignable
                return "le conteneur web n'arrive pas à joindre le port de PostgreSQL"
        return ''

    def _local_db_hint(self, env_file):
        """Conseil propre au PostgreSQL installé sur ce serveur : ce que le test
        de connexion du formulaire ne pouvait pas voir, le pare-feu local."""
        try:
            local = f"POSTGRES_HOST={self.HOST_ALIAS}" in Path(env_file).read_text().splitlines()
        except OSError:
            return ''
        if not local:
            return ''
        return ("PostgreSQL est installé sur ce serveur : si un pare-feu y tourne, il doit laisser "
                f"passer le port de PostgreSQL depuis les conteneurs ({self.DOCKER_NETWORKS}), par "
                f"exemple : sudo ufw allow from {self.DOCKER_NETWORKS} to any port 5432 proto tcp\n")

    def _build_final_url(self, data):
        """URL vers laquelle rediriger à la fin de l'installation.

        Derrière Apache/Nginx, l'accès direct par le port : le virtual host
        n'est souvent pas encore configuré à ce moment-là.
        """
        return public_urls(data)[1]

    def _get_compose_f_args(self):
        """Retourne la liste des arguments -f pour docker compose selon DB_TYPE et TRAEFIK_ENABLED dans .env."""
        env_file = '/var/lib/cicada/.env'
        compose_dir = '/usr/share/cicada'
        db_type = 'docker'
        traefik_enabled = False
        if Path(env_file).exists():
            for line in Path(env_file).read_text().splitlines():
                if line.startswith('DB_TYPE='):
                    db_type = line.split('=', 1)[1].strip()
                elif line.startswith('TRAEFIK_ENABLED='):
                    traefik_enabled = line.split('=', 1)[1].strip().lower() in ('true', '1', 'yes')
        compose_files = [f'{compose_dir}/docker-compose.yml']
        if db_type == 'docker':
            compose_files.append(f'{compose_dir}/docker-compose.db.yml')
        if traefik_enabled:
            compose_files.append(f'{compose_dir}/docker-compose.traefik.yml')
        else:
            compose_files.append(f'{compose_dir}/docker-compose.frontend-ports.yml')
        return sum([['-f', f] for f in compose_files], [])

    def create_superuser(self, data):
        docker_cmd = self._find_docker_command()
        if not docker_cmd:
            raise Exception("Docker n'est pas disponible")

        env_file = '/var/lib/cicada/.env'
        compose_f_args = self._get_compose_f_args()

        # Vérifier d'abord que le conteneur web est en cours d'exécution
        ps_result = subprocess.run(
            [docker_cmd, 'compose'] + compose_f_args + ['--env-file', env_file, 'ps', 'web'],
            capture_output=True,
            text=True,
            timeout=10
        )
        
        ps_out = ps_result.stdout.lower() if ps_result.returncode == 0 else ''
        if ps_result.returncode != 0 or ('running' not in ps_out and ' up ' not in ps_out):
            # Essayer de voir l'état de tous les conteneurs
            all_ps = subprocess.run(
                [docker_cmd, 'compose'] + compose_f_args + ['--env-file', env_file, 'ps', '-a'],
                capture_output=True,
                text=True,
                timeout=10
            )
            
            # Récupérer les logs du conteneur web
            logs_result = subprocess.run(
                [docker_cmd, 'compose'] + compose_f_args + ['--env-file', env_file, 'logs', 'web', '--tail', '30'],
                capture_output=True,
                text=True,
                timeout=10
            )
            
            containers_state = all_ps.stdout if all_ps.returncode == 0 else "Impossible de récupérer l'état"
            logs_output = logs_result.stdout if logs_result.returncode == 0 else "Impossible de récupérer les logs"

            error_msg = (
                "Le conteneur 'web' n'est pas en cours d'exécution.\n\n"
                f"État des conteneurs:\n{containers_state}\n\n"
                f"Derniers logs du conteneur web:\n{logs_output}"
            )
            raise Exception(error_msg)
        
        # Les valeurs saisies voyagent en JSON sur l'entrée standard d'un script
        # FIXE : jamais insérées dans du code Python (un « \\ » cassait
        # l'installation, une valeur construite exécutait du code). Un compte de
        # même e-mail est promu, pas supprimé (sa suppression emportait ses
        # liens et ce qu'il avait saisi).
        python_script = SCRIPT_SUPER_ADMIN
        donnees = json.dumps({
            'email': data['admin_email'], 'password': data['admin_password'],
            'nom': data['admin_nom'], 'prenom': data['admin_prenom'],
        })

        result = subprocess.run(
            [docker_cmd, 'compose'] + compose_f_args + ['--env-file', env_file,
             'exec', '-T', 'web', 'python', 'manage.py', 'shell', '-c', python_script],
            input=donnees,
            capture_output=True,
            text=True,
            timeout=60
        )
        
        if result.returncode != 0:
            error_msg = f"Erreur lors de la création du superuser:\n{result.stderr}\n{result.stdout}"
            raise Exception(error_msg)
        
        # Vérifier que la création a réussi dans la sortie
        if 'Superuser créé avec succès' not in result.stdout:
            raise Exception(f"La création du superuser semble avoir échoué. Sortie: {result.stdout}\nErreurs: {result.stderr}")

    #: Déclaration (organisme, contact) que le suivi n'a pas reçue : le
    #: heartbeat de la nuit la renvoie (cicada-heartbeat, même chemin). Dossier
    #: réservé à root, hors de ce qui est monté dans les conteneurs.
    DECLARATION_EN_ATTENTE = "/var/lib/cicada/declaration_en_attente.json"

    def _garder_declaration(self, declaration):
        """Garde la déclaration pour que le heartbeat la renvoie ; jamais d'exception."""
        if not (declaration.get('structure_name') or declaration.get('rgpd_consent')):
            return
        try:
            chemin = Path(self.DECLARATION_EN_ATTENTE)
            chemin.touch(mode=0o600, exist_ok=True)
            chemin.chmod(0o600)
            chemin.write_text(json.dumps(declaration))
        except OSError:
            pass

    def register_instance(self, data):
        """
        Enregistre l'instance auprès de l'API de suivi (non bloquant)

        Cette méthode ne doit JAMAIS lever d'exception qui bloquerait l'installation.
        Si l'API est indisponible, l'enregistrement sera tenté plus tard via le heartbeat,
        qui renvoie aussi l'organisme et le contact déclarés ici : sans cela, un suivi
        injoignable pendant l'installation les faisait perdre pour de bon.

        Le nom de l'organisme part toujours : il ne désigne pas une personne. Le
        contact (nom, e-mail) ne part qu'avec l'accord donné par la case.
        """
        declaration = {
            'rgpd_consent': bool(data.get('rgpd_consent', False)),
            'structure_name': str(data.get('structure_name') or '').strip(),
        }
        if declaration['rgpd_consent']:
            declaration.update({
                'admin_name': f"{data.get('admin_prenom', '')} {data.get('admin_nom', '')}".strip(),
                'admin_email': data.get('contact_email') or data.get('admin_email'),
            })
        try:
            token = Path("/etc/cicada/instance_token").read_text().strip()
            version = self.get_version()
            payload = {'token': token, 'version': version, **declaration}

            tracking_url = get_tracking_api_url()

            # Ne pas envoyer X-Instance-Token : l'API l'utilise pour authentifier des instances
            # déjà connues ; à l'enregistrement le token n'existe pas encore (il est dans le body).
            # Timeout court pour ne pas bloquer trop longtemps
            response = requests.post(
                f"{tracking_url}/instances/register/",
                json=payload,
                headers={'Content-Type': 'application/json'},
                timeout=10  # Timeout réduit à 10 secondes
            )
            response.raise_for_status()

            if response.json().get('status') == 'already_registered':
                # Réinstallation, ou heartbeat passé avant la fin du formulaire :
                # l'API de suivi ne laisse plus l'enregistrement réécrire une
                # instance connue (#697). Structure et contact se mettent à jour
                # par la route authentifiée par le jeton.
                try:
                    reponse = requests.patch(
                        f"{tracking_url}/instances/me/",
                        json=declaration,
                        headers={'X-Instance-Token': token},
                        timeout=10,
                    )
                    if reponse.status_code != 200:
                        self._garder_declaration(declaration)
                except requests.exceptions.RequestException:
                    # Non bloquant : l'instance reste enregistrée, le heartbeat renverra
                    self._garder_declaration(declaration)

            # Enregistrement réussi
            registration_pending = Path("/var/lib/cicada/registration_pending")
            if registration_pending.exists():
                registration_pending.unlink()  # Supprimer le fichier d'erreur si présent
            return

        except requests.exceptions.Timeout:
            # Timeout : l'API ne répond pas assez vite, on continue
            motif = "Timeout: L'API de suivi n'a pas répondu dans les délais."
        except requests.exceptions.ConnectionError:
            # Pas de connexion : l'API est probablement indisponible
            motif = "ConnectionError: Impossible de contacter l'API de suivi."
        except requests.exceptions.RequestException as e:
            # Autre erreur HTTP
            motif = f"Erreur HTTP: {str(e)}."
        except Exception as e:
            # Toute autre erreur (fichier manquant, etc.)
            motif = f"Erreur: {str(e)}."

        # Ne jamais lever d'exception - l'installation doit toujours continuer
        try:
            Path("/var/lib/cicada/registration_pending").write_text(
                f"{motif} L'enregistrement sera tenté plus tard via le heartbeat quotidien."
            )
        except OSError:
            pass
        self._garder_declaration(declaration)

    def _find_docker_command(self):
        """Trouve la commande docker dans le système"""
        # Chercher dans les chemins standards
        docker_paths = ['/usr/bin/docker', '/usr/local/bin/docker', 'docker']
        
        for docker_path in docker_paths:
            try:
                result = subprocess.run(
                    [docker_path, '--version'],
                    capture_output=True,
                    timeout=5
                )
                if result.returncode == 0:
                    return docker_path
            except (FileNotFoundError, subprocess.TimeoutExpired):
                continue
        
        # Essayer avec which/whereis
        try:
            result = subprocess.run(
                ['which', 'docker'],
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode == 0:
                return result.stdout.strip()
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass
        
        return None

    def get_version(self):
        # Fichier du paquet (et non le conffile cicada.conf, cf. build-deb.sh)
        version_file = Path("/usr/share/cicada/VERSION")
        if version_file.exists():
            return version_file.read_text().strip() or "unknown"
        return "unknown"
