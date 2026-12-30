"""Visibilità e permessi dei gruppi InstaFame.

I gruppi nascosti (`is_hidden`) sono visibili solo a:
- membri attivi
- invitati in attesa di accettare
- staff di campagna (staffer/master/head master), staff Django e superuser
"""

from __future__ import annotations

from .permissions_rubriche import is_staff_rubriche


def utente_staff_gruppi_social(request) -> bool:
    """True se l'utente può vedere e moderare tutti i gruppi, anche quelli nascosti."""
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated):
        return False
    if user.is_superuser or user.is_staff:
        return True
    return is_staff_rubriche(request)
