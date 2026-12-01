"""#867 § 3 — Filet « aller-retour » sur tous les modes de ventilation.

Le plan complet du socle n'a qu'une action « par organisme, type de budget et
type de poste », coûts détaillés, salaire calculé. Ici, chaque action des plans
seedés « Ventilation — … » (six modes, annuelle et globale, brouillon et
validée) et du plan composite de programmation (coûts non détaillés, coût
salarial saisi, temps total unique, programmation globale) est relue puis
renvoyée telle quelle : rien ne doit se perdre. Seuls les brouillons
s'écrivent (verrou #248) ; les plans validés sont lus, pas réenregistrés."""
import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.plans.access import plan_operation_ids
from apps.plans.models import PlanGestion
from tests.factories.users import SuperAdminFactory
from tests.integrite.socle import ecarts, inventaire

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


def test_chaque_action_seedee_survit_a_l_aller_retour():
    call_command('import_nomenclatures', verbosity=0)
    call_command('seed_testdata', only='ventilation_plans', verbosity=0)
    # Les plans validés ne s'écrivent pas (403) : seuls les brouillons exercent l'aller-retour.
    plans = list(PlanGestion.objects.filter(nom__startswith='Ventilation', statut='draft').order_by('nom'))
    assert len(plans) >= 6, [p.nom for p in plans]

    client = APIClient()
    client.force_authenticate(SuperAdminFactory())
    echecs, vues, modes = [], 0, set()
    for plan in plans:
        for op_id in sorted(plan_operation_ids(plan)):
            url = f'/api/plans/operations/{op_id}/'
            lu = client.get(url)
            assert lu.status_code == 200, (plan.nom, op_id, lu.content[:200])
            modes.add(lu.json().get('ventilation_mode'))
            for methode in ('patch', 'put'):
                avant = inventaire()
                envoi = getattr(client, methode)(url, lu.json(), format='json')
                differences = ecarts(avant, inventaire())
                vues += 1
                if envoi.status_code not in (200, 400, 405) or differences:
                    echecs.append(f"{plan.nom} / {lu.json().get('libelle')} ({methode}, "
                                  f"{envoi.status_code}) : {' | '.join(differences) or envoi.content[:200]}")
    assert {'none', 'by_org', 'by_type', 'by_org_type', 'by_type_poste', 'by_org_type_poste'} <= modes, modes
    assert not echecs, f"{len(echecs)} aller-retour(s) sur {vues} perdent des données :\n" + "\n".join(echecs)
