# Agent Docker cloisonné CICADA (`cicada-module-agent`)

Service d'isolation entre `cicada_web` et le démon Docker (`/var/run/docker.sock`).

## Garanties de sécurité
- `cicada_web` ne monte jamais `/var/run/docker.sock` en production : il appelle cet agent sur un réseau interne dédié avec le jeton `X-Cicada-Agent-Token`.
- Toutes les opérations sur les conteneurs sont **strictement limitées au préfixe `cicada_mod_*`**.
- Tout téléchargement (`pull`) et, en production (`ALLOW_LOCAL_IMAGES=false`), toute inspection/démarrage exige que l'image appartienne à `ALLOWED_REGISTRIES` (défaut `ghcr.io/rnf-si/`).
- Le `HostConfig` est entièrement construit côté agent : aucun montage hôte (`Binds`), aucun port publié, `Privileged=False`, `CapDrop=['ALL']`, `no-new-privileges:true`, `PidsLimit=256`, RAM/CPU bornés par `MAX_MEMORY_MB` et `MAX_CPUS`.
