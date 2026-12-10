"""
Middleware : en-têtes de sécurité, journal d'audit.
"""
import logging
from django.utils.deprecation import MiddlewareMixin


# Logger pour l'audit
audit_logger = logging.getLogger('audit')


class SecurityHeadersMiddleware(MiddlewareMixin):
    """
    Middleware pour ajouter des en-têtes de sécurité.
    """
    
    def process_response(self, request, response):
        """
        Ajoute des en-têtes de sécurité à toutes les réponses.
        """
        # Protection contre les attaques XSS
        response['X-Content-Type-Options'] = 'nosniff'
        # Les modules Docker s'affichent en iframe même origine via leur proxy
        # authentifié (même exception contrôlée que /aide/ pour Swagger, #744).
        if request.path.startswith('/api/modules/proxy/'):
            response['X-Frame-Options'] = 'SAMEORIGIN'
        else:
            response['X-Frame-Options'] = 'DENY'
        response['X-XSS-Protection'] = '1; mode=block'

        # Les en-têtes CORS ne sont posés que par corsheaders, pour une origine
        # autorisée (CORS_ALLOWED_ORIGINS).
        return response


class AuditMiddleware(MiddlewareMixin):
    """
    Journal d'audit (``audit.log``) : chaque écriture de l'API, avec son auteur.

    Tout se fait **après** la vue : l'utilisateur d'une requête de l'API n'est
    connu qu'une fois DRF passé (jeton JWT) ; lu avant, il était toujours anonyme
    et aucune écriture n'était journalisée.
    """

    METHODES = ('POST', 'PUT', 'PATCH', 'DELETE')

    def process_response(self, request, response):
        if request.method not in self.METHODES or not request.path.startswith('/api/'):
            return response
        user = getattr(request, 'user', None)
        authentifie = bool(user is not None and getattr(user, 'is_authenticated', False))
        if not authentifie and response.status_code < 400:
            # Écritures anonymes réussies (inscription, demande de lien…) : les
            # connexions ont leur propre journal (apps.authentication.journal_connexion).
            return response
        from datetime import datetime
        from apps.authentication.echecs import adresse
        info = {
            'user_id': getattr(user, 'pk', None) if authentifie else None,
            'user_email': getattr(user, 'email', None) if authentifie else None,
            'action': request.method,
            'path': request.path,
            'ip': adresse(request),
            'timestamp': datetime.now().isoformat(),
            'status_code': response.status_code,
            'success': 200 <= response.status_code < 400,
        }
        jeton = getattr(request, 'auth', None)
        if jeton is not None and hasattr(jeton, 'get'):
            info['impersonator_id'] = jeton.get('impersonator_id')
        audit_logger.log(
            logging.INFO if info['success'] else logging.WARNING,
            f"AUDIT: {request.method} {request.path} {response.status_code} user={info['user_id']}",
            extra=info,
        )
        return response
