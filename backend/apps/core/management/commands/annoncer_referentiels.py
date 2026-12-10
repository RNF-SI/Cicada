"""
#956 — prévient les super admins, dans l'application, de chaque version de
référentiel livrée qui attend leur décision ; une seule fois par version.

    python manage.py annoncer_referentiels

Lancée à chaque démarrage par `docker/entrypoint.sh` (idempotente) : rien à
lancer à la main. N'applique aucun passage.
"""
from django.core.management.base import BaseCommand

from apps.plans.referentiels import livraison


class Command(BaseCommand):
    help = "Annonce aux super admins les nouvelles versions de référentiel livrées."

    def handle(self, *args, **opts):
        annoncees = livraison.annoncer()
        for v in annoncees:
            self.stdout.write(f"Annoncée : {v['referentiel_libelle']} — {v['libelle']}")
        if not annoncees:
            self.stdout.write("Aucune nouvelle version de référentiel à annoncer.")
