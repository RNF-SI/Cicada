"""
Vues pour l'interface d'administration système
"""
from django.shortcuts import render
from django.contrib.admin.views.decorators import staff_member_required
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from django.utils import timezone
import json
import requests
from pathlib import Path
from config.version import __version__

from .tracking import instance_token, tracking_api_url


@staff_member_required
def system_info(request):
    """Page d'informations système"""
    update_info = get_update_info()
    rgpd_info = get_rgpd_info()

    return render(request, 'system/system_info.html', {
        'current_version': __version__,
        'update_info': update_info,
        'rgpd_info': rgpd_info,
    })


FICHIER_MISE_A_JOUR = Path("/var/lib/cicada/update_available.json")


def get_update_info():
    """Récupère les infos de mise à jour (#851 : un fichier illisible vaut
    « pas de mise à jour », comme dans `api_views._read_json`)."""
    try:
        if FICHIER_MISE_A_JOUR.exists():
            info = json.loads(FICHIER_MISE_A_JOUR.read_text())
            if isinstance(info, dict):
                return info
    except (OSError, ValueError):
        pass
    return {'update_available': False, 'current_version': __version__}


def get_rgpd_info():
    """Récupère les infos RGPD depuis l'API"""
    try:
        token = instance_token()
        if not token:
            return {'consent_given': False}
        tracking_url = tracking_api_url()
        response = requests.get(
            f"{tracking_url}/instances/me/",
            headers={'X-Instance-Token': token},
            allow_redirects=False, timeout=10
        )
        if response.ok:
            data = response.json()
            return {
                'consent_given': data.get('rgpd_consent', False),
                'admin_name': data.get('admin_name'),
                'admin_email': data.get('admin_email'),
                'structure_name': data.get('structure_name'),
            }
    except Exception:
        pass
    return {'consent_given': False}


@staff_member_required
@require_http_methods(["POST"])
def trigger_update(request):
    """Crée un fichier trigger pour la mise à jour (sécurisé, pas de sudo)"""
    if not request.user.is_superuser:
        return JsonResponse({'error': 'Permissions insuffisantes'}, status=403)

    try:
        data = json.loads(request.body)
    except ValueError:  # #851 — corps illisible : 400, pas 500
        return JsonResponse({'error': 'Corps de requête JSON invalide'}, status=400)
    version = data.get('version') if isinstance(data, dict) else None

    if not version:
        return JsonResponse({'error': 'Version requise'}, status=400)

    # Écrire le trigger (le service root s'en occupera)
    trigger_file = Path("/var/lib/cicada/update_trigger.json")
    trigger_file.write_text(json.dumps({
        'version': version,
        'requested_at': str(request.user.email),
        'requested_by': request.user.email
    }))

    return JsonResponse({
        'success': True,
        'message': f'Mise à jour vers {version} programmée'
    })


@staff_member_required
@require_http_methods(["POST"])
def withdraw_consent(request):
    """Retire le consentement RGPD"""
    try:
        token = instance_token()
        if not token:
            return JsonResponse({'error': "Jeton d'instance introuvable"}, status=500)
        tracking_url = tracking_api_url()
        response = requests.delete(
            f"{tracking_url}/instances/me/",
            headers={'X-Instance-Token': token},
            allow_redirects=False, timeout=10
        )
        if response.ok:
            return JsonResponse({
                'success': True,
                'message': 'Consentement RGPD retiré avec succès'
            })
        else:
            return JsonResponse({'error': 'Erreur lors du retrait du consentement'}, status=500)
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)
